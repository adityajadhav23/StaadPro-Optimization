"""Simplified AISC 360-10 ASD member checks for welded (tapered) I-sections.

Implemented: compression (E3 with slender-web Qa, E7), tension (D2), flexure using F5
(slender-web members: LTB, compression flange local buckling, Rpg), shear (G2, no stiffeners),
combined H1-1. Checks run at both ends of every analysis segment.

This is a first version for the optimiser. It must be validated against STAAD's CHECK CODE
before designs are relied on.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math

import numpy as np

from .analysis import analyse, AnalysisResult
from .model import FrameInput, FrameDesign, frame_weight_kn, frame_geometry, member_length, STEEL_E

OMEGA_C = OMEGA_B = OMEGA_V = OMEGA_T = 1.67
MEMBER_NAMES = {1: "Left column", 2: "Right column", 8: "Left rafter (eave)", 7: "Left rafter (ridge)",
                6: "Right rafter (ridge)", 5: "Right rafter (eave)"}


def _capacities(pl, fy, Lz, Ly, Lb, E=STEEL_E):
    """ASD available strengths (kN, kN·m) for one plate section."""
    h, tw, bf, tf, d = pl.h, pl.tw, pl.bf, pl.tf, pl.d
    A = pl.A
    rE = math.sqrt(E / fy)

    # --- compression -----------------------------------------------------
    ht = h / tw
    if ht > 1.49 * rE:     # slender web: effective width (E7.2)
        be = 1.92 * tw * rE * (1 - 0.34 / ht * rE)
        be = min(be, h)
        Qa = (A - (h - be) * tw) / A
    else:
        Qa = 1.0
    lam_f = bf / (2 * tf)
    kc = min(max(4 / math.sqrt(ht), 0.35), 0.76)
    if lam_f > 0.64 * math.sqrt(kc * E / fy):   # slender flange (E7.1 b), simplified
        Qs = 1.415 - 0.65 * lam_f * math.sqrt(fy / (kc * E))
        Qs = max(min(Qs, 1.0), 0.9 * E * kc / (fy * lam_f ** 2))
    else:
        Qs = 1.0
    Q = Qa * Qs
    KLr = max(Lz / pl.rz, Ly / pl.ry, 1e-6)
    Fe = math.pi ** 2 * E / KLr ** 2
    if Q * fy / Fe <= 2.25:
        Fcr = Q * fy * 0.658 ** (Q * fy / Fe)
    else:
        Fcr = 0.877 * Fe
    Pc = Fcr * A / OMEGA_C
    Pt = fy * A / OMEGA_T

    # --- flexure (F5) ----------------------------------------------------
    aw = min(h * tw / (bf * tf), 10.0)
    Rpg = min(1.0, 1 - aw / (1200 + 300 * aw) * (ht - 5.7 * rE))
    rt = bf / math.sqrt(12 * (1 + aw / 6))
    Lp = 1.1 * rt * rE
    Lr = math.pi * rt * math.sqrt(E / (0.7 * fy))
    if Lb <= Lp:
        F_ltb = fy
    elif Lb <= Lr:
        F_ltb = fy - 0.3 * fy * (Lb - Lp) / (Lr - Lp)
    else:
        F_ltb = math.pi ** 2 * E / (Lb / rt) ** 2
    lam_pf = 0.38 * rE
    lam_rf = 0.95 * math.sqrt(kc * E / (0.7 * fy))
    if lam_f <= lam_pf:
        F_flb = fy
    elif lam_f <= lam_rf:
        F_flb = fy - 0.3 * fy * (lam_f - lam_pf) / (lam_rf - lam_pf)
    else:
        F_flb = 0.9 * E * kc / lam_f ** 2
    Mc = Rpg * min(F_ltb, F_flb, fy) * pl.Sz / OMEGA_B

    # --- shear (G2.1b, kv = 5) ------------------------------------------
    kv = 5.0
    lim = math.sqrt(kv * E / fy)
    if ht <= 1.10 * lim:
        Cv = 1.0
    elif ht <= 1.37 * lim:
        Cv = 1.10 * lim / ht
    else:
        Cv = 1.51 * E * kv / (ht ** 2 * fy)
    Vc = 0.6 * fy * d * tw * Cv / OMEGA_V
    return Pc, Pt, Mc, Vc


@dataclass
class MemberResult:
    member: int
    name: str
    ratio: float
    governing: str
    combination: str
    length: float


@dataclass
class Evaluation:
    weight_kn: float
    max_ratio: float
    deflection_ratio: float         # actual / allowed
    sway_ratio: float
    feasible: bool
    members: list = field(default_factory=list)
    ridge_deflection_mm: float = 0.0
    eave_sway_mm: float = 0.0
    violation: float = 0.0
    moments: dict = field(default_factory=dict)   # member -> list of (t, M) for DL+LL

    def to_dict(self) -> dict:
        return {
            "weight_kn": round(self.weight_kn, 3),
            "weight_kg": round(self.weight_kn / 9.80665 * 1000, 1),
            "max_ratio": round(self.max_ratio, 3),
            "deflection_ratio": round(self.deflection_ratio, 3),
            "sway_ratio": round(self.sway_ratio, 3),
            "ridge_deflection_mm": round(self.ridge_deflection_mm, 1),
            "eave_sway_mm": round(self.eave_sway_mm, 1),
            "feasible": self.feasible,
            "members": [m.__dict__ for m in self.members],
            "moments": self.moments,
        }


def evaluate(inp: FrameInput, design: FrameDesign, res: AnalysisResult | None = None) -> Evaluation:
    res = res or analyse(inp, design)
    fy = inp.fy * 1000.0
    model = res.model
    g = frame_geometry(inp, design.splice_ratio)
    rafter_len = member_length(g, 8) + member_length(g, 7)
    Lb = max(inp.purlin_spacing, inp.girt_spacing) * 2      # bottom-flange unbraced length (UNB)
    Ly = Lb
    strength = np.array([k == "strength" for k in res.comb_kinds])
    F = res.comb_forces[strength]                              # (ns, ne, 6)
    titles = [t for t, k in zip(res.comb_titles, res.comb_kinds) if k == "strength"]

    worst: dict = {}
    for e_idx, el in enumerate(model.elements):
        is_col = el.member in (1, 2)
        Lz = (1.2 * inp.eave_height) if is_col else 2 * rafter_len
        for end, pl in ((0, el.plate_i), (1, el.plate_j)):
            Pc, Pt, Mc, Vc = _capacities(pl, fy, Lz, Ly, Lb)
            if end == 0:
                N, V, M = F[:, e_idx, 0], F[:, e_idx, 1], F[:, e_idx, 2]
                comp = N
            else:
                N, V, M = F[:, e_idx, 3], F[:, e_idx, 4], F[:, e_idx, 5]
                comp = -N
            Pr = np.abs(comp)
            Pa = np.where(comp > 0, Pc, Pt)
            pr = Pr / Pa
            mr = np.abs(M) / Mc
            inter = np.where(pr >= 0.2, pr + 8 / 9 * mr, pr / 2 + mr)
            shear = np.abs(V) / Vc
            cand = np.stack([inter, shear])                  # (2, ns)
            k = np.unravel_index(np.argmax(cand), cand.shape)
            r = float(cand[k])
            if r > worst.get(el.member, (-1,))[0]:
                kind = ("Axial + bending (H1-1)" if k[0] == 0 else "Shear (G2)")
                worst[el.member] = (r, kind, titles[k[1]])

    members = []
    for m in (1, 8, 7, 6, 5, 2):
        r, kind, comb = worst[m]
        members.append(MemberResult(m, MEMBER_NAMES[m], round(r, 3), kind, comb,
                                    round(member_length(g, m), 3)))
    max_ratio = max(m.ratio for m in members)

    ridge = model.joint_node[8]
    eaves = (model.joint_node[3], model.joint_node[4])
    defl = res.comb_disp[[k == "deflection" for k in res.comb_kinds]]
    sway = res.comb_disp[[k == "sway" for k in res.comb_kinds]]
    dv = float(np.max(np.abs(defl[:, 3 * ridge + 1])))
    ds = float(np.max(np.abs(sway[:, [3 * eaves[0], 3 * eaves[1]]])))
    d_ratio = dv / (inp.span / inp.deflection_limit)
    s_ratio = ds / (inp.eave_height / inp.sway_limit)

    # bending moment along each member for DL+LL (for drawing)
    moments = {}
    idx = res.comb_titles.index("DL+LL")
    for m, els in model.member_elements.items():
        pts = []
        for e in els:
            el = model.elements[e]
            f = res.comb_forces[idx, e]
            if not pts:
                pts.append([round(el.t0, 4), round(float(-f[2]), 2)])
            pts.append([round(el.t1, 4), round(float(f[5]), 2)])
        moments[m] = pts

    t = inp.target_ratio
    violation = max(0.0, max_ratio - t) + max(0.0, d_ratio - 1) + max(0.0, s_ratio - 1)
    return Evaluation(frame_weight_kn(inp, design), max_ratio, d_ratio, s_ratio, violation <= 1e-9,
                      members, dv * 1000, ds * 1000, violation, moments)
