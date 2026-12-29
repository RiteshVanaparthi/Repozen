from __future__ import annotations

from repozen.models import CodeImport, Dependency
from repozen.services.dependency_reachability import assess_dependency_reachability


def _dependency(name: str, ecosystem: str = "PyPI") -> Dependency:
    return Dependency(
        repository_id="repo",
        snapshot_id="snapshot",
        ecosystem=ecosystem,
        name=name,
        manifest_path="requirements.txt",
    )


def _import(path: str, module: str, line: int = 1) -> CodeImport:
    return CodeImport(
        repository_id="repo",
        snapshot_id="snapshot",
        file_id="file",
        path=path,
        module=module,
        line=line,
    )


def test_dependency_import_in_entry_point_is_probable_not_proven_reachability() -> None:
    result = assess_dependency_reachability(
        _dependency("PyYAML"),
        [_import("app/main.py", "yaml", 12)],
        {"app/main.py"},
    )

    assert result["status"] == "probable_reachable"
    assert result["confidence"] == "medium"
    assert result["vulnerable_code_path"] == "not_established"
    assert result["evidence"] == [{"path": "app/main.py", "line": 12, "module": "yaml"}]


def test_dependency_import_outside_entry_point_is_only_apparent_use() -> None:
    result = assess_dependency_reachability(
        _dependency("requests"),
        [_import("app/client.py", "requests.sessions", 8)],
        {"app/main.py"},
    )

    assert result["status"] == "appears_used"
    assert result["confidence"] == "low"
    assert "execution reachability" in result["rationale"]


def test_missing_import_is_unknown_and_scoped_package_matches_subpath() -> None:
    unknown = assess_dependency_reachability(_dependency("requests"), [], set())
    matched = assess_dependency_reachability(
        _dependency("@scope/pkg", "npm"),
        [_import("src/index.ts", "@scope/pkg/client", 4)],
        {"src/index.ts"},
    )

    assert unknown["status"] == "unknown"
    assert "does not prove" in unknown["rationale"]
    assert matched["status"] == "probable_reachable"
