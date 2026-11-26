"""Parse STAAD.Pro .std input files (the command subset used by portal frame models).

Handles: JOINT COORDINATES, MEMBER INCIDENCES, MEMBER PROPERTY (TAPERED and others kept raw),
DEFINE MATERIAL, SUPPORTS, LOAD cases with MEMBER LOAD / SELFWEIGHT, LOAD COMB,
PARAMETER blocks. Lines starting with '*' are comments. ';' separates records.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .model import FrameInput, FrameDesign, TaperedSection

SECTION_HEADS = {
    "JOINT COORDINATES": "joints",
    "MEMBER INCIDENCES": "members",
    "MEMBER PROPERTY": "property",
    "SUPPORTS": "supports",
    "MEMBER LOAD": "member_load",
    "DEFINE MATERIAL START": "material",
    "CONSTANTS": "constants",
    "START GROUP DEFINITION": "group",
}


@dataclass
class ParsedStd:
    units: str = ""
    joints: dict = field(default_factory=dict)        # id -> (x, y, z)
    members: dict = field(default_factory=dict)       # id -> (a, b)
    properties: dict = field(default_factory=dict)    # member -> {"type": "TAPERED", "values": [...]} or raw
    supports: list = field(default_factory=list)      # (joints, spec)
    material: dict = field(default_factory=dict)
    load_cases: list = field(default_factory=list)    # {"id", "title", "type", "member_loads": [...], "selfweight"}
    combinations: list = field(default_factory=list)  # {"id", "title", "factors": {case: factor}}
    parameters: list = field(default_factory=list)    # raw parameter lines
    design_code: str = ""
    commands: list = field(default_factory=list)      # other commands, kept raw
    warnings: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "units": self.units,
            "joints": {k: list(v) for k, v in self.joints.items()},
            "members": {k: list(v) for k, v in self.members.items()},
            "properties": self.properties,
            "supports": self.supports,
            "material": self.material,
            "load_cases": self.load_cases,
            "combinations": self.combinations,
            "parameters": self.parameters,
            "design_code": self.design_code,
            "warnings": self.warnings,
        }


def expand_list(tokens: list[str], universe=None) -> list[int]:
    """'5 TO 8 10' -> [5, 6, 7, 8, 10]; 'ALL' -> universe."""
    out: list[int] = []
    i = 0
    while i < len(tokens):
        t = tokens[i].upper()
        if t == "ALL":
            return sorted(universe or [])
        if t == "TO" and out and i + 1 < len(tokens):
            end = int(float(tokens[i + 1]))
            out.extend(range(out[-1] + 1, end + 1))
            i += 2
            continue
        try:
            out.append(int(float(t)))
        except ValueError:
            break
        i += 1
    return out


def _split_list_and_rest(tokens: list[str]):
    """Split '5 TO 8 UNI GY -0.9' into (['5','TO','8'], ['UNI','GY','-0.9'])."""
    for i, t in enumerate(tokens):
        u = t.upper()
        if u in ("TO", "ALL"):
            continue
        try:
            float(u)
        except ValueError:
            return tokens[:i], tokens[i:]
    return tokens, []


def _records(text: str) -> list[str]:
    """Logical records: strip comments, join '-' continuations, split on ';'."""
    lines = []
    buf = ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("*"):
            continue
        if line.endswith("-"):
            buf += line[:-1] + " "
            continue
        line = buf + line
        buf = ""
        for part in line.split(";"):
            part = part.strip()
            if part:
                lines.append(part)
    return lines


def parse_std(text: str) -> ParsedStd:
    p = ParsedStd()
    mode = None
    current_case = None
    current_comb = None
    in_parameter = False

    for rec in _records(text):
        u = rec.upper()
        toks = rec.split()

        # --- section headers -------------------------------------------------
        head = next((h for h in SECTION_HEADS if u.startswith(h)), None)
        if head:
            mode = SECTION_HEADS[head]
            rest = rec[len(head):].strip()
            if mode == "material":
                p.material = {}
            if rest and mode in ("joints", "members"):
                rec, u, toks = rest, rest.upper(), rest.split()
            else:
                continue
        if u.startswith("END DEFINE MATERIAL") or u.startswith("END GROUP"):
            mode = None
            continue
        if u.startswith("DEFINE") and not head:
            mode = None
            p.commands.append(rec)
            continue
        if u.startswith("UNIT"):
            p.units = rec[4:].strip()
            continue
        if u.startswith("LOAD COMB"):
            parts = rec.split(None, 3)
            current_comb = {"id": int(parts[2]), "title": parts[3] if len(parts) > 3 else "", "factors": {}}
            p.combinations.append(current_comb)
            current_case, mode = None, "comb"
            continue
        m = re.match(r"LOAD\s+(\d+)(.*)$", rec, re.I)
        if m and not u.startswith("LOAD LIST"):
            rest = m.group(2)
            title = re.search(r"TITLE\s+(.*)$", rest, re.I)
            lt = re.search(r"LOADTYPE\s+(.+?)(?:\s+TITLE|$)", rest, re.I)
            current_case = {"id": int(m.group(1)),
                            "title": (title.group(1).strip() if title else rest.strip()),
                            "type": (lt.group(1).strip() if lt else ""),
                            "member_loads": [], "selfweight": None}
            p.load_cases.append(current_case)
            current_comb, mode = None, "case"
            continue
        if u.startswith("SELFWEIGHT") and current_case is not None:
            current_case["selfweight"] = rec
            continue
        if u.startswith("PARAMETER"):
            in_parameter, mode = True, "parameter"
            continue
        if u.startswith("CODE") and in_parameter:
            p.design_code = rec[4:].strip()
            p.parameters.append(rec)
            continue
        if u.startswith(("PERFORM", "FINISH", "LOAD LIST", "DEFINE ENVELOPE", "END DEFINE ENVELOPE",
                         "CHANGE", "STAAD", "START JOB", "END JOB", "INPUT WIDTH", "SET ")):
            if u.startswith("FINISH"):
                in_parameter = False
            p.commands.append(rec)
            if not in_parameter:
                mode = None
            continue

        # --- section bodies -------------------------------------------------
        try:
            if mode == "joints":
                vals = [float(t) for t in toks]
                p.joints[int(vals[0])] = (vals[1], vals[2], vals[3] if len(vals) > 3 else 0.0)
            elif mode == "members":
                vals = [int(float(t)) for t in toks]
                p.members[vals[0]] = (vals[1], vals[2])
            elif mode == "property":
                lst, rest = _split_list_and_rest(toks)
                ms = expand_list(lst, p.members.keys())
                if rest and rest[0].upper() == "TAPERED":
                    spec = {"type": "TAPERED", "values": [float(x) for x in rest[1:]]}
                else:
                    spec = {"type": "RAW", "text": " ".join(rest)}
                for mm in ms:
                    p.properties[mm] = spec
            elif mode == "supports":
                lst, rest = _split_list_and_rest(toks)
                if not lst:
                    mode = None
                    p.commands.append(rec)
                    continue
                p.supports.append({"joints": expand_list(lst, p.joints.keys()), "spec": " ".join(rest)})
            elif mode == "material":
                if len(toks) >= 2:
                    p.material[toks[0].upper()] = " ".join(toks[1:])
            elif mode == "member_load" and current_case is not None:
                lst, rest = _split_list_and_rest(toks)
                ms = expand_list(lst, p.members.keys())
                if len(rest) >= 3:
                    current_case["member_loads"].append(
                        {"members": ms, "kind": rest[0].upper(), "direction": rest[1].upper(),
                         "values": [float(x) for x in rest[2:] if _isnum(x)]})
            elif mode == "comb" and current_comb is not None:
                for i in range(0, len(toks) - 1, 2):
                    current_comb["factors"][int(float(toks[i]))] = float(toks[i + 1])
            elif mode == "parameter":
                p.parameters.append(rec)
            else:
                p.commands.append(rec)
        except (ValueError, IndexError):
            p.warnings.append(f"Could not read: {rec}")
    return p


def _isnum(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def infer_frame(p: ParsedStd) -> tuple[FrameInput, FrameDesign | None, list[str]]:
    """Recover form inputs (and the current sections) from a parsed gable portal frame."""
    notes: list[str] = []
    if not p.joints:
        raise ValueError("No joints found in file")
    pts = {j: (x, y) for j, (x, y, _z) in p.joints.items()}
    bases = sorted([j for j, (x, y) in pts.items() if abs(y) < 1e-6], key=lambda j: pts[j][0])
    if len(bases) < 2:
        raise ValueError("Expected two base joints at y = 0")
    xl, xr = pts[bases[0]][0], pts[bases[-1]][0]
    span = xr - xl
    eave_candidates = [j for j, (x, y) in pts.items() if abs(x - xl) < 1e-6 and y > 0]
    eave = min(eave_candidates, key=lambda j: pts[j][1]) if eave_candidates else None
    ridge = max(pts, key=lambda j: pts[j][1])
    H = pts[eave][1] if eave else 0.0
    R = pts[ridge][1]
    slope = (R - H) / (span / 2) if span else 0.0

    inp = FrameInput(span=round(span, 4), eave_height=round(H, 4), roof_slope=round(slope, 5))

    # loads: try to recover per-m values; bay spacing is unknown so report the line loads
    for lc in p.load_cases:
        t = (lc["type"] + " " + lc["title"]).upper()
        gy = sum(v["values"][0] for v in lc["member_loads"] if v["direction"] == "GY" and v["values"])
        if "LIVE" in t and gy:
            notes.append(f"Roof live line load {abs(gy):.3f} kN/m; at 0.75 kN/m2 that is a bay of "
                         f"{abs(gy) / 0.75:.2f} m")
            inp.bay_spacing = round(abs(gy) / 0.75, 2)
            inp.live_load = 0.75
        elif "DEAD" in t and gy:
            notes.append(f"Dead line load on rafters {abs(gy):.3f} kN/m")
    if inp.bay_spacing:
        dl = next((lc for lc in p.load_cases if "DEAD" in (lc["type"] + lc["title"]).upper()), None)
        if dl:
            gy = sum(v["values"][0] for v in dl["member_loads"] if v["direction"] == "GY" and v["values"])
            inp.dead_load = round(abs(gy) / inp.bay_spacing, 3)
            inp.collateral_load = 0.0

    for prm in p.parameters:
        mm = re.match(r"FYLD\s+([\d.eE+]+)", prm, re.I)
        if mm:
            inp.fy = float(mm.group(1)) / 1000
        mm = re.match(r"FU\s+([\d.eE+]+)", prm, re.I)
        if mm:
            inp.fu = float(mm.group(1)) / 1000
    for s in p.supports:
        if bases[0] in s["joints"]:
            inp.base = "pinned" if "MZ" in s["spec"].upper() or "PINNED" in s["spec"].upper() else "fixed"

    # sections: the member from the left eave toward the ridge, and the one from the ridge
    design = None
    try:
        col = next(m for m, (a, b) in p.members.items() if {a, b} == {bases[0], eave})
        eave_raf = next(m for m, (a, b) in p.members.items() if eave in (a, b) and m != col)
        splice = [x for x in p.members[eave_raf] if x != eave][0]
        ridge_raf = next(m for m, (a, b) in p.members.items() if {a, b} == {ridge, splice})

        def sec(m):
            v = p.properties[m]["values"]
            return TaperedSection(v[0], v[1], v[2], v[3], v[4])
        xs = pts[splice][0] - xl
        design = FrameDesign(sec(col), sec(eave_raf), sec(ridge_raf), round(xs / (span / 2), 4))
    except (StopIteration, KeyError, IndexError):
        notes.append("Member layout or TAPERED properties did not match the gable template; "
                     "sections not recovered.")
    return inp, design, notes
