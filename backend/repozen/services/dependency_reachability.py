"""Cautious source-import evidence for vulnerable dependencies."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any

from repozen.models import CodeImport, Dependency

PYTHON_IMPORT_ALIASES = {
    "beautifulsoup4": "bs4",
    "opencv-python": "cv2",
    "pillow": "pil",
    "pyyaml": "yaml",
    "python-dateutil": "dateutil",
    "scikit-learn": "sklearn",
}


def _normalized_package_name(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(".", "_")


def _import_matches(dependency: Dependency, imported_module: str) -> bool:
    package_name = dependency.name.strip().lower()
    module = imported_module.strip().replace("\\", "/").lower()
    if not package_name or not module:
        return False
    if dependency.ecosystem.lower() in {"npm", "node"}:
        return module == package_name or module.startswith(package_name + "/")
    if dependency.ecosystem.lower() in {"pypi", "python"}:
        root_module = module.replace("/", ".").split(".", 1)[0].replace("-", "_")
        aliases = {
            _normalized_package_name(package_name),
            PYTHON_IMPORT_ALIASES.get(package_name, ""),
        }
        return root_module in aliases
    if dependency.ecosystem.lower() in {"go", "golang"}:
        return module == package_name or module.startswith(package_name.rstrip("/") + "/")
    normalized = _normalized_package_name(package_name)
    root_module = module.replace("/", ".").split(".", 1)[0].replace("-", "_")
    return root_module == normalized


def assess_dependency_reachability(
    dependency: Dependency,
    imports: Sequence[CodeImport],
    entry_points: Collection[str],
) -> dict[str, Any]:
    matches = [
        item
        for item in imports
        if _import_matches(dependency, item.module)
    ]
    matches.sort(key=lambda item: (item.path, item.line, item.module))
    evidence = [
        {"path": item.path, "line": item.line, "module": item.module}
        for item in matches[:5]
    ]
    entry_imports = [item for item in matches if item.path in entry_points]
    if entry_imports:
        status = "probable_reachable"
        confidence = "medium"
        rationale = (
            "A matching package import occurs in an indexed entry point; the vulnerable "
            "function or code path itself has not been established."
        )
    elif matches:
        status = "appears_used"
        confidence = "low"
        rationale = (
            "A matching package import was found, but execution reachability and use of "
            "the vulnerable code path are unknown."
        )
    else:
        status = "unknown"
        confidence = "low"
        rationale = (
            "No matching source import was found. This does not prove the dependency is unused "
            "or unreachable."
        )
    return {
        "status": status,
        "confidence": confidence,
        "evidence": evidence,
        "vulnerable_code_path": "not_established",
        "rationale": rationale,
    }
