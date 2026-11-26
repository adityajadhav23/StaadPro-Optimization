"""Design predictor (Model A in the roadmap).

v1 is a k-nearest-neighbour model over the dataset CSV: building parameters in,
section sizes out. It needs no training step, works with 10 rows, and is replaced by
LightGBM / an MLP once the dataset has a few thousand rows. Its output is only a
starting point: the GA always checks and improves it.
"""
from __future__ import annotations

import csv
import os

import numpy as np

from .model import FrameInput, FrameDesign, TaperedSection

FEATURES = ["span", "eave_height", "bay_spacing", "roof_slope", "dead_load", "collateral_load",
            "live_load", "wind_pressure", "fy"]
DESIGN_COLS = ["col_d", "col_tw", "col_bf", "col_tf", "eave_d", "raf1_tw", "raf1_bf", "raf1_tf",
               "splice_d", "ridge_d", "raf2_tw", "raf2_bf", "raf2_tf", "splice_ratio"]


def design_row(d: FrameDesign) -> dict:
    return dict(zip(DESIGN_COLS, [d.column.d_start, d.column.tw, d.column.bf, d.column.tf,
                                  d.rafter_eave.d_start, d.rafter_eave.tw, d.rafter_eave.bf,
                                  d.rafter_eave.tf, d.rafter_eave.d_end, d.rafter_ridge.d_start,
                                  d.rafter_ridge.tw, d.rafter_ridge.bf, d.rafter_ridge.tf,
                                  d.splice_ratio]))


def row_design(r: dict) -> FrameDesign:
    v = [float(r[c]) for c in DESIGN_COLS]
    return FrameDesign(TaperedSection(v[0], v[1], v[0], v[2], v[3]),
                       TaperedSection(v[4], v[5], v[8], v[6], v[7]),
                       TaperedSection(v[9], v[10], v[8], v[11], v[12]), v[13])


class KNNDesignPredictor:
    def __init__(self, csv_path: str, k: int = 3):
        self.csv_path = csv_path
        self.k = k
        self.rows: list = []
        self.X = np.zeros((0, len(FEATURES)))
        self.reload()

    def reload(self):
        self.rows = []
        if os.path.exists(self.csv_path):
            with open(self.csv_path, newline="") as f:
                self.rows = [r for r in csv.DictReader(f) if r.get("feasible", "True") == "True"]
        if self.rows:
            self.X = np.array([[float(r[c]) for c in FEATURES] for r in self.rows])
            self.mu = self.X.mean(0)
            self.sd = self.X.std(0) + 1e-9

    @property
    def size(self) -> int:
        return len(self.rows)

    def _features(self, inp: FrameInput) -> np.ndarray:
        return np.array([getattr(inp, c) for c in FEATURES], dtype=float)

    def predict(self, inp: FrameInput) -> list[tuple[FrameDesign, float]]:
        """Return up to k neighbour designs, each scaled to the new span, with distance."""
        if not self.rows:
            return []
        x = (self._features(inp) - self.mu) / self.sd
        Xn = (self.X - self.mu) / self.sd
        dist = np.linalg.norm(Xn - x, axis=1)
        out = []
        for i in np.argsort(dist)[: self.k]:
            r = self.rows[i]
            d = row_design(r)
            s = inp.span / float(r["span"])                  # depths scale roughly with span
            for sec in (d.column, d.rafter_eave, d.rafter_ridge):
                sec.d_start *= s
                sec.d_end *= s
            out.append((d, float(dist[i])))
        return out
