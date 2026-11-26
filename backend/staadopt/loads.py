"""Load cases and combinations generated from the form inputs.

Wind uses fixed placeholder pressure coefficients (below) until the IS 875 Part 3
module is written. Values are per metre run of frame = pressure x bay spacing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .model import FrameInput

RAFTERS_LEFT = (7, 8)
RAFTERS_RIGHT = (5, 6)
RAFTERS = (5, 6, 7, 8)

# Placeholder coefficients: (windward wall, leeward wall, windward roof, leeward roof) external,
# positive = towards the surface. Internal pressure coefficient +/-0.2.
CPE_WALL_WINDWARD = 0.7
CPE_WALL_LEEWARD = -0.3
CPE_ROOF_WINDWARD = -0.9
CPE_ROOF_LEEWARD = -0.5
CPI = 0.2


@dataclass
class MemberLoad:
    members: tuple
    direction: str      # "GX", "GY" (global) or "Y" (local, + = away from roof / uplift)
    w: float            # kN/m along the member


@dataclass
class LoadCase:
    id: int
    title: str
    loadtype: str
    loads: list = field(default_factory=list)
    selfweight: bool = False


@dataclass
class Combination:
    id: int
    title: str
    factors: dict       # load case id -> factor
    kind: str = "strength"   # "strength", "deflection", "sway"


def _wind_case(cid: int, title: str, p: float, bay: float, left_to_right: bool, cpi: float) -> LoadCase:
    q = p * bay
    # Walls: net inward on windward wall, net outward on leeward wall.
    windward_wall = (CPE_WALL_WINDWARD - cpi) * q          # towards building
    leeward_wall = (-CPE_WALL_LEEWARD + cpi) * q           # away from building
    # Roof: net uplift (local +Y) = -(cpe - cpi)
    windward_roof = -(CPE_ROOF_WINDWARD - cpi) * q
    leeward_roof = -(CPE_ROOF_LEEWARD - cpi) * q
    s = 1.0 if left_to_right else -1.0
    left_col, right_col = (windward_wall, leeward_wall) if left_to_right else (leeward_wall, windward_wall)
    roof_l, roof_r = (windward_roof, leeward_roof) if left_to_right else (leeward_roof, windward_roof)
    return LoadCase(cid, title, "Wind", [
        MemberLoad((1,), "GX", round(s * left_col, 3)),
        MemberLoad((2,), "GX", round(s * right_col, 3)),
        MemberLoad(RAFTERS_LEFT, "Y", round(roof_l, 3)),
        MemberLoad(RAFTERS_RIGHT, "Y", round(roof_r, 3)),
    ])


def load_cases(inp: FrameInput) -> list[LoadCase]:
    bay = inp.bay_spacing
    p = inp.wind_pressure
    return [
        LoadCase(1, "DL", "Dead", [MemberLoad(RAFTERS, "GY", round(-inp.dead_load * bay, 3)),
                                   MemberLoad(RAFTERS, "GY", round(-inp.collateral_load * bay, 3))],
                 selfweight=True),
        LoadCase(2, "LL", "Roof Live", [MemberLoad(RAFTERS, "GY", round(-inp.live_load * bay, 3))]),
        _wind_case(3, "WL1 LEFT TO RIGHT INTERNAL PRESSURE", p, bay, True, CPI),
        _wind_case(4, "WL2 LEFT TO RIGHT INTERNAL SUCTION", p, bay, True, -CPI),
        _wind_case(5, "WL3 RIGHT TO LEFT INTERNAL PRESSURE", p, bay, False, CPI),
        _wind_case(6, "WL4 RIGHT TO LEFT INTERNAL SUCTION", p, bay, False, -CPI),
    ]


def combinations() -> list[Combination]:
    """ASD combinations (ASCE 7 style, matching the AISC ASD check in the sample)."""
    c = [Combination(101, "DL", {1: 1.0}), Combination(102, "DL+LL", {1: 1.0, 2: 1.0})]
    n = 103
    for w in (3, 4, 5, 6):
        c.append(Combination(n, f"DL+WL{w-2}", {1: 1.0, w: 1.0})); n += 1
    for w in (3, 4, 5, 6):
        c.append(Combination(n, f"DL+0.75LL+0.75WL{w-2}", {1: 1.0, 2: 0.75, w: 0.75})); n += 1
    for w in (3, 4, 5, 6):
        c.append(Combination(n, f"0.6DL+WL{w-2}", {1: 0.6, w: 1.0})); n += 1
    c.append(Combination(201, "LL DEFLECTION", {2: 1.0}, "deflection"))
    c.append(Combination(202, "DL+LL DEFLECTION", {1: 1.0, 2: 1.0}, "deflection"))
    n = 203
    for w in (3, 4, 5, 6):
        c.append(Combination(n, f"WL{w-2} SWAY", {w: 1.0}, "sway")); n += 1
    return c
