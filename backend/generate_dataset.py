"""Generate optimised frame designs, write a .std file for each, and append them to dataset.csv.

Examples:
    python generate_dataset.py --n 10                      # 10 random buildings
    python generate_dataset.py --from-std path/to/folder   # add your own STAAD files as rows
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import sys

import numpy as np

from staadopt.model import FrameInput
from staadopt.optimizer import optimise
from staadopt.checks import evaluate
from staadopt.std_exporter import export_std
from staadopt.std_parser import parse_std, infer_frame
from staadopt.ml import FEATURES, DESIGN_COLS, design_row

RANGES = {                      # sampling ranges for random buildings
    "span": (15.0, 45.0),
    "eave_height": (6.0, 12.0),
    "bay_spacing": (5.0, 8.0),
    "roof_slope": (0.05, 0.2),
    "dead_load": (0.10, 0.25),
    "collateral_load": (0.05, 0.15),
    "live_load": (0.57, 0.75),
    "wind_pressure": (0.6, 1.6),
}
COLUMNS = ["id", "source"] + FEATURES + ["base"] + DESIGN_COLS + [
    "weight_kg", "max_ratio", "deflection_ratio", "sway_ratio", "feasible", "std_file"]


def latin_hypercube(n: int, rng: np.random.Generator) -> list[dict]:
    keys = list(RANGES)
    u = np.zeros((n, len(keys)))
    for j in range(len(keys)):
        u[:, j] = (rng.permutation(n) + rng.random(n)) / n
    out = []
    for row in u:
        d = {k: RANGES[k][0] + row[j] * (RANGES[k][1] - RANGES[k][0]) for j, k in enumerate(keys)}
        d["span"] = round(d["span"] * 2) / 2
        d["eave_height"] = round(d["eave_height"] * 4) / 4
        d["bay_spacing"] = round(d["bay_spacing"] * 4) / 4
        d["roof_slope"] = round(d["roof_slope"], 3)
        for k in ("dead_load", "collateral_load", "live_load", "wind_pressure"):
            d[k] = round(d[k], 2)
        out.append(d)
    return out


def _next_id(rows):
    return 1 + max([int(r["id"]) for r in rows] or [0])


def _load(csv_path):
    if not os.path.exists(csv_path):
        return []
    with open(csv_path, newline="") as f:
        return list(csv.DictReader(f))


def _append(csv_path, row):
    new = not os.path.exists(csv_path)
    with open(csv_path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)


def _row(rid, source, inp, design, ev, std_name):
    r = {"id": rid, "source": source, "base": inp.base, "std_file": std_name}
    r.update({k: getattr(inp, k) for k in FEATURES})
    r.update(design_row(design))
    e = ev.to_dict()
    r.update({k: e[k] for k in ("weight_kg", "max_ratio", "deflection_ratio", "sway_ratio", "feasible")})
    return r


def generate(n: int, out_dir: str, seed: int, pop: int, gens: int):
    os.makedirs(os.path.join(out_dir, "std"), exist_ok=True)
    csv_path = os.path.join(out_dir, "dataset.csv")
    rid = _next_id(_load(csv_path))
    rng = np.random.default_rng(seed)
    for k, params in enumerate(latin_hypercube(n, rng)):
        inp = FrameInput(**params, base="pinned" if k % 2 == 0 else "fixed",
                         project_name=f"Generated frame {rid}")
        res = optimise(inp, pop_size=pop, generations=gens, seed=seed + k)
        name = f"frame_{rid:04d}_span{inp.span:g}m.std"
        with open(os.path.join(out_dir, "std", name), "w") as f:
            f.write(export_std(inp, res.design))
        _append(csv_path, _row(rid, "generated", inp, res.design, res.evaluation, name))
        e = res.evaluation
        print(f"[{k + 1}/{n}] {name}: {e.weight_kn / 9.80665 * 1000:.0f} kg, ratio {e.max_ratio:.2f}, "
              f"feasible {e.feasible}, {res.seconds:.0f}s", flush=True)
        rid += 1


def ingest(folder: str, out_dir: str):
    """Add real STAAD files to the dataset (evaluated with our engine, not re-optimised)."""
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "dataset.csv")
    rid = _next_id(_load(csv_path))
    for path in sorted(glob.glob(os.path.join(folder, "*.std"))):
        try:
            inp, design, notes = infer_frame(parse_std(open(path, errors="ignore").read()))
            if design is None:
                print(f"skip {path}: {notes}")
                continue
            ev = evaluate(inp, design)
            _append(csv_path, _row(rid, "real", inp, design, ev, os.path.basename(path)))
            print(f"added {os.path.basename(path)}: ratio {ev.max_ratio:.2f}")
            rid += 1
        except Exception as exc:          # keep going on bad files
            print(f"skip {path}: {exc}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "data"))
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--pop", type=int, default=40)
    ap.add_argument("--gens", type=int, default=50)
    ap.add_argument("--from-std", dest="from_std")
    a = ap.parse_args()
    if a.from_std:
        ingest(a.from_std, a.out)
    else:
        generate(a.n, a.out, a.seed, a.pop, a.gens)
    sys.exit(0)
