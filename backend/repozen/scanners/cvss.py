"""CVSS v3 base-score calculation used to normalise advisory severity."""

from __future__ import annotations

import math

AV = {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}
AC = {"L": 0.77, "H": 0.44}
PR_UNCHANGED = {"N": 0.85, "L": 0.62, "H": 0.27}
PR_CHANGED = {"N": 0.85, "L": 0.68, "H": 0.5}
UI = {"N": 0.85, "R": 0.62}
CIA = {"H": 0.56, "L": 0.22, "N": 0.0}


def _roundup(value: float) -> float:
    return math.ceil(value * 10 - 1e-9) / 10


def cvss_v3_score(vector: str) -> float | None:
    try:
        if not vector.startswith("CVSS:3."):
            return None
        parts = dict(segment.split(":", 1) for segment in vector.split("/")[1:] if ":" in segment)
        scope_changed = parts.get("S", "U") == "C"
        av = AV[parts["AV"]]
        ac = AC[parts["AC"]]
        pr = (PR_CHANGED if scope_changed else PR_UNCHANGED)[parts["PR"]]
        ui = UI[parts["UI"]]
        c = CIA[parts["C"]]
        i = CIA[parts["I"]]
        a = CIA[parts["A"]]
    except (KeyError, ValueError, IndexError):
        return None
    iss = 1 - (1 - c) * (1 - i) * (1 - a)
    impact = (
        7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15
        if scope_changed
        else 6.42 * iss
    )
    exploitability = 8.22 * av * ac * pr * ui
    if impact <= 0:
        return 0.0
    if scope_changed:
        return _roundup(min(1.08 * (impact + exploitability), 10.0))
    return _roundup(min(impact + exploitability, 10.0))


def severity_from_score(score: float) -> str:
    if score >= 9.0:
        return "critical"
    if score >= 7.0:
        return "high"
    if score >= 4.0:
        return "medium"
    if score > 0:
        return "low"
    return "info"
