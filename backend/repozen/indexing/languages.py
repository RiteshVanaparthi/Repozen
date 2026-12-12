"""Language, framework and repository structure detection."""

from __future__ import annotations

from collections import Counter
from pathlib import PurePosixPath

from repozen.constants import LANGUAGE_BY_FILENAME, LANGUAGE_EXTENSIONS


def detect_language(path: str) -> str:
    pure = PurePosixPath(path)
    if pure.name in LANGUAGE_BY_FILENAME:
        return LANGUAGE_BY_FILENAME[pure.name]
    suffix = pure.suffix.lower()
    if suffix:
        return LANGUAGE_EXTENSIONS.get(suffix, "Text")
    return "Text"


def detect_manifest_kind(path: str) -> str | None:
    name = PurePosixPath(path).name
    mapping = {
        "package-lock.json": "npm_lock",
        "npm-shrinkwrap.json": "npm_lock",
        "package.json": "npm_manifest",
        "requirements.txt": "pip_requirements",
        "pyproject.toml": "pyproject",
        "Pipfile": "pipfile",
        "Pipfile.lock": "pipfile_lock",
        "poetry.lock": "poetry_lock",
        "setup.cfg": "setup_cfg",
        "pom.xml": "maven",
        "build.gradle": "gradle",
        "build.gradle.kts": "gradle",
        "go.mod": "go_mod",
        "Cargo.toml": "cargo",
    }
    return mapping.get(name)


def is_binary_bytes(data: bytes) -> bool:
    if not data:
        return False
    if b"\x00" in data[:8192]:
        return True
    sample = data[:8192]
    non_text = sum(1 for byte in sample if byte < 9 or 13 < byte < 32)
    return non_text / max(len(sample), 1) > 0.30


ENTRY_POINT_NAMES = {
    "main.py",
    "app.py",
    "manage.py",
    "wsgi.py",
    "asgi.py",
    "index.js",
    "index.ts",
    "server.js",
    "server.ts",
    "main.ts",
    "main.tsx",
    "main.jsx",
    "App.tsx",
    "App.jsx",
    "Main.java",
    "Program.cs",
    "main.go",
    "main.rs",
}

ENTRY_POINT_PATTERNS = (
    "src/main.",
    "src/index.",
    "src/app.",
    "cmd/",
    "app/main.py",
)

FRAMEWORK_HINTS = {
    "react": "React",
    "react-dom": "React",
    "next": "Next.js",
    "vue": "Vue",
    "nuxt": "Nuxt",
    "@angular/core": "Angular",
    "svelte": "Svelte",
    "express": "Express",
    "fastify": "Fastify",
    "vite": "Vite",
    "jest": "Jest",
    "vitest": "Vitest",
    "tailwindcss": "Tailwind CSS",
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
    "sqlalchemy": "SQLAlchemy",
    "pytest": "pytest",
    "celery": "Celery",
    "spring-boot": "Spring Boot",
    "spring-boot-starter": "Spring Boot",
    "junit": "JUnit",
    "quarkus": "Quarkus",
    "gin-gonic": "Gin",
    "github.com/gin-gonic/gin": "Gin",
    "actix-web": "Actix Web",
    "axum": "Axum",
    "rails": "Rails",
    "laravel/framework": "Laravel",
}


def detect_frameworks(
    *, dependency_names: list[str], file_paths: list[str], manifests: list[str]
) -> list[str]:
    found: set[str] = set()
    names = {n.lower() for n in dependency_names}
    for key, label in FRAMEWORK_HINTS.items():
        lowered = key.lower()
        if lowered in names or any(lowered in name for name in names if len(lowered) > 4):
            found.add(label)
    if "Dockerfile" in {PurePosixPath(p).name for p in file_paths}:
        found.add("Docker")
    if any(p.startswith(".github/workflows/") for p in file_paths):
        found.add("GitHub Actions")
    if "pom.xml" in manifests:
        found.add("Maven")
    if any(p.endswith(("build.gradle", "build.gradle.kts")) for p in manifests):
        found.add("Gradle")
    return sorted(found)


def find_entry_points(file_paths: list[str]) -> list[str]:
    entries: list[str] = []
    for path in file_paths:
        name = PurePosixPath(path).name
        dockerish = name.startswith("Dockerfile") or name in {
            "docker-compose.yml",
            "compose.yaml",
        }
        pattern_match = any(pattern in path for pattern in ENTRY_POINT_PATTERNS)
        if name in ENTRY_POINT_NAMES or (pattern_match and len(entries) < 20) or dockerish:
            entries.append(path)
    # Stable, de-duplicated, limited.
    return list(dict.fromkeys(entries))[:25]


def directory_summary(file_paths: list[str], sizes: dict[str, int]) -> list[dict]:
    counts: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    for path in file_paths:
        parts = path.split("/")
        directory = "/".join(parts[:2]) if len(parts) > 2 else (parts[0] if len(parts) > 1 else ".")
        if len(parts) == 1:
            directory = "(root)"
        counts[directory] += 1
        totals[directory] += sizes.get(path, 0)
    return [
        {"path": directory, "files": count, "bytes": totals[directory]}
        for directory, count in counts.most_common(15)
    ]
