"""Dependency manifest and lockfile parsers.

Supported: npm (package-lock v1/v2/v3, package.json direct), Python
(requirements.txt, pyproject.toml, Pipfile, Pipfile.lock, setup.cfg), Maven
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

from defusedxml import ElementTree as ET  # type: ignore[import-untyped]

from repozen.indexing.languages import detect_manifest_kind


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


class ManifestParser:
    def __init__(self, files: dict[str, str]) -> None:
        self.files = files
        self.result = ParseResult()
        self._by_name: dict[str, str] = {}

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
        if "npm_manifest" in kinds:
            lock_dirs = {str(PurePosixPath(p).parent) for p in kinds.get("npm_lock", [])}
            for path in kinds["npm_manifest"]:
                parent = str(PurePosixPath(path).parent)
                if parent in lock_dirs:
                    continue
                self._parse_package_json(path, self.files[path])
        for kind, parser in (
            ("pip_requirements", self._parse_requirements),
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
        for unsupported in ("yarn.lock", "pnpm-lock.yaml", "poetry.lock"):
            for path in self.files:
                if PurePosixPath(path).name == unsupported:
                    self.result.warnings.append(
                        f"{path} is not parsed yet; resolved versions may be incomplete"
                    )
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
                metadata={"chain": chain, "resolved": True},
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
                    metadata={"chain": current_chain, "resolved": True},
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
    unsupported_lockfiles = {"yarn.lock", "pnpm-lock.yaml", "poetry.lock"}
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
