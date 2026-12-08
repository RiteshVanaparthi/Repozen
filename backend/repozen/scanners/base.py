"""Common scanner finding shape, fingerprinting and prioritisation."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

from repozen.security import redact_text

SEVERITY_BASE = {
    "critical": 85,
    "high": 65,
    "medium": 45,
    "low": 25,
    "info": 10,
}


@dataclass
class RawFinding:
    category: str
    scanner: str
    rule_id: str
    title: str
    severity: str = "medium"
    confidence: str = "medium"
    description: str = ""
    remediation: str = ""
    path: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    snippet: str | None = None
    package_name: str | None = None
    package_version: str | None = None
    package_ecosystem: str | None = None
    manifest_path: str | None = None
    references: list[dict[str, str]] = field(default_factory=list)
    fix_available: bool = False
    fixed_version: str | None = None
    fingerprint_key: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def fingerprint(self) -> str:
        key = "|".join(
            [
                self.category,
                self.rule_id[:200],
                self.path or "",
                self.fingerprint_key[:1000],
            ]
        )
        return hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()


def normalize_snippet(snippet: str | None, *, max_length: int = 2000) -> str | None:
    if not snippet:
        return None
    cleaned = "\n".join(line.rstrip() for line in snippet.splitlines()[:12])
    return redact_text(cleaned, max_length=max_length)


def fingerprint_context(snippet: str | None) -> str:
    """Stable context hash: whitespace-insensitive, excludes line numbers."""
    if not snippet:
        return ""
    normalized = re.sub(r"\s+", " ", snippet).strip()[:500]
    return hashlib.sha256(normalized.encode("utf-8", "replace")).hexdigest()[:24]


def compute_priority(
    *,
    severity: str,
    confidence: str,
    category: str,
    direct: bool | None = None,
    fix_available: bool = False,
    chain_length: int = 0,
    suppressed: bool = False,
) -> tuple[float, list[dict[str, Any]]]:
    factors: list[dict[str, Any]] = []
    score = float(SEVERITY_BASE.get(severity, 45))
    factors.append({"label": f"Source severity: {severity}", "delta": int(score)})

    confidence_delta = {"high": 10, "medium": 0, "low": -10}.get(confidence, 0)
    if confidence_delta:
        score += confidence_delta
        factors.append({"label": f"Confidence: {confidence}", "delta": confidence_delta})

    if category == "secret":
        score += 8
        factors.append({"label": "Exposed credential category", "delta": 8})
    if direct is True:
        score += 5
        factors.append({"label": "Direct dependency", "delta": 5})
    elif direct is False:
        score -= 5
        factors.append({"label": "Transitive dependency", "delta": -5})
        if chain_length > 3:
            score -= 5
            factors.append({"label": "Deep dependency chain", "delta": -5})
    if fix_available:
        score += 5
        factors.append({"label": "Fix version available", "delta": 5})
    if suppressed:
        score = min(score, 20)
        factors.append({"label": "Suppressed by policy", "delta": 0})
    return round(max(1.0, min(100.0, score)), 1), factors
