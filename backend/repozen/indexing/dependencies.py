"""Dependency manifest and lockfile parsers.

Supported: npm (package-lock v1/v2/v3), Yarn Classic/Berry, pnpm lockfiles, Python
(requirements.txt, pyproject.toml, Pipfile, Pipfile.lock, Poetry lock, setup.cfg), Maven
(pom.xml, Gradle string notation), Go modules and Cargo. Unsupported lockfile
formats are reported as warnings rather than guessed at.
"""

from __future__ import annotations

import configparser
import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

import yaml
from defusedxml import ElementTree as ET  # type: ignore[import-untyped]

from repozen.indexing.languages import detect_manifest_kind


def _safe_yaml_load(text: str) -> Any:
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    visited: set[int] = set()

    def reject_duplicate_keys(node: yaml.Node) -> None:
        identity = id(node)
        if identity in visited:
            return
        visited.add(identity)
        if isinstance(node, yaml.MappingNode):
            keys: set[tuple[str, str]] = set()
            for key_node, value_node in node.value:
                if isinstance(key_node, yaml.ScalarNode):
                    signature = (key_node.tag, key_node.value)
                    if signature in keys:
                        raise ValueError(f"duplicate YAML key {key_node.value!r}")
                    keys.add(signature)
                reject_duplicate_keys(key_node)
                reject_duplicate_keys(value_node)
        elif isinstance(node, yaml.SequenceNode):
            for child in node.value:
                reject_duplicate_keys(child)

    if root is not None:
        reject_duplicate_keys(root)
    return yaml.safe_load(text)


@dataclass
class ParsedDependency:
    ecosystem: str
    name: str
    version: str | None
    requirement: str | None
    direct: bool
    scope: str
    manifest_path: str
    depth: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParseResult:
    dependencies: list[ParsedDependency] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    manifests: list[str] = field(default_factory=list)

    def dedupe(self) -> None:
        seen: set[tuple[str, str, str | None, str]] = set()
        unique: list[ParsedDependency] = []
        for dep in self.dependencies:
            key = (dep.ecosystem, dep.name, dep.version, dep.manifest_path)
            if key in seen:
                continue
            seen.add(key)
            unique.append(dep)
        self.dependencies = unique


def normalize_pypi(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip()).lower()


def exact_python_version(spec: str) -> str | None:
    spec = spec.strip()
    match = re.match(r"^===\s*([^,\s]+)$", spec)
    if match:
        return match.group(1)
    match = re.match(r"^==\s*([^,\s*]+)$", spec)
    if match:
        return match.group(1)
    return None


def clean_requirement_name(raw: str) -> tuple[str, str]:
    name = raw.strip()
    marker = ""
    if ";" in name:
        name, marker = name.split(";", 1)
        marker = ";" + marker
    return name.strip(), marker.strip()


def parse_requirement_line(line: str) -> tuple[str, str | None, str] | None:
    line = line.split(" #", 1)[0].strip()
    if not line or line.startswith("#") or line.startswith("-"):
        return None
    line = line.rstrip("\\").strip()
    if not line:
        return None
    inline_comment = re.sub(r"\s+#.*$", "", line)
    match = re.match(r"^([A-Za-z0-9_.\-\[\]]+)\s*(.*)$", inline_comment)
    if not match:
        return None
    raw_name = match.group(1)
    extras = ""
    if "[" in raw_name:
        raw_name, extras = raw_name.split("[", 1)
        extras = "[" + extras
    spec = match.group(2).split(";", 1)[0].strip()
    name = normalize_pypi(raw_name)
    if not name:
        return None
    version = exact_python_version(spec)
    requirement = (spec or "*") + extras
    return name, version, requirement


def _nm_version(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip()
    if re.match(r"^\d+\.\d+\.\d+([-+][\w.-]+)?$", raw):
        return raw
    if raw.startswith("=") and re.match(r"^=\d+\.\d+\.\d+", raw):
        return raw[1:].strip()
    return None


def _numeric_release(raw: str) -> tuple[int, ...] | None:
    if not re.fullmatch(r"v?\d+(?:\.\d+)*", raw.strip(), flags=re.IGNORECASE):
        return None
    parts = [int(value) for value in raw.strip().lstrip("vV").split(".")]
    return tuple(parts)


def _compare_releases(left: tuple[int, ...], right: tuple[int, ...]) -> int:
    width = max(len(left), len(right))
    padded_left = (*left, *(0 for _ in range(width - len(left))))
    padded_right = (*right, *(0 for _ in range(width - len(right))))
    return (padded_left > padded_right) - (padded_left < padded_right)


def _poetry_clause_matches(version: str, clause: str) -> bool | None:
    candidate = _numeric_release(version)
    raw = clause.strip()
    if not raw or raw == "*":
        return True
    if raw.startswith("^") or (raw.startswith("~") and not raw.startswith("~=")):
        lower = _numeric_release(raw[1:].strip())
        if lower is None or candidate is None:
            return None
        if raw.startswith("^"):
            upper_parts = list(lower)
            bump = next(
                (idx for idx, part in enumerate(upper_parts) if part != 0),
                len(upper_parts) - 1,
            )
        else:
            upper_parts = list(lower)
            bump = 1 if len(upper_parts) > 1 else 0
        upper_parts[bump] += 1
        for idx in range(bump + 1, len(upper_parts)):
            upper_parts[idx] = 0
        return _compare_releases(candidate, lower) >= 0 and _compare_releases(
            candidate, tuple(upper_parts)
        ) < 0
    wildcard = re.fullmatch(r"v?(\d+(?:\.\d+)*)\.\*", raw, flags=re.IGNORECASE)
    if wildcard:
        prefix = tuple(int(value) for value in wildcard.group(1).split("."))
        return candidate is not None and candidate[: len(prefix)] == prefix
    match = re.fullmatch(r"(===|==|!=|>=|<=|>|<|~=)?\s*v?(\d+(?:\.\d+)*)", raw)
    if not match:
        return None
    expected = tuple(int(value) for value in match.group(2).split("."))
    if candidate is None:
        return None
    comparison = _compare_releases(candidate, expected)
    operator = match.group(1) or "=="
    return {
        "===": comparison == 0,
        "==": comparison == 0,
        "!=": comparison != 0,
        ">=": comparison >= 0,
        "<=": comparison <= 0,
        ">": comparison > 0,
        "<": comparison < 0,
        "~=": len(expected) > 1
        and comparison >= 0
        and candidate[: len(expected) - 1] == expected[: len(expected) - 1],
    }[operator]


def _poetry_constraint_matches(version: str, constraint: str | None) -> bool | None:
    if not constraint or constraint.strip() in {"", "*"}:
        return True
    for alternative in constraint.split("||"):
        clauses = [part.strip() for part in alternative.split(",") if part.strip()]
        results = [_poetry_clause_matches(version, clause) for clause in clauses]
        if all(result is True for result in results):
            return True
    if any(_poetry_clause_matches(version, clause) is None for clause in constraint.split(",")):
        return None
    return False


def _select_poetry_package(
    candidates: list[dict[str, Any]], constraint: str | None
) -> dict[str, Any] | None:
    if len(candidates) == 1:
        if _poetry_constraint_matches(str(candidates[0]["version"]), constraint) is False:
            return None
        return candidates[0]
    matches = [
        package
        for package in candidates
        if _poetry_constraint_matches(str(package["version"]), constraint) is True
    ]
    return matches[0] if len(matches) == 1 else None


class ManifestParser:
    def __init__(self, files: dict[str, str]) -> None:
        self.files = files
        self.result = ParseResult()
        self._by_name: dict[str, str] = {}
        self._parsed_poetry_lock_dirs: set[str] = set()

    def parse(self) -> ParseResult:
        kinds: dict[str, list[str]] = {}
        for path, text in sorted(self.files.items()):
            kind = detect_manifest_kind(path)
            if kind:
                kinds.setdefault(kind, []).append(path)
                self._by_name[path] = text
        self.result.manifests = sorted(
            path for path in self.files if detect_manifest_kind(path)
        )
        if "npm_lock" in kinds:
            for path in kinds["npm_lock"]:
                self._parse_package_lock(path, self.files[path])
        yarn_lock_paths = sorted(
            path for path in self.files if PurePosixPath(path).name == "yarn.lock"
        )
        pnpm_lock_paths = sorted(
            path for path in self.files if PurePosixPath(path).name == "pnpm-lock.yaml"
        )
        for path in yarn_lock_paths:
            self._parse_yarn_lock(path, self.files[path])
        for path in pnpm_lock_paths:
            self._parse_pnpm_lock(path, self.files[path])
        if "npm_manifest" in kinds:
            lock_dirs = {
                str(PurePosixPath(p).parent)
                for p in [
                    *kinds.get("npm_lock", []),
                    *yarn_lock_paths,
                    *pnpm_lock_paths,
                ]
            }
            for path in kinds["npm_manifest"]:
                parent = str(PurePosixPath(path).parent)
                if parent in lock_dirs:
                    continue
                self._parse_package_json(path, self.files[path])
        for kind, parser in (
            ("pip_requirements", self._parse_requirements),
            ("poetry_lock", self._parse_poetry_lock),
            ("pyproject", self._parse_pyproject),
            ("pipfile", self._parse_pipfile),
            ("pipfile_lock", self._parse_pipfile_lock),
            ("setup_cfg", self._parse_setup_cfg),
            ("maven", self._parse_pom),
            ("gradle", self._parse_gradle),
            ("go_mod", self._parse_go_mod),
            ("cargo", self._parse_cargo),
        ):
            for path in kinds.get(kind, []):
                try:
                    parser(path, self.files[path])
                except Exception as exc:
                    self.result.warnings.append(f"Could not parse {path}: {exc}")
        self.result.dedupe()
        return self.result

    def _add(
        self,
        ecosystem: str,
        name: str,
        version: str | None,
        requirement: str | None,
        direct: bool,
        scope: str,
        manifest_path: str,
        depth: int = 0,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if not name:
            return
        self.result.dependencies.append(
            ParsedDependency(
                ecosystem=ecosystem,
                name=name,
                version=version,
                requirement=requirement,
                direct=direct,
                scope=scope,
                manifest_path=manifest_path,
                depth=depth,
                metadata=metadata or {},
            )
        )

    # -- npm ---------------------------------------------------------------

    def _parse_package_lock(self, path: str, text: str) -> None:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            self.result.warnings.append(f"Invalid package-lock JSON at {path}: {exc}")
            return
        packages = data.get("packages")
        if isinstance(packages, dict):
            self._parse_package_lock_v2(path, packages)
            return
        dependencies = data.get("dependencies")
        if isinstance(dependencies, dict):
            self._parse_package_lock_v1(path, dependencies, depth=0, chain=[])

    def _parse_package_lock_v2(self, path: str, packages: dict[str, Any]) -> None:
        root = packages.get("", {})
        root_names: set[str] = set()
        for section in (
            "dependencies",
            "devDependencies",
            "optionalDependencies",
            "peerDependencies",
        ):
            section_value = root.get(section)
            if isinstance(section_value, dict):
                root_names.update(section_value.keys())
        keys = [key for key, pkg in packages.items() if key and isinstance(pkg, dict)]

        def resolve(from_key: str, name: str) -> str | None:
            candidate = f"{from_key}/node_modules/{name}".lstrip("/")
            if candidate in packages:
                return candidate
            current = from_key
            while current:
                if "/node_modules/" in current:
                    current = current.rsplit("/node_modules/", 1)[0]
                else:
                    current = ""
                candidate = f"{current}/node_modules/{name}".lstrip("/")
                if candidate in packages:
                    return candidate
            candidate = f"node_modules/{name}"
            return candidate if candidate in packages else None

        adjacency: dict[str, list[str]] = {}
        root_children: list[str] = []
        for dep_name in sorted(root_names)[:500]:
            resolved = resolve("", dep_name)
            if resolved and resolved not in root_children:
                root_children.append(resolved)
        adjacency[""] = root_children
        for key in keys:
            pkg = packages[key]
            deps = pkg.get("dependencies") if isinstance(pkg.get("dependencies"), dict) else {}
            children: list[str] = []
            for dep_name in list(deps)[:500]:
                resolved = resolve(key, dep_name)
                if resolved and resolved not in children:
                    children.append(resolved)
            adjacency[key] = children

        chains: dict[str, list[str]] = {}
        queue = [""]
        visited = {""}
        while queue and len(chains) < 20_000:
            current = queue.pop(0)
            for child in adjacency.get(current, []):
                if child in visited:
                    continue
                visited.add(child)
                parent_chain = chains.get(current, [])
                chains[child] = [*parent_chain, child]
                queue.append(child)

        for key in keys:
            pkg = packages[key]
            if pkg.get("link"):
                continue
            name = pkg.get("name") or key.rsplit("node_modules/", 1)[-1]
            version = pkg.get("version")
            if not name or not version:
                continue
            depth = key.count("node_modules/")
            direct = depth == 1 and name in root_names
            scope = (
                "dev"
                if pkg.get("dev")
                else "optional"
                if pkg.get("optional")
                else "peer"
                if pkg.get("peer")
                else "runtime"
            )
            chain_keys = chains.get(key, [])
            chain: list[str] = []
            for chain_key in chain_keys:
                chain_pkg = packages.get(chain_key, {})
                chain_name = chain_pkg.get("name") or chain_key.rsplit("node_modules/", 1)[-1]
                chain_version = chain_pkg.get("version", "")
                chain.append(f"{chain_name}@{chain_version}".rstrip("@"))
            if not chain:
                chain = [f"{name}@{version}"]
            self._add(
                "npm",
                name,
                version,
                None,
                direct,
                scope,
                path,
                depth=depth,
                metadata={
                    "chain": chain,
                    "resolved": True,
                    **(
                        {"license": pkg["license"]}
                        if isinstance(pkg.get("license"), (str, dict, list))
                        else {}
                    ),
                },
            )

    def _parse_package_lock_v1(
        self, path: str, dependencies: dict[str, Any], depth: int, chain: list[str]
    ) -> None:
        for name, info in list(dependencies.items())[:5000]:
            if not isinstance(info, dict):
                continue
            version = info.get("version")
            if version:
                current_chain = [*chain, f"{name}@{version}"]
                self._add(
                    "npm",
                    name,
                    version,
                    None,
                    depth == 0,
                    "dev" if info.get("dev") else "runtime",
                    path,
                    depth=depth,
                    metadata={
                        "chain": current_chain,
                        "resolved": True,
                        **(
                            {"license": info["license"]}
                            if isinstance(info.get("license"), (str, dict, list))
                            else {}
                        ),
                    },
                )
                nested = info.get("dependencies")
                if isinstance(nested, dict) and depth < 15:
                    self._parse_package_lock_v1(path, nested, depth + 1, current_chain)

    def _parse_package_json(self, path: str, text: str) -> None:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            self.result.warnings.append(f"Invalid package.json at {path}: {exc}")
            return
        for section, scope in (
            ("dependencies", "runtime"),
            ("devDependencies", "dev"),
            ("optionalDependencies", "optional"),
            ("peerDependencies", "peer"),
        ):
            values = data.get(section)
            if not isinstance(values, dict):
                continue
            for name, requirement in list(values.items())[:2000]:
                if not isinstance(name, str) or not isinstance(requirement, str):
                    continue
                self._add(
                    "npm",
                    name,
                    _nm_version(requirement),
                    requirement,
                    True,
                    scope,
                    path,
                    metadata={"chain": [f"{name}@{_nm_version(requirement) or requirement}"]},
                )

    def _emit_lock_graph(
        self,
        path: str,
        packages: dict[str, dict[str, Any]],
        adjacency: dict[str, list[str]],
        roots: list[tuple[str, str, str | None]],
        ecosystem: str = "npm",
    ) -> None:
        chains: dict[str, list[str]] = {}
        scopes: dict[str, set[str]] = {}
        direct_requirements: dict[str, str | None] = {}
        direct_scopes: dict[str, set[str]] = {}
        queue: list[tuple[str, list[str], str]] = []
        for key, scope, requirement in roots:
            direct_scopes.setdefault(key, set()).add(scope)
            direct_requirements.setdefault(key, requirement)
            scopes.setdefault(key, set()).add(scope)
            chains.setdefault(key, [key])
            queue.append((key, [key], scope))

        visited: set[tuple[str, str]] = set()
        cursor = 0
        while cursor < len(queue):
            current, chain, root_scope = queue[cursor]
            cursor += 1
            state = (current, root_scope)
            if state in visited:
                continue
            visited.add(state)
            for child in adjacency.get(current, []):
                scopes.setdefault(child, set()).add(root_scope)
                next_chain = [*chain, child]
                if child not in chains or len(next_chain) < len(chains[child]):
                    chains[child] = next_chain
                queue.append((child, next_chain, root_scope))

        for key, package in sorted(packages.items()):
            name, version = package.get("name"), package.get("version")
            if not isinstance(name, str) or not isinstance(version, str) or not name:
                continue
            chain_keys = chains.get(key, [key])
            chain = [
                f"{packages[item]['name']}@{packages[item]['version']}"
                for item in chain_keys
                if item in packages
            ]
            reached_scopes = scopes.get(key, set())
            package_scopes = direct_scopes.get(key, reached_scopes)
            scope = next(
                (
                    candidate
                    for candidate in ("runtime", "dev", "optional", "peer")
                    if candidate in package_scopes
                ),
                str(package.get("scope") or "runtime"),
            )
            self._add(
                ecosystem,
                name,
                version,
                direct_requirements.get(key),
                key in direct_scopes,
                scope,
                path,
                depth=max(0, len(chain_keys) - 1),
                metadata={
                    "chain": chain or [f"{name}@{version}"],
                    "resolved": True,
                    "dependency_path_complete": key in chains,
                },
            )

    @staticmethod
    def _lock_scalar(value: str) -> str:
        value = value.strip()
        if value.startswith('"') and value.endswith('"'):
            try:
                decoded = json.loads(value)
                return decoded if isinstance(decoded, str) else value
            except json.JSONDecodeError:
                return value[1:-1]
        if value.startswith("'") and value.endswith("'"):
            return value[1:-1].replace("''", "'")
        return value

    @staticmethod
    def _split_yarn_selectors(value: str) -> list[str]:
        selectors: list[str] = []
        current: list[str] = []
        quote: str | None = None
        escaped = False
        for char in value:
            if escaped:
                current.append(char)
                escaped = False
                continue
            if char == "\\" and quote == '"':
                current.append(char)
                escaped = True
                continue
            if quote:
                if char == quote:
                    quote = None
                current.append(char)
            elif char in {"'", '"'}:
                quote = char
                current.append(char)
            elif char == ",":
                selector = ManifestParser._lock_scalar("".join(current))
                if selector:
                    selectors.append(selector)
                current = []
            else:
                current.append(char)
        selector = ManifestParser._lock_scalar("".join(current))
        if selector:
            selectors.append(selector)
        return selectors

    @staticmethod
    def _yarn_descriptor(selector: str) -> tuple[str, str] | None:
        name_end = selector.find("/", 1) if selector.startswith("@") else -1
        separator = selector.find("@", name_end + 1) if name_end >= 0 else selector.find("@")
        if separator <= 0:
            return None
        name, requirement = selector[:separator], selector[separator + 1 :]
        if requirement.startswith("npm:") and "@" not in requirement[4:]:
            requirement = requirement[4:]
        return (name, requirement) if name and requirement else None

    def _parse_yarn_lock(self, path: str, text: str) -> None:
        entries: list[dict[str, Any]] = []
        package_path = str(PurePosixPath(path).parent / "package.json")
        try:
            if re.search(r"(?m)^__metadata\s*:", text):
                data = _safe_yaml_load(text)
                if not isinstance(data, dict):
                    raise ValueError("lockfile root must be a mapping")
                for selector_text, info in data.items():
                    if selector_text == "__metadata" or not isinstance(info, dict):
                        continue
                    dependencies: dict[str, str] = {}
                    for section in ("dependencies", "optionalDependencies"):
                        values = info.get(section)
                        if isinstance(values, dict):
                            dependencies.update(
                                (str(name), str(requirement))
                                for name, requirement in values.items()
                                if isinstance(requirement, (str, int, float))
                            )
                    entries.append(
                        {
                            "selectors": self._split_yarn_selectors(str(selector_text)),
                            "version": str(info.get("version") or ""),
                            "dependencies": dependencies,
                        }
                    )
            else:
                entries = self._parse_yarn_classic_entries(text)
        except (yaml.YAMLError, ValueError, TypeError) as exc:
            self.result.warnings.append(f"Invalid yarn.lock at {path}: {exc}")
            self._parse_lock_manifest_fallback(package_path)
            return

        packages: dict[str, dict[str, Any]] = {}
        selector_index: dict[tuple[str, str], list[str]] = {}
        malformed = 0
        for index, entry in enumerate(entries):
            version = entry["version"]
            descriptors = [
                descriptor
                for descriptor in (
                    self._yarn_descriptor(selector) for selector in entry["selectors"]
                )
                if descriptor is not None
            ]
            names = {name for name, _ in descriptors}
            if not version or len(names) != 1:
                malformed += 1
                continue
            key = f"entry:{index}"
            packages[key] = {
                "name": next(iter(names)),
                "version": version,
            }
            for descriptor in descriptors:
                selector_index.setdefault(descriptor, []).append(key)
        if not packages:
            self.result.warnings.append(f"No valid package entries found in yarn.lock {path}")
            self._parse_lock_manifest_fallback(package_path)
            return
        if malformed:
            self.result.warnings.append(
                f"{malformed} malformed package entries in yarn.lock {path} were ignored"
            )

        def resolve(name: str, requirement: str) -> str | None:
            matches = selector_index.get((name, requirement), [])
            unique = list(dict.fromkeys(matches))
            return unique[0] if len(unique) == 1 else None

        adjacency: dict[str, list[str]] = {key: [] for key in packages}
        ambiguous_edges = 0
        for index, entry in enumerate(entries):
            parent_key = f"entry:{index}"
            if parent_key not in packages:
                continue
            for name, requirement in entry["dependencies"].items():
                edge_descriptor = self._yarn_descriptor(f"{name}@{requirement}")
                child = resolve(*edge_descriptor) if edge_descriptor else None
                if child and child not in adjacency[parent_key]:
                    adjacency[parent_key].append(child)
                elif edge_descriptor and selector_index.get(edge_descriptor):
                    ambiguous_edges += 1

        roots: list[tuple[str, str, str | None]] = []
        ambiguous_roots = 0
        package_text = self.files.get(package_path)
        if package_text is None:
            self.result.warnings.append(
                f"yarn.lock at {path} has no sibling package.json; directness is unavailable"
            )
        else:
            try:
                manifest = json.loads(package_text)
            except json.JSONDecodeError as exc:
                self.result.warnings.append(f"Invalid package.json at {package_path}: {exc}")
            else:
                if isinstance(manifest, dict):
                    for section, scope in (
                        ("dependencies", "runtime"),
                        ("devDependencies", "dev"),
                        ("optionalDependencies", "optional"),
                        ("peerDependencies", "peer"),
                    ):
                        values = manifest.get(section)
                        if not isinstance(values, dict):
                            continue
                        for name, requirement in values.items():
                            if not isinstance(name, str) or not isinstance(requirement, str):
                                continue
                            root_descriptor = self._yarn_descriptor(f"{name}@{requirement}")
                            root_key = resolve(*root_descriptor) if root_descriptor else None
                            if root_key:
                                roots.append((root_key, scope, requirement))
                            elif root_descriptor and len(
                                dict.fromkeys(selector_index.get(root_descriptor, []))
                            ) > 1:
                                ambiguous_roots += 1
        if ambiguous_edges or ambiguous_roots:
            self.result.warnings.append(
                f"{ambiguous_edges + ambiguous_roots} yarn.lock dependencies in {path} "
                "had ambiguous locked entries"
            )
        self._emit_lock_graph(path, packages, adjacency, roots)

    def _parse_yarn_classic_entries(self, text: str) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        section = ""
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if not line[0].isspace():
                match = re.fullmatch(r"(.+):\s*", line)
                if not match:
                    current = None
                    continue
                current = {
                    "selectors": self._split_yarn_selectors(match.group(1)),
                    "version": "",
                    "dependencies": {},
                }
                entries.append(current)
                section = ""
                continue
            if current is None:
                continue
            version_match = re.match(r"^  version\s+(.+?)\s*$", line)
            if version_match:
                current["version"] = self._lock_scalar(version_match.group(1))
                section = ""
                continue
            section_match = re.match(
                r"^  (dependencies|optionalDependencies):\s*$", line
            )
            if section_match:
                section = section_match.group(1)
                continue
            if section and line.startswith("    "):
                dependency = re.match(r"^    (.+?)\s+(.+?)\s*$", line)
                if dependency:
                    name, requirement = dependency.groups()
                    current["dependencies"][self._lock_scalar(name)] = self._lock_scalar(
                        requirement
                    )
        return entries

    @staticmethod
    def _pnpm_key_details(key: str) -> tuple[str, str] | None:
        value = re.split(r"[( _]", key.lstrip("/"), maxsplit=1)[0]
        if value.startswith("@") and value.count("/") >= 2:
            scope, package, version = value.split("/", 2)
            name = f"{scope}/{package}"
            if "@" in version:
                version = version.rsplit("@", 1)[-1]
        elif "@" in value:
            separator = value.rfind("@")
            name, version = value[:separator], value[separator + 1 :]
        elif "/" in value:
            name, version = value.rsplit("/", 1)
        else:
            return None
        if not name or not version:
            return None
        return name, version

    @staticmethod
    def _pnpm_is_local_reference(reference: str) -> bool:
        return reference.startswith(
            ("link:", "workspace:", "file:", "git+", "http:", "https:", "patch:")
        )

    def _parse_lock_manifest_fallback(self, package_path: str) -> None:
        package_text = self.files.get(package_path)
        if package_text is not None:
            self._parse_package_json(package_path, package_text)

    def _parse_pnpm_lock(self, path: str, text: str) -> None:
        try:
            data = _safe_yaml_load(text)
        except (yaml.YAMLError, ValueError, TypeError) as exc:
            self.result.warnings.append(f"Invalid pnpm-lock.yaml at {path}: {exc}")
            self._parse_lock_manifest_fallback(
                str(PurePosixPath(path).parent / "package.json")
            )
            return
        if not isinstance(data, dict):
            self.result.warnings.append(
                f"Invalid pnpm-lock.yaml at {path}: lockfile root must be a mapping"
            )
            self._parse_lock_manifest_fallback(
                str(PurePosixPath(path).parent / "package.json")
            )
            return

        raw_packages = data.get("packages")
        raw_snapshots = data.get("snapshots")
        if not isinstance(raw_packages, dict):
            raw_packages = {}
        if not isinstance(raw_snapshots, dict):
            raw_snapshots = {}
        source = raw_snapshots if raw_snapshots else raw_packages
        if not source:
            self.result.warnings.append(f"No package entries found in pnpm-lock.yaml {path}")
            self._parse_lock_manifest_fallback(
                str(PurePosixPath(path).parent / "package.json")
            )
            return

        package_catalog = {str(key).lstrip("/"): value for key, value in raw_packages.items()}
        packages: dict[str, dict[str, Any]] = {}
        for raw_key, raw_info in source.items():
            key = str(raw_key)
            if not isinstance(raw_info, dict) or raw_info.get("link"):
                continue
            catalog_info = package_catalog.get(key.lstrip("/"), {})
            if not isinstance(catalog_info, dict):
                catalog_info = {}
            details = self._pnpm_key_details(key)
            name = catalog_info.get("name") or raw_info.get("name")
            version = catalog_info.get("version") or raw_info.get("version")
            if details:
                name = name or details[0]
                version = version or details[1]
            if not isinstance(name, str) or not isinstance(version, str):
                continue
            resolution = raw_info.get("resolution")
            if isinstance(resolution, dict) and resolution.get("type") == "directory":
                continue
            packages[key] = {
                "name": name,
                "version": version,
                "source": raw_info,
            }
        if not packages:
            self.result.warnings.append(
                f"No valid package entries found in pnpm-lock.yaml {path}"
            )
            self._parse_lock_manifest_fallback(
                str(PurePosixPath(path).parent / "package.json")
            )
            return

        def resolve(name: str, reference: str) -> str | None:
            if self._pnpm_is_local_reference(reference):
                return None
            normalized = reference.lstrip("/")
            exact = [
                key
                for key, package in packages.items()
                if key.lstrip("/") == normalized and package["name"] == name
            ]
            if len(exact) == 1:
                return exact[0]
            candidates = [
                key
                for key, package in packages.items()
                if package["name"] == name
                and (
                    reference == package["version"]
                    or reference.startswith(package["version"] + "(")
                    or reference.startswith(package["version"] + "_")
                )
            ]
            if candidates and reference != str(packages[candidates[0]]["version"]):
                requested_suffix = reference[len(str(packages[candidates[0]]["version"])) :]
                exact_suffix = [
                    key
                    for key in candidates
                    if requested_suffix and requested_suffix in key
                ]
                if len(exact_suffix) == 1:
                    return exact_suffix[0]
            return candidates[0] if len(candidates) == 1 else None

        roots: list[tuple[str, str, str | None]] = []
        importers = data.get("importers")
        if isinstance(importers, dict):
            for importer in importers.values():
                if not isinstance(importer, dict):
                    continue
                for section, scope in (
                    ("dependencies", "runtime"),
                    ("devDependencies", "dev"),
                    ("optionalDependencies", "optional"),
                ):
                    values = importer.get(section)
                    if not isinstance(values, dict):
                        continue
                    for name, value in values.items():
                        if isinstance(value, dict):
                            reference = value.get("version")
                            requirement = value.get("specifier")
                        else:
                            reference = value
                            requirement = None
                        if not isinstance(name, str) or not isinstance(reference, str):
                            continue
                        importer_key = resolve(name, reference)
                        if importer_key:
                            roots.append((importer_key, scope, requirement))
        else:
            for section, scope in (
                ("dependencies", "runtime"),
                ("devDependencies", "dev"),
                ("optionalDependencies", "optional"),
            ):
                values = data.get(section)
                if not isinstance(values, dict):
                    continue
                for name, value in values.items():
                    if isinstance(value, dict):
                        reference = value.get("version")
                        requirement = value.get("specifier")
                    else:
                        reference, requirement = value, None
                    if isinstance(name, str) and isinstance(reference, str):
                        root_dep_key = resolve(name, reference)
                        if root_dep_key:
                            roots.append((root_dep_key, scope, requirement))

        adjacency: dict[str, list[str]] = {key: [] for key in packages}
        ambiguous_edges = 0
        for key, package in packages.items():
            sources = [package["source"]]
            catalog = package_catalog.get(key.lstrip("/"))
            if isinstance(catalog, dict) and catalog is not package["source"]:
                sources.append(catalog)
            for source_info in sources:
                if not isinstance(source_info, dict):
                    continue
                for section in ("dependencies", "optionalDependencies"):
                    values = source_info.get(section)
                    if not isinstance(values, dict):
                        continue
                    for name, reference in values.items():
                        if not isinstance(name, str) or not isinstance(reference, str):
                            continue
                        child = resolve(name, reference)
                        if child and child not in adjacency[key]:
                            adjacency[key].append(child)
                        elif not child and any(
                            package_data["name"] == name
                            and reference.startswith(package_data["version"])
                            for package_data in packages.values()
                        ):
                            ambiguous_edges += 1
        if ambiguous_edges:
            self.result.warnings.append(
                f"{ambiguous_edges} pnpm dependency edges in {path} had ambiguous locked versions"
            )
        self._emit_lock_graph(path, packages, adjacency, roots, ecosystem="npm")

    # -- Python ------------------------------------------------------------

    def _parse_requirements(self, path: str, text: str, depth: int = 0) -> None:
        if depth > 5:
            return
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if line.startswith(("-r ", "--requirement ")):
                included = line.split(maxsplit=1)[1].strip()
                included_path = str(PurePosixPath(path).parent / included)
                included_path = re.sub(r"^\./", "", included_path)
                if included_path in self.files:
                    self._parse_requirements(included_path, self.files[included_path], depth + 1)
                else:
                    self.result.warnings.append(f"Included requirements file not found: {included}")
                continue
            parsed = parse_requirement_line(line)
            if not parsed:
                continue
            name, version, requirement = parsed
            self._add("PyPI", name, version, requirement, True, "runtime", path)

    def _parse_pyproject(self, path: str, text: str) -> None:
        if str(PurePosixPath(path).parent) in self._parsed_poetry_lock_dirs:
            return
        data = tomllib.loads(text)
        project = data.get("project", {})
        if isinstance(project, dict):
            for requirement in project.get("dependencies", []) or []:
                if isinstance(requirement, str):
                    parsed = parse_requirement_line(requirement)
                    if parsed:
                        name, version, req = parsed
                        self._add("PyPI", name, version, req, True, "runtime", path)
            optional = project.get("optional-dependencies", {})
            if isinstance(optional, dict):
                for group, requirements in optional.items():
                    for requirement in requirements or []:
                        if isinstance(requirement, str):
                            parsed = parse_requirement_line(requirement)
                            if parsed:
                                name, version, req = parsed
                                self._add(
                                    "PyPI",
                                    name,
                                    version,
                                    req,
                                    True,
                                    f"optional:{group}",
                                    path,
                                )
        tool = data.get("tool", {})
        poetry = tool.get("poetry", {}) if isinstance(tool, dict) else {}
        if isinstance(poetry, dict):
            dependencies = poetry.get("dependencies", {})
            if isinstance(dependencies, dict):
                for name, spec in dependencies.items():
                    if name.lower() == "python":
                        continue
                    dep_version: str | None = None
                    requirement = str(spec)
                    if isinstance(spec, str):
                        dep_version = exact_python_version(spec)
                    elif isinstance(spec, dict):
                        raw_version = spec.get("version")
                        if isinstance(raw_version, str):
                            dep_version = exact_python_version(raw_version)
                            requirement = raw_version
                    self._add(
                        "PyPI",
                        normalize_pypi(name),
                        dep_version,
                        requirement,
                        True,
                        "runtime",
                        path,
                    )
            groups = poetry.get("group", {})
            if isinstance(groups, dict):
                for group_name, group_data in groups.items():
                    if not isinstance(group_data, dict):
                        continue
                    deps = group_data.get("dependencies", {})
                    if isinstance(deps, dict):
                        for name, spec in deps.items():
                            requirement = str(spec)
                            version = (
                                exact_python_version(spec) if isinstance(spec, str) else None
                            )
                            self._add(
                                "PyPI",
                                normalize_pypi(name),
                                version,
                                requirement,
                                True,
                                f"dev:{group_name}",
                                path,
                            )

    def _parse_poetry_lock(self, path: str, text: str) -> None:
        lock_data = tomllib.loads(text)
        raw_packages = lock_data.get("package")
        if not isinstance(raw_packages, list):
            self.result.warnings.append(f"No package entries found in Poetry lockfile {path}")
            return
        if not raw_packages:
            self.result.warnings.append(f"Poetry lockfile {path} contains no package entries")
            return
        if len(raw_packages) > 20_000:
            self.result.warnings.append(
                f"Poetry lockfile {path} exceeds the 20000-package analysis limit"
            )
            raw_packages = raw_packages[:20_000]

        pyproject_path = str(PurePosixPath(path).parent / "pyproject.toml")
        root_specs: dict[str, list[dict[str, str]]] = {}
        if pyproject_path in self.files:
            project_data = tomllib.loads(self.files[pyproject_path])

            def add_root(raw: str, scope: str, marker_override: str = "") -> None:
                parsed = parse_requirement_line(raw)
                if not parsed:
                    return
                name, _version, requirement = parsed
                constraint = re.sub(r"\[[^\]]*\]", "", requirement).strip() or "*"
                marker = marker_override or (
                    raw.split(";", 1)[1].strip() if ";" in raw else ""
                )
                root_specs.setdefault(name, []).append(
                    {
                        "scope": scope,
                        "requirement": requirement,
                        "constraint": constraint,
                        "marker": marker,
                    }
                )

            def add_poetry_root(name: str, spec: Any, scope: str) -> None:
                marker = ""
                if isinstance(spec, dict):
                    version = str(spec.get("version") or "*")
                    marker = str(spec.get("python") or spec.get("markers") or "")
                else:
                    version = str(spec)
                add_root(f"{name}{version}", scope, marker)

            project = project_data.get("project", {})
            if isinstance(project, dict):
                for raw in project.get("dependencies", []) or []:
                    if isinstance(raw, str):
                        add_root(raw, "runtime")
                optional = project.get("optional-dependencies", {})
                if isinstance(optional, dict):
                    for group, requirements in optional.items():
                        for raw in requirements or []:
                            if isinstance(raw, str):
                                add_root(raw, f"optional:{group}")

            tool = project_data.get("tool", {})
            poetry = tool.get("poetry", {}) if isinstance(tool, dict) else {}
            if isinstance(poetry, dict):
                for section, scope in (("dependencies", "runtime"), ("dev-dependencies", "dev")):
                    dependencies = poetry.get(section, {})
                    if isinstance(dependencies, dict):
                        for name, spec in dependencies.items():
                            if name.lower() != "python":
                                add_poetry_root(name, spec, scope)
                groups = poetry.get("group", {})
                if isinstance(groups, dict):
                    for group_name, group_data in groups.items():
                        dependencies = (
                            group_data.get("dependencies", {})
                            if isinstance(group_data, dict)
                            else {}
                        )
                        if isinstance(dependencies, dict):
                            for name, spec in dependencies.items():
                                if name.lower() != "python":
                                    add_poetry_root(name, spec, f"dev:{group_name}")
        else:
            self.result.warnings.append(
                f"Poetry lockfile {path} has no sibling pyproject.toml; directness is unavailable"
            )

        packages: dict[tuple[str, str], dict[str, Any]] = {}
        packages_by_name: dict[str, list[dict[str, Any]]] = {}
        for raw in raw_packages:
            if not isinstance(raw, dict):
                continue
            raw_name, raw_version = raw.get("name"), raw.get("version")
            if not isinstance(raw_name, str) or not isinstance(raw_version, str):
                continue
            name = normalize_pypi(raw_name)
            key = (name, raw_version)
            package = packages.get(key)
            if package is None:
                package = {
                    "key": key,
                    "name": name,
                    "version": raw_version,
                    "dependencies": {},
                    "groups": set(),
                    "optional": bool(raw.get("optional", False)),
                    "python_versions": str(raw.get("python-versions") or ""),
                }
                packages[key] = package
                packages_by_name.setdefault(name, []).append(package)
            dependencies = raw.get("dependencies")
            if isinstance(dependencies, dict):
                package["dependencies"].update(dependencies)
            groups = raw.get("groups")
            if isinstance(groups, list):
                package["groups"].update(str(group) for group in groups)
            elif raw.get("category"):
                package["groups"].add(str(raw["category"]))

        if not packages:
            self.result.warnings.append(f"No valid package entries found in Poetry lockfile {path}")
            return
        self._parsed_poetry_lock_dirs.add(str(PurePosixPath(path).parent))

        def resolve(name: str, constraint: str | None) -> dict[str, Any] | None:
            candidates = packages_by_name.get(normalize_pypi(name), [])
            return _select_poetry_package(candidates, constraint)

        direct_scopes: dict[tuple[str, str], str] = {}
        direct_requirements: dict[tuple[str, str], str] = {}
        direct_markers: dict[tuple[str, str], str] = {}
        root_keys: list[tuple[str, str]] = []
        unresolved_roots = 0
        for name, specs in root_specs.items():
            for spec in specs:
                selected = resolve(name, spec["constraint"])
                if selected is None:
                    unresolved_roots += 1
                    continue
                selected_key: tuple[str, str] = selected["key"]
                direct_scopes[selected_key] = spec["scope"]
                direct_requirements[selected_key] = spec["requirement"]
                if spec["marker"]:
                    direct_markers[selected_key] = spec["marker"]
                if selected_key not in root_keys:
                    root_keys.append(selected_key)
        if unresolved_roots:
            self.result.warnings.append(
                f"{unresolved_roots} direct Poetry dependencies in {pyproject_path} "
                "could not be matched unambiguously to the lockfile"
            )

        adjacency: dict[tuple[str, str], list[tuple[str, str]]] = {}
        ambiguous_edges = 0
        for key, package in packages.items():
            raw_dependencies = package["dependencies"]
            children: list[tuple[str, str]] = []
            if isinstance(raw_dependencies, dict):
                for dep_name, raw_constraint in list(raw_dependencies.items())[:500]:
                    constraint = (
                        raw_constraint.get("version")
                        if isinstance(raw_constraint, dict)
                        else raw_constraint
                    )
                    constraint = str(constraint) if constraint is not None else None
                    resolved_child = resolve(str(dep_name), constraint)
                    if resolved_child is not None and resolved_child["key"] not in children:
                        children.append(resolved_child["key"])
                    elif packages_by_name.get(normalize_pypi(str(dep_name))):
                        ambiguous_edges += 1
            adjacency[key] = children

        chains: dict[tuple[str, str], list[tuple[str, str]]] = {}
        queue: list[tuple[str, str]] = []
        for key in root_keys:
            if key not in chains:
                chains[key] = [key]
                queue.append(key)
        cursor = 0
        while cursor < len(queue):
            current = queue[cursor]
            cursor += 1
            for child_key in adjacency.get(current, []):
                if child_key in chains:
                    continue
                chains[child_key] = [*chains[current], child_key]
                queue.append(child_key)
        if ambiguous_edges:
            self.result.warnings.append(
                f"{ambiguous_edges} Poetry dependency edges in {path} had ambiguous locked versions"
            )

        for key, package in sorted(packages.items()):
            direct = key in direct_scopes
            path_complete = key in chains
            chain_keys = chains.get(key, [key])
            chain = [
                f"{packages[chain_key]['name']}@{packages[chain_key]['version']}"
                for chain_key in chain_keys
            ]
            groups = sorted(package["groups"])
            if direct:
                scope = direct_scopes[key]
            elif "main" in groups or not groups:
                scope = "runtime"
            elif "dev" in groups or any(group not in {"main", "dev"} for group in groups):
                scope = "dev"
            else:
                scope = "runtime"
            metadata: dict[str, Any] = {
                "chain": chain,
                "resolved": True,
                "dependency_path_complete": path_complete,
                "groups": groups,
                "optional": package["optional"],
                "python_versions": package["python_versions"],
            }
            if key in direct_markers:
                metadata["marker"] = direct_markers[key]
            self._add(
                "PyPI",
                package["name"],
                package["version"],
                direct_requirements.get(key),
                direct,
                scope,
                path,
                depth=max(0, len(chain) - 1),
                metadata=metadata,
            )
    def _parse_pipfile(self, path: str, text: str) -> None:
        data = tomllib.loads(text)
        for section, scope in (("packages", "runtime"), ("dev-packages", "dev")):
            values = data.get(section)
            if not isinstance(values, dict):
                continue
            for name, spec in values.items():
                requirement = str(spec)
                version = exact_python_version(spec) if isinstance(spec, str) else None
                if isinstance(spec, dict):
                    raw = spec.get("version")
                    requirement = str(raw or "*")
                    version = exact_python_version(raw) if isinstance(raw, str) else None
                self._add("PyPI", normalize_pypi(name), version, requirement, True, scope, path)

    def _parse_pipfile_lock(self, path: str, text: str) -> None:
        data = json.loads(text)
        for section, scope in (("default", "runtime"), ("develop", "dev")):
            values = data.get(section)
            if not isinstance(values, dict):
                continue
            for name, spec in values.items():
                version = None
                if isinstance(spec, dict):
                    raw = spec.get("version", "")
                    if isinstance(raw, str):
                        version = exact_python_version(raw)
                self._add("PyPI", normalize_pypi(name), version, None, False, scope, path)

    def _parse_setup_cfg(self, path: str, text: str) -> None:
        parser = configparser.ConfigParser(interpolation=None)
        parser.read_string(text)
        raw = parser.get("options", "install_requires", fallback="")
        for line in raw.splitlines():
            parsed = parse_requirement_line(line)
            if parsed:
                name, version, req = parsed
                self._add("PyPI", name, version, req, True, "runtime", path)

    # -- Java --------------------------------------------------------------

    def _parse_pom(self, path: str, text: str) -> None:
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            self.result.warnings.append(f"Invalid pom.xml at {path}: {exc}")
            return
        ns = ""
        if root.tag.startswith("{"):
            ns = root.tag.split("}")[0] + "}"
        properties: dict[str, str] = {}
        props_node = root.find(f"{ns}properties")
        if props_node is not None:
            for child in list(props_node):
                key = child.tag.replace(ns, "")
                properties[key] = (child.text or "").strip()

        def resolve(value: str | None) -> str | None:
            if not value:
                return value
            for _ in range(5):
                match = re.search(r"\$\{([^}]+)\}", value)
                if not match:
                    break
                replacement = properties.get(match.group(1))
                if replacement is None:
                    break
                value = value.replace(match.group(0), replacement)
            return value

        dependencies = root.find(f"{ns}dependencies")
        if dependencies is None:
            return
        for dep in list(dependencies)[:2000]:
            group = (dep.findtext(f"{ns}groupId") or "").strip()
            artifact = (dep.findtext(f"{ns}artifactId") or "").strip()
            version = resolve(dep.findtext(f"{ns}version"))
            scope = (dep.findtext(f"{ns}scope") or "compile").strip()
            if not group or not artifact:
                continue
            self._add(
                "Maven",
                f"{group}:{artifact}",
                version if version and not version.startswith("[") else None,
                version,
                True,
                "test" if scope == "test" else "runtime",
                path,
            )

    def _parse_gradle(self, path: str, text: str) -> None:
        pattern = re.compile(
            r"^\s*(\w+)\s*\(?\s*['\"]([\w.\-]+):([\w.\-]+):([^'\"]+)['\"]",
            re.MULTILINE,
        )
        scope_map = {"testImplementation": "test", "testRuntimeOnly": "test"}
        for match in pattern.finditer(text):
            configuration, group, artifact, version = match.groups()
            if configuration.startswith("classpath"):
                continue
            self._add(
                "Maven",
                f"{group}:{artifact}",
                version.strip() if version and "$" not in version else None,
                version,
                True,
                scope_map.get(configuration, "runtime"),
                path,
            )

    # -- Go / Rust ---------------------------------------------------------

    def _parse_go_mod(self, path: str, text: str) -> None:
        in_require = False
        for line in text.splitlines():
            stripped = line.split("//", 1)[0].strip()
            if stripped.startswith("require ("):
                in_require = True
                continue
            if in_require and stripped == ")":
                in_require = False
                continue
            match = None
            if in_require:
                match = re.match(r"^([\w./\-]+)\s+(v[\w.\-+]+)$", stripped)
            elif stripped.startswith("require "):
                match = re.match(r"^require\s+([\w./\-]+)\s+(v[\w.\-+]+)$", stripped)
            if match:
                self._add(
                    "Go",
                    match.group(1),
                    match.group(2).lstrip("v"),
                    match.group(2),
                    "// indirect" not in line,
                    "runtime",
                    path,
                )

    def _parse_cargo(self, path: str, text: str) -> None:
        data = tomllib.loads(text)
        for section, scope in (
            ("dependencies", "runtime"),
            ("dev-dependencies", "dev"),
            ("build-dependencies", "build"),
        ):
            values = data.get(section)
            if not isinstance(values, dict):
                continue
            for name, spec in values.items():
                requirement: str | None = None
                version: str | None = None
                if isinstance(spec, str):
                    requirement = spec
                elif isinstance(spec, dict):
                    raw = spec.get("version")
                    requirement = str(raw) if raw else None
                if requirement and requirement.startswith("="):
                    version = requirement[1:].strip()
                self._add("crates.io", name, version, requirement, True, scope, path)


def parse_manifests(files: dict[str, str]) -> ParseResult:
    """Parse all supported manifests. ``files`` maps repository-relative paths to text."""
    unsupported_lockfiles = {"yarn.lock", "pnpm-lock.yaml"}
    limited: dict[str, str] = {}
    for path, text in files.items():
        name = PurePosixPath(path).name
        if (
            detect_manifest_kind(path)
            or name in unsupported_lockfiles
            or path.endswith(".txt")
        ) and len(text) <= 5_000_000:
            limited[path] = text
    return ManifestParser(limited).parse()
