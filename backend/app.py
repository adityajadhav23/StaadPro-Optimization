"""FastAPI backend. Run: uvicorn app:app --reload --port 8000"""
from __future__ import annotations

import os
import threading
import uuid
from dataclasses import fields

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from staadopt.model import FrameInput, FrameDesign, frame_geometry
from staadopt.checks import evaluate
from staadopt.optimizer import optimise
from staadopt.std_exporter import export_std
from staadopt.std_parser import parse_std, infer_frame
from staadopt.ml import KNNDesignPredictor

HERE = os.path.dirname(os.path.abspath(__file__))
DATASET = os.path.join(HERE, "data", "dataset.csv")
predictor = KNNDesignPredictor(DATASET)

app = FastAPI(title="StaadOpt", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class InputModel(BaseModel):
    span: float = Field(30.0, gt=5, le=100)
    eave_height: float = Field(9.0, gt=2, le=30)
    bay_spacing: float = Field(6.0, gt=1, le=15)
    roof_slope: float = Field(0.1, ge=0.02, le=0.5)
    dead_load: float = 0.15
    collateral_load: float = 0.10
    live_load: float = 0.75
    wind_pressure: float = 1.0
    fy: float = 345.0
    fu: float = 450.0
    base: str = "pinned"
    purlin_spacing: float = 1.5
    girt_spacing: float = 1.5
    deflection_limit: float = 180.0
    sway_limit: float = 150.0
    target_ratio: float = 1.0
    project_name: str = "Portal frame"

    def to_frame(self) -> FrameInput:
        return FrameInput(**self.model_dump())


class OptimiseRequest(BaseModel):
    input: InputModel
    mode: str = "quick"          # quick | thorough


class DesignRequest(BaseModel):
    input: InputModel
    design: dict


def _geometry(inp: FrameInput, design: FrameDesign) -> dict:
    g = frame_geometry(inp, design.splice_ratio)
    return {"joints": {k: list(v) for k, v in g.joints.items()},
            "members": {k: list(v) for k, v in g.members.items()}}


def _result(inp: FrameInput, design: FrameDesign) -> dict:
    return {"design": design.to_dict(), "evaluation": evaluate(inp, design).to_dict(),
            "geometry": _geometry(inp, design), "ridge_height": inp.ridge_height}


JOBS: dict = {}


def _run(job_id: str, inp: FrameInput, mode: str):
    job = JOBS[job_id]
    try:
        preds = predictor.predict(inp)
        seeds = [d for d, _ in preds]
        if preds:
            job["ml_estimate"] = _result(inp, seeds[0])
            job["ml_neighbours"] = predictor.size
        pop, gens = (40, 50) if mode == "quick" else (70, 120)

        def progress(g, total, best):
            job["progress"] = g / total
            job["best_weight_kg"] = round(best.weight_kn / 9.80665 * 1000, 1)

        res = optimise(inp, seeds=seeds, pop_size=pop, generations=gens, progress=progress)
        job["result"] = _result(inp, res.design)
        job["history"] = res.history
        job["evaluations"] = res.evaluations
        job["seconds"] = round(res.seconds, 1)
        job["std"] = export_std(inp, res.design)
        job["status"] = "done"
        job["progress"] = 1.0
    except Exception as exc:          # report errors to the UI
        job["status"] = "error"
        job["error"] = str(exc)


@app.post("/api/optimize")
def start_optimise(req: OptimiseRequest):
    inp = req.input.to_frame()
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {"id": job_id, "status": "running", "progress": 0.0, "input": req.input.model_dump()}
    threading.Thread(target=_run, args=(job_id, inp, req.mode), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    return {k: v for k, v in job.items() if k != "std"}


@app.get("/api/jobs/{job_id}/std", response_class=PlainTextResponse)
def job_std(job_id: str):
    job = JOBS.get(job_id)
    if not job or "std" not in job:
        raise HTTPException(404, "No .std for this job yet")
    name = job["input"].get("project_name", "frame").replace(" ", "_")
    return PlainTextResponse(job["std"], headers={"Content-Disposition": f'attachment; filename="{name}.std"'})


@app.post("/api/parse")
async def parse_upload(file: UploadFile = File(...)):
    text = (await file.read()).decode("utf-8", errors="ignore")
    parsed = parse_std(text)
    try:
        inp, design, notes = infer_frame(parsed)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    out = {"input": inp.to_dict(), "notes": notes, "warnings": parsed.warnings,
           "design_code": parsed.design_code, "load_cases": len(parsed.load_cases),
           "combinations": len(parsed.combinations)}
    out["input"].pop("ridge_height", None)
    if design:
        out["original"] = _result(inp, design)
    return out


@app.post("/api/evaluate")
def evaluate_design(req: DesignRequest):
    inp = req.input.to_frame()
    return _result(inp, FrameDesign.from_dict(req.design))


@app.post("/api/export", response_class=PlainTextResponse)
def export_design(req: DesignRequest):
    return export_std(req.input.to_frame(), FrameDesign.from_dict(req.design))


@app.get("/api/info")
def info():
    predictor.reload()
    return {"version": app.version, "dataset_rows": predictor.size,
            "input_fields": [f.name for f in fields(FrameInput)]}


DIST = os.path.join(HERE, "..", "frontend", "dist")
if os.path.isdir(DIST):
    app.mount("/", StaticFiles(directory=DIST, html=True), name="ui")
