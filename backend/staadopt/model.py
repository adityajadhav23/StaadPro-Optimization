"""Data models for a single-span gable portal frame (2D, X-Y plane, units m and kN)."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
import math


@dataclass
class FrameInput:
    """Parameters the engineer enters in the web form."""
    span: float = 30.0                # clear span between column centrelines (m)
    eave_height: float = 9.0          # base to eave (m)
    bay_spacing: float = 6.0          # gap between frames along the building (m)
    roof_slope: float = 0.1           # rise / run, 0.1 = 1:10
    dead_load: float = 0.15           # sheeting + purlins + services (kN/m2), excludes frame self-weight
    collateral_load: float = 0.10     # extra hanging loads (kN/m2)
    live_load: float = 0.75           # roof live load (kN/m2)
    wind_pressure: float = 1.0        # design wind pressure pz (kN/m2)
    fy: float = 345.0                 # steel yield strength (MPa)
    fu: float = 450.0                 # ultimate strength (MPa)
    base: str = "pinned"              # "pinned" or "fixed"
    purlin_spacing: float = 1.5       # compression-flange restraint spacing on rafters (m)
    girt_spacing: float = 1.5         # compression-flange restraint spacing on columns (m)
    deflection_limit: float = 180.0   # rafter vertical deflection limit = span / this
    sway_limit: float = 150.0         # eave sway limit = eave height / this
    target_ratio: float = 1.0         # max allowed utilisation ratio
    project_name: str = "Portal frame"

    @property
    def ridge_height(self) -> float:
        return self.eave_height + self.roof_slope * self.span / 2.0

    @property
    def slope_deg(self) -> float:
        return math.degrees(math.atan(self.roof_slope))

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ridge_height"] = self.ridge_height
        return d


@dataclass
class TaperedSection:
    """Welded I-section; depth varies linearly from d_start to d_end (STAAD TAPERED f1..f5), metres."""
    d_start: float
    tw: float
    d_end: float
    bf: float
    tf: float

    def at(self, t: float) -> "Plate":
        d = self.d_start + (self.d_end - self.d_start) * t
        return Plate(d, self.tw, self.bf, self.tf)

    def std_line(self) -> str:
        return f"TAPERED {self.d_start:.3f} {self.tw:.3f} {self.d_end:.3f} {self.bf:.3f} {self.tf:.3f}"


@dataclass
class Plate:
    """Prismatic I-section properties at one point."""
    d: float
    tw: float
    bf: float
    tf: float

    @property
    def h(self) -> float:            # clear web depth
        return self.d - 2 * self.tf

    @property
    def A(self) -> float:
        return 2 * self.bf * self.tf + self.h * self.tw

    @property
    def Iz(self) -> float:           # strong axis
        return self.bf * self.d ** 3 / 12 - (self.bf - self.tw) * self.h ** 3 / 12

    @property
    def Iy(self) -> float:           # weak axis
        return 2 * self.tf * self.bf ** 3 / 12 + self.h * self.tw ** 3 / 12

    @property
    def Sz(self) -> float:
        return self.Iz / (self.d / 2)

    @property
    def rz(self) -> float:
        return math.sqrt(self.Iz / self.A)

    @property
    def ry(self) -> float:
        return math.sqrt(self.Iy / self.A)


@dataclass
class FrameDesign:
    """Optimisation variables mapped to member sections. Symmetric frame."""
    column: TaperedSection          # base -> eave (prismatic in v1: d_start == d_end)
    rafter_eave: TaperedSection     # eave (deep) -> splice (shallow)
    rafter_ridge: TaperedSection    # ridge (deep) -> splice (shallow)
    splice_ratio: float = 0.35      # splice point distance from column / half-span ("rafter incline point")

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "FrameDesign":
        return FrameDesign(
            column=TaperedSection(**d["column"]),
            rafter_eave=TaperedSection(**d["rafter_eave"]),
            rafter_ridge=TaperedSection(**d["rafter_ridge"]),
            splice_ratio=d.get("splice_ratio", 0.35),
        )


STEEL_E = 2.05e8          # kN/m2
STEEL_DENSITY = 76.8195   # kN/m3 (as in the sample file)
STEEL_G = 7.88462e7


@dataclass
class Geometry:
    joints: dict = field(default_factory=dict)   # id -> (x, y)
    members: dict = field(default_factory=dict)  # id -> (start, end)


def frame_geometry(inp: FrameInput, splice_ratio: float) -> Geometry:
    """Joint/member numbering follows the sample Flexipol file.

    1, 2 bases; 3, 4 eaves; 8 ridge; 14, 15 rafter splice points.
    Members: 1 = left column, 2 = right column, 8 = left eave rafter (3->14),
    7 = left ridge rafter (8->14), 6 = right ridge rafter (8->15), 5 = right eave rafter (4->15).
    """
    L, H = inp.span, inp.eave_height
    R = inp.ridge_height
    xs = splice_ratio * L / 2
    ys = H + inp.roof_slope * xs
    g = Geometry()
    g.joints = {1: (0.0, 0.0), 2: (L, 0.0), 3: (0.0, H), 4: (L, H), 8: (L / 2, R),
                14: (xs, ys), 15: (L - xs, ys)}
    g.members = {1: (1, 3), 2: (2, 4), 5: (4, 15), 6: (8, 15), 7: (8, 14), 8: (3, 14)}
    return g


def member_sections(design: FrameDesign) -> dict:
    return {1: design.column, 2: design.column, 5: design.rafter_eave, 8: design.rafter_eave,
            6: design.rafter_ridge, 7: design.rafter_ridge}


def member_length(g: Geometry, m: int) -> float:
    a, b = g.members[m]
    (x1, y1), (x2, y2) = g.joints[a], g.joints[b]
    return math.hypot(x2 - x1, y2 - y1)


def frame_weight_kn(inp: FrameInput, design: FrameDesign) -> float:
    """Self-weight of one frame (kN), integrating area along each tapered member."""
    g = frame_geometry(inp, design.splice_ratio)
    w = 0.0
    for m, sec in member_sections(design).items():
        L = member_length(g, m)
        # area is linear in depth, so the mean of the end areas is exact
        w += 0.5 * (sec.at(0).A + sec.at(1).A) * L * STEEL_DENSITY
    return w
