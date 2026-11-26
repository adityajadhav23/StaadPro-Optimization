"""Genetic algorithm that minimises frame weight subject to the code checks.

Variables are indices into fabrication lists (discrete plate sizes), so every design is buildable.
Constraint handling: feasibility first (Deb's rules) - a feasible design always beats an
infeasible one; infeasible designs are ranked by total violation.
A greedy pass at the end tries stepping each plate down while the design still passes.
"""
from __future__ import annotations

from dataclasses import dataclass
import random
import time

import numpy as np

from .model import FrameInput, FrameDesign, TaperedSection
from .checks import evaluate, Evaluation

DEPTHS = [round(0.30 + 0.025 * i, 3) for i in range(49)]          # 0.30 .. 1.50 m
WEBS = [0.004, 0.005, 0.006, 0.008, 0.010, 0.012]
FLANGE_W = [round(0.150 + 0.025 * i, 3) for i in range(11)]      # 0.150 .. 0.400 m
FLANGE_T = [0.006, 0.008, 0.010, 0.012, 0.016, 0.020, 0.025]
SPLICE = [round(0.15 + 0.025 * i, 3) for i in range(13)]         # 0.15 .. 0.45 of half-span

GENES = [
    ("col_d", DEPTHS), ("col_tw", WEBS), ("col_bf", FLANGE_W), ("col_tf", FLANGE_T),
    ("eave_d", DEPTHS), ("raf1_tw", WEBS), ("raf1_bf", FLANGE_W), ("raf1_tf", FLANGE_T),
    ("splice_d", DEPTHS),
    ("ridge_d", DEPTHS), ("raf2_tw", WEBS), ("raf2_bf", FLANGE_W), ("raf2_tf", FLANGE_T),
    ("splice_ratio", SPLICE),
]
NG = len(GENES)


def _nearest(lst, v):
    return int(np.argmin([abs(x - v) for x in lst]))


def repair(x: list[int]) -> list[int]:
    x = [min(max(int(v), 0), len(GENES[i][1]) - 1) for i, v in enumerate(x)]
    # STAAD needs start depth > end depth: splice must be shallower than eave and ridge
    lim = min(x[4], x[9]) - 2
    if x[8] > lim:
        x[8] = max(lim, 0)
    if x[8] >= min(x[4], x[9]):
        x[4] = max(x[4], x[8] + 2)
        x[9] = max(x[9], x[8] + 2)
    return x


def decode(x: list[int]) -> FrameDesign:
    v = [GENES[i][1][x[i]] for i in range(NG)]
    col = TaperedSection(v[0], v[1], v[0], v[2], v[3])
    r1 = TaperedSection(v[4], v[5], v[8], v[6], v[7])
    r2 = TaperedSection(v[9], v[10], v[8], v[11], v[12])
    return FrameDesign(col, r1, r2, v[13])


def encode(d: FrameDesign) -> list[int]:
    v = [d.column.d_start, d.column.tw, d.column.bf, d.column.tf,
         d.rafter_eave.d_start, d.rafter_eave.tw, d.rafter_eave.bf, d.rafter_eave.tf,
         d.rafter_eave.d_end,
         d.rafter_ridge.d_start, d.rafter_ridge.tw, d.rafter_ridge.bf, d.rafter_ridge.tf,
         d.splice_ratio]
    return repair([_nearest(GENES[i][1], v[i]) for i in range(NG)])


def heuristic_seed(inp: FrameInput) -> FrameDesign:
    """Rule-of-thumb starting design scaled from span (similar proportions to the sample)."""
    L = inp.span
    d_eave = min(1.5, max(0.45, L / 33))
    return FrameDesign(
        TaperedSection(d_eave * 0.8, 0.008, d_eave * 0.8, 0.25, 0.012),
        TaperedSection(d_eave, 0.006, d_eave / 2, 0.2, 0.010),
        TaperedSection(d_eave, 0.006, d_eave / 2, 0.2, 0.010),
        0.35,
    )


@dataclass
class OptResult:
    design: FrameDesign
    evaluation: Evaluation
    history: list           # (generation, best weight kN, feasible)
    evaluations: int
    seconds: float


class _Evaluator:
    def __init__(self, inp):
        self.inp = inp
        self.cache: dict = {}

    def __call__(self, x):
        key = tuple(x)
        if key not in self.cache:
            self.cache[key] = evaluate(self.inp, decode(list(key)))
        return self.cache[key]


def _better(a: Evaluation, b: Evaluation) -> bool:
    if a.feasible and b.feasible:
        return a.weight_kn < b.weight_kn
    if a.feasible != b.feasible:
        return a.feasible
    return a.violation < b.violation


def optimise(inp: FrameInput, seeds: list[FrameDesign] | None = None, pop_size: int = 40,
             generations: int = 50, seed: int = 1, progress=None, patience: int = 15) -> OptResult:
    rng = random.Random(seed)
    ev = _Evaluator(inp)
    t0 = time.time()

    starts = [encode(d) for d in (seeds or [])] + [encode(heuristic_seed(inp))]
    pop = []
    for s in starts:
        pop.append(s)
        for _ in range(3):
            pop.append(repair([g + rng.randint(-2, 2) for g in s]))
    while len(pop) < pop_size:
        pop.append(repair([rng.randrange(len(GENES[i][1])) for i in range(NG)]))
    pop = pop[:pop_size]
    fits = [ev(x) for x in pop]

    history = []
    best_i = min(range(len(pop)), key=lambda i: (not fits[i].feasible, fits[i].violation, fits[i].weight_kn))
    best, best_e = pop[best_i], fits[best_i]
    stall = 0

    def pick():
        a, b = rng.randrange(len(pop)), rng.randrange(len(pop))
        return pop[a] if _better(fits[a], fits[b]) else pop[b]

    for gen in range(generations):
        children = [best]
        while len(children) < pop_size:
            p1, p2 = pick(), pick()
            child = [p1[i] if rng.random() < 0.5 else p2[i] for i in range(NG)]
            for i in range(NG):
                if rng.random() < 1.0 / NG * 1.5:
                    child[i] += rng.choice([-2, -1, 1, 2])
            children.append(repair(child))
        pop = children
        fits = [ev(x) for x in pop]
        improved = False
        for x, f in zip(pop, fits):
            if _better(f, best_e):
                best, best_e, improved = x, f, True
        stall = 0 if improved else stall + 1
        history.append([gen + 1, round(best_e.weight_kn, 3), best_e.feasible])
        if progress:
            progress(gen + 1, generations, best_e)
        if stall >= patience and best_e.feasible:
            break

    # greedy refinement: step each gene down one position while still feasible and lighter
    changed = True
    while changed and best_e.feasible:
        changed = False
        for i in range(NG):
            if i == NG - 1:
                trials = [best[i] - 1, best[i] + 1]
            else:
                trials = [best[i] - 1]
            for tv in trials:
                cand = list(best)
                cand[i] = tv
                cand = repair(cand)
                if cand == best:
                    continue
                f = ev(cand)
                if f.feasible and f.weight_kn < best_e.weight_kn - 1e-9:
                    best, best_e, changed = cand, f, True

    return OptResult(decode(best), best_e, history, len(ev.cache), time.time() - t0)
