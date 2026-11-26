"""Linear 2D frame analysis (direct stiffness method) for the gable portal frame.

Each tapered member is split into prismatic segments with mid-segment properties.
Shear deformation is ignored, as STAAD does for TAPERED members.
Primary load cases are solved once; combinations are built by superposition.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from .model import (FrameInput, FrameDesign, frame_geometry, member_sections, STEEL_E, STEEL_DENSITY)
from .loads import load_cases, combinations

N_SEG = 8


@dataclass
class Element:
    member: int
    i: int              # node index
    j: int
    t0: float           # position along member (0..1) at node i
    t1: float
    L: float
    c: float
    s: float
    plate_i: object     # Plate at node i
    plate_j: object
    A: float            # mid-segment properties for stiffness
    I: float


@dataclass
class Model:
    nodes: np.ndarray           # (n, 2)
    elements: list
    fixed_dofs: list
    joint_node: dict            # STAAD joint id -> node index
    member_elements: dict       # member id -> list of element indices


def build_model(inp: FrameInput, design: FrameDesign, n_seg: int = N_SEG) -> Model:
    g = frame_geometry(inp, design.splice_ratio)
    secs = member_sections(design)
    nodes: list = []
    joint_node: dict = {}

    def node_at(xy, joint=None):
        if joint is not None and joint in joint_node:
            return joint_node[joint]
        nodes.append(xy)
        idx = len(nodes) - 1
        if joint is not None:
            joint_node[joint] = idx
        return idx

    for j, xy in g.joints.items():
        node_at(xy, j)

    elements: list = []
    member_elements: dict = {}
    for m, (a, b) in g.members.items():
        (x1, y1), (x2, y2) = g.joints[a], g.joints[b]
        sec = secs[m]
        ids = [joint_node[a]]
        for k in range(1, n_seg):
            t = k / n_seg
            ids.append(node_at((x1 + (x2 - x1) * t, y1 + (y2 - y1) * t)))
        ids.append(joint_node[b])
        L_tot = math.hypot(x2 - x1, y2 - y1)
        c, s = (x2 - x1) / L_tot, (y2 - y1) / L_tot
        member_elements[m] = []
        for k in range(n_seg):
            t0, t1 = k / n_seg, (k + 1) / n_seg
            mid = sec.at((t0 + t1) / 2)
            elements.append(Element(m, ids[k], ids[k + 1], t0, t1, L_tot / n_seg, c, s,
                                    sec.at(t0), sec.at(t1), mid.A, mid.Iz))
            member_elements[m].append(len(elements) - 1)

    fixed = []
    for j in (1, 2):
        n = joint_node[j]
        fixed += [3 * n, 3 * n + 1]
        if inp.base == "fixed":
            fixed.append(3 * n + 2)
    return Model(np.array(nodes), elements, fixed, joint_node, member_elements)


def _k_local(E, A, I, L):
    a = E * A / L
    b = 12 * E * I / L ** 3
    c = 6 * E * I / L ** 2
    d = 4 * E * I / L
    e = 2 * E * I / L
    return np.array([[a, 0, 0, -a, 0, 0],
                     [0, b, c, 0, -b, c],
                     [0, c, d, 0, -c, e],
                     [-a, 0, 0, a, 0, 0],
                     [0, -b, -c, 0, b, -c],
                     [0, c, e, 0, -c, d]])


def _T(c, s):
    r = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.0]])
    T = np.zeros((6, 6))
    T[:3, :3] = r
    T[3:, 3:] = r
    return T


def _local_y_up(c, s):
    """Local y unit vector in global coords, chosen to point into the +Y half-plane (STAAD beta 0)."""
    ly = np.array([-s, c])
    if ly[1] < 0 or (abs(ly[1]) < 1e-12 and ly[0] < 0):
        ly = -ly
    return ly


@dataclass
class AnalysisResult:
    model: Model
    case_ids: list
    disp: np.ndarray            # (ncase, ndof)
    forces: np.ndarray          # (ncase, nelem, 6) local end forces [N1 V1 M1 N2 V2 M2]
    comb_ids: list
    comb_kinds: list
    comb_titles: list
    comb_disp: np.ndarray       # (ncomb, ndof)
    comb_forces: np.ndarray     # (ncomb, nelem, 6)


def analyse(inp: FrameInput, design: FrameDesign, n_seg: int = N_SEG) -> AnalysisResult:
    model = build_model(inp, design, n_seg)
    n = len(model.nodes)
    ndof = 3 * n
    E = STEEL_E
    K = np.zeros((ndof, ndof))
    cases = load_cases(inp)
    ncase = len(cases)
    F = np.zeros((ndof, ncase))
    fef_all = np.zeros((ncase, len(model.elements), 6))
    kls, Ts, dofs = [], [], []

    # distributed loads per member per case in global (wx, wy) components per unit length
    for e_idx, el in enumerate(model.elements):
        kl = _k_local(E, el.A, el.I, el.L)
        T = _T(el.c, el.s)
        kg = T.T @ kl @ T
        dof = [3 * el.i, 3 * el.i + 1, 3 * el.i + 2, 3 * el.j, 3 * el.j + 1, 3 * el.j + 2]
        K[np.ix_(dof, dof)] += kg
        kls.append(kl); Ts.append(T); dofs.append(dof)

        ly = _local_y_up(el.c, el.s)
        for ci, lc in enumerate(cases):
            wx = wy = 0.0
            if lc.selfweight:
                wy -= el.A * STEEL_DENSITY
            for ml in lc.loads:
                if el.member not in ml.members:
                    continue
                if ml.direction == "GX":
                    wx += ml.w
                elif ml.direction == "GY":
                    wy += ml.w
                elif ml.direction == "Y":
                    wx += ml.w * ly[0]
                    wy += ml.w * ly[1]
            if wx == 0 and wy == 0:
                continue
            wa = wx * el.c + wy * el.s          # local axial
            wp = -wx * el.s + wy * el.c         # local transverse
            L = el.L
            fef = np.array([wa * L / 2, wp * L / 2, wp * L * L / 12, wa * L / 2, wp * L / 2, -wp * L * L / 12])
            fef_all[ci, e_idx] = fef
            F[dof, ci] += T.T @ fef

    free = np.setdiff1d(np.arange(ndof), model.fixed_dofs)
    U = np.zeros((ndof, ncase))
    U[free] = np.linalg.solve(K[np.ix_(free, free)], F[free])

    forces = np.zeros((ncase, len(model.elements), 6))
    for e_idx in range(len(model.elements)):
        ue = U[dofs[e_idx]]                          # (6, ncase)
        ul = Ts[e_idx] @ ue
        forces[:, e_idx, :] = (kls[e_idx] @ ul).T - fef_all[:, e_idx, :]

    combs = combinations()
    case_index = {lc.id: k for k, lc in enumerate(cases)}
    C = np.zeros((len(combs), ncase))
    for r, cb in enumerate(combs):
        for cid, f in cb.factors.items():
            C[r, case_index[cid]] = f
    comb_disp = C @ U.T
    comb_forces = np.einsum("rc,cef->ref", C, forces)
    return AnalysisResult(model, [lc.id for lc in cases], U.T, forces,
                          [c.id for c in combs], [c.kind for c in combs], [c.title for c in combs],
                          comb_disp, comb_forces)
