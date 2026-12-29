"""Manifest/lockfile parsers, symbol extraction, incremental indexing, and dependency graph."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from conftest import csrf_headers, register, workspace_id
from fastapi.testclient import TestClient

from repozen.indexing.dependencies import (
    _poetry_constraint_matches,
    _select_poetry_package,
    parse_manifests,
)
from repozen.indexing.symbols import extract_symbols
from repozen.jobs.queue import wait_for_job

API = "/api/v1"


def test_poetry_constraint_matching_handles_caret_tilde_and_comparators() -> None:
    assert _poetry_constraint_matches("2.1.0", "^2.0") is True
    assert _poetry_constraint_matches("3.0.0", "^2.0") is False
    assert _poetry_constraint_matches("1.2.9", "~1.2.3") is True
    assert _poetry_constraint_matches("1.3.0", "~1.2.3") is False
    assert _poetry_constraint_matches("1.4.9", "~=1.4.5") is True
    assert _poetry_constraint_matches("1.5.0", "~=1.4.5") is False
    assert _poetry_constraint_matches("0.0.5", "^0.0") is True
    assert _poetry_constraint_matches("0.1.0", "^0.0") is False


def test_poetry_package_selection_rejects_conflicts_and_ambiguous_versions() -> None:
    candidates = [
        {"version": "1.2.0"},
        {"version": "1.3.0"},
    ]
    assert _select_poetry_package(candidates, "^1.2.1") == candidates[1]
    assert _select_poetry_package(candidates, "^2.0") is None
    assert _select_poetry_package([candidates[0]], "^2.0") is None


def test_parse_package_lock_v2_direct_and_transitive_chains() -> None:
    lock = {
        "name": "demo",
        "lockfileVersion": 3,
        "packages": {
            "": {"dependencies": {"express": "^4.18.2"}},
            "node_modules/express": {
                "version": "4.18.2",
                "dependencies": {"accepts": "~1.3.8"},
            },
            "node_modules/accepts": {
                "version": "1.3.8",
                "dependencies": {"mime-types": "~2.1.34"},
            },
            "node_modules/mime-types": {"version": "2.1.35"},
        },
    }
    res = parse_manifests({"package-lock.json": json.dumps(lock)})
    by_name = {d.name: d for d in res.dependencies}
    assert by_name["express"].direct is True
    assert by_name["express"].version == "4.18.2"
    assert by_name["accepts"].direct is False
    assert by_name["accepts"].metadata["chain"] == ["express@4.18.2", "accepts@1.3.8"]
    assert by_name["mime-types"].metadata["chain"] == [
        "express@4.18.2",
        "accepts@1.3.8",
        "mime-types@2.1.35",
    ]


def _lockfile_fixture(name: str) -> str:
    fixture = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "dependency-locks"
    return (fixture / name).read_text(encoding="utf-8")


def test_parse_yarn_classic_lock_resolves_direct_and_transitive_dependencies() -> None:
    result = parse_manifests(
        {
            "app/package.json": _lockfile_fixture("yarn-classic-package.json"),
            "app/yarn.lock": _lockfile_fixture("yarn-classic.lock"),
        }
    )
    dependencies = {item.name: item for item in result.dependencies}
    assert dependencies["react"].version == "18.2.0"
    assert dependencies["react"].direct is True
    assert dependencies["react"].scope == "runtime"
    assert dependencies["typescript"].direct is True
    assert dependencies["typescript"].scope == "dev"
    assert dependencies["loose-envify"].direct is False
    assert dependencies["js-tokens"].metadata["chain"] == [
        "react@18.2.0",
        "loose-envify@1.4.0",
        "js-tokens@4.0.0",
    ]
    assert not any("yarn.lock is not parsed yet" in warning for warning in result.warnings)


def test_parse_yarn_berry_lock_with_scoped_package_descriptors() -> None:
    result = parse_manifests(
        {
            "app/package.json": _lockfile_fixture("yarn-berry-package.json"),
            "app/yarn.lock": _lockfile_fixture("yarn-berry.lock"),
        }
    )
    dependencies = {item.name: item for item in result.dependencies}
    assert dependencies["@scope/root"].version == "1.2.0"
    assert dependencies["@scope/root"].direct is True
    assert dependencies["@scope/child"].direct is False
    assert dependencies["@scope/child"].metadata["chain"] == [
        "@scope/root@1.2.0",
        "@scope/child@2.1.0",
    ]
    assert dependencies["legacy-alias"].version == "3.2.1"
    assert dependencies["legacy-alias"].direct is True


def test_parse_pnpm_v6_and_v9_lockfiles_resolves_dependency_chains() -> None:
    v6 = parse_manifests(
        {"app/pnpm-lock.yaml": _lockfile_fixture("pnpm-v6.yaml")}
    )
    v6_dependencies = {item.name: item for item in v6.dependencies}
    assert v6_dependencies["root-v6"].direct is True
    assert v6_dependencies["transitive-v6"].metadata["chain"] == [
        "root-v6@1.0.0",
        "transitive-v6@2.0.0",
    ]

    v9 = parse_manifests(
        {"app/pnpm-lock.yaml": _lockfile_fixture("pnpm-v9.yaml")}
    )
    v9_dependencies = {item.name: item for item in v9.dependencies}
    assert v9_dependencies["root-v9"].direct is True
    assert v9_dependencies["root-v9"].requirement == "^1.0.0"
    assert v9_dependencies["transitive-v9"].metadata["chain"] == [
        "root-v9@1.0.0",
        "transitive-v9@2.0.0",
    ]


def test_malformed_and_ambiguous_javascript_lockfiles_warn_without_guessing() -> None:
    malformed_yarn = parse_manifests(
        {"app/yarn.lock": _lockfile_fixture("yarn-malformed.lock")}
    )
    assert not malformed_yarn.dependencies
    assert any(
        "No valid package entries found in yarn.lock" in warning
        for warning in malformed_yarn.warnings
    )

    malformed_pnpm = parse_manifests(
        {"app/pnpm-lock.yaml": _lockfile_fixture("pnpm-malformed.yaml")}
    )
    assert not malformed_pnpm.dependencies
    assert any("Invalid pnpm-lock.yaml" in warning for warning in malformed_pnpm.warnings)

    duplicate_pnpm = parse_manifests(
        {"app/pnpm-lock.yaml": _lockfile_fixture("pnpm-duplicate-key.yaml")}
    )
    assert not duplicate_pnpm.dependencies
    assert any("duplicate YAML key" in warning for warning in duplicate_pnpm.warnings)

    ambiguous_pnpm = parse_manifests(
        {"app/pnpm-lock.yaml": _lockfile_fixture("pnpm-ambiguous.yaml")}
    )
    shared = [item for item in ambiguous_pnpm.dependencies if item.name == "shared"]
    assert len(shared) == 1
    assert shared[0].metadata["dependency_path_complete"] is False
    assert any("ambiguous locked versions" in warning for warning in ambiguous_pnpm.warnings)


def test_parse_python_java_go_rust_and_malformed_manifests() -> None:
    files = {
        "requirements.txt": "-r base.txt\nFlask==3.0.0\nrequests>=2.31.0\n",
        "base.txt": "click==8.1.7\n",
        "pyproject.toml": (
            '[project]\nname = "app"\ndependencies = ["httpx==0.27.2"]\n'
            '[tool.poetry.dependencies]\npython = "^3.12"\npydantic = "==2.9.2"\n'
        ),
        "pom.xml": (
            "<project><properties><jackson.ver>2.17.0</jackson.ver></properties>"
            "<dependencies><dependency><groupId>com.fasterxml.jackson.core</groupId>"
            "<artifactId>jackson-databind</artifactId><version>${jackson.ver}</version>"
            "</dependency></dependencies></project>"
        ),
        "build.gradle": (
            "implementation 'org.slf4j:slf4j-api:2.0.13'\n"
            "testImplementation 'junit:junit:4.13.2'\n"
        ),
        "go.mod": (
            "module example.com/app\nrequire (\n"
            "\tgithub.com/gin-gonic/gin v1.9.1\n"
            "\tgolang.org/x/text v0.14.0 // indirect\n)\n"
        ),
        "Cargo.toml": '[dependencies]\nserde = "=1.0.200"\n',
        "package.json": "{not-valid-json",
        "yarn.lock": "# yarn lockfile v1",
    }
    res = parse_manifests(files)
    coords = {(d.ecosystem, d.name, d.version) for d in res.dependencies}
    assert ("PyPI", "flask", "3.0.0") in coords
    assert ("PyPI", "httpx", "0.27.2") in coords
    assert ("PyPI", "pydantic", "2.9.2") in coords
    assert ("Maven", "com.fasterxml.jackson.core:jackson-databind", "2.17.0") in coords
    assert ("Maven", "org.slf4j:slf4j-api", "2.0.13") in coords
    assert ("Go", "github.com/gin-gonic/gin", "1.9.1") in coords
    assert ("crates.io", "serde", "1.0.200") in coords
    # Warnings recorded for malformed JSON and malformed yarn.lock
    assert any("Invalid package.json" in w for w in res.warnings)
    assert any("No valid package entries found in yarn.lock" in w for w in res.warnings)


def test_parse_poetry_lock_resolved_versions_scopes_chains_and_markers() -> None:
    fixture = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "poetry-app"
    result = parse_manifests(
        {
            "pyproject.toml": (fixture / "pyproject.toml").read_text(encoding="utf-8"),
            "poetry.lock": (fixture / "poetry.lock").read_text(encoding="utf-8"),
        }
    )
    dependencies = {
        (dependency.name, dependency.version): dependency for dependency in result.dependencies
    }

    alpha = dependencies[("alpha-lib", "1.2.0")]
    middle = dependencies[("middle-lib", "2.1.0")]
    leaf = dependencies[("leaf-lib", "3.2.0")]
    pytest = dependencies[("pytest", "8.3.4")]
    pluggy = dependencies[("pluggy", "1.5.0")]
    platform = dependencies[("platformlib", "1.1.4")]
    assert alpha.direct is True and alpha.scope == "runtime"
    assert middle.direct is False and middle.depth == 1
    assert middle.metadata["chain"] == ["alpha-lib@1.2.0", "middle-lib@2.1.0"]
    assert leaf.direct is False and leaf.depth == 2
    assert leaf.metadata["chain"] == [
        "alpha-lib@1.2.0",
        "middle-lib@2.1.0",
        "leaf-lib@3.2.0",
    ]
    assert pytest.direct is True and pytest.scope == "dev:test"
    assert pluggy.direct is False and pluggy.metadata["chain"] == ["pytest@8.3.4", "pluggy@1.5.0"]
    assert platform.direct is True and platform.metadata["marker"] == ">=3.12"
    assert ("middle-lib", "1.9.0") in dependencies
    assert dependencies[("middle-lib", "1.9.0")].metadata["dependency_path_complete"] is False
    assert leaf.metadata["dependency_path_complete"] is True
    assert not any("poetry.lock is not parsed yet" in warning for warning in result.warnings)


def test_invalid_poetry_lock_keeps_pyproject_direct_requirements() -> None:
    result = parse_manifests(
        {
            "pyproject.toml": '[project]\ndependencies = ["httpx>=0.27"]\n',
            "poetry.lock": "[[package]\nname = \"broken\"\n",
        }
    )
    assert any(
        dependency.name == "httpx" and dependency.direct for dependency in result.dependencies
    )
    assert any("Could not parse poetry.lock" in warning for warning in result.warnings)


def test_symbol_and_import_extraction_across_languages() -> None:
    py_syms, py_imps, py_parser = extract_symbols(
        "app/svc.py",
        "Python",
        (
            "import os\nfrom pathlib import Path\n\n"
            "class Service:\n    def run(self, x):\n        return x\n"
        ),
    )
    assert py_parser.startswith(("tree-sitter:", "heuristic:"))
    assert any(s.qualified_name == "Service.run" and s.kind == "method" for s in py_syms)
    assert any(i.module == "pathlib" for i in py_imps)

    ts_syms, ts_imps, _ = extract_symbols(
        "src/index.ts",
        "TypeScript",
        (
            "import { foo } from './bar';\n"
            "export interface Config { ok: boolean }\n"
            "export function start() { return 1; }\n"
        ),
    )
    assert any(s.name == "start" for s in ts_syms)
    assert any(i.module == "./bar" for i in ts_imps)


def test_incremental_indexing_and_dependency_graph(client: TestClient) -> None:
    lock = {
        "name": "web",
        "lockfileVersion": 3,
        "packages": {
            "": {"dependencies": {"express": "^4.18.2"}},
            "node_modules/express": {
                "version": "4.18.2",
                "dependencies": {"cookie": "0.5.0"},
            },
            "node_modules/cookie": {"version": "0.5.0"},
        },
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("package-lock.json", json.dumps(lock))
        zf.writestr("index.js", "const express = require('express');\n")
    data = register(client)
    ws = workspace_id(data)
    hdrs = csrf_headers(client)

    upload = client.post(
        f"{API}/workspaces/{ws}/repositories/upload",
        files={"file": ("web.zip", buf.getvalue(), "application/zip")},
        headers=hdrs,
    )
    assert upload.status_code == 202
    repo_id = upload.json()["repository"]["id"]
    j1 = wait_for_job(upload.json()["job"]["id"], timeout=30)
    assert j1 and j1.status == "succeeded"

    # Dependency graph must contain nodes and edges
    graph = client.get(f"{API}/repositories/{repo_id}/dependencies/graph").json()
    node_names = {n["name"] for n in graph["nodes"]}
    assert {"express", "cookie"}.issubset(node_names)
    assert len(graph["edges"]) >= 1

    # Incremental re-index without force skips re-extraction
    reindex = client.post(f"{API}/repositories/{repo_id}/index", headers=hdrs)
    assert reindex.status_code == 202
    j2 = wait_for_job(reindex.json()["job"]["id"], timeout=30)
    assert j2 and j2.status == "succeeded"
    assert j2.result.get("incremental_skipped") is True

    # Forced re-index runs full pipeline
    forced = client.post(
        f"{API}/repositories/{repo_id}/index",
        params={"force": "true"},
        headers=hdrs,
    )
    assert forced.status_code == 202
    j3 = wait_for_job(forced.json()["job"]["id"], timeout=30)
    assert j3 and j3.status == "succeeded"
    assert not j3.result.get("incremental_skipped")
