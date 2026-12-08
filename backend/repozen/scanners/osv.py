"""OSV vulnerability data and dependency staleness checks."""

from __future__ import annotations

import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from repozen.config import get_settings
from repozen.db import utcnow
from repozen.logging_setup import get_logger
from repozen.models import AdvisoryCache, Dependency
from repozen.scanners.cvss import cvss_v3_score, severity_from_score

logger = get_logger("repozen.scanners.osv")


class OsvUnavailable(Exception):
    pass


def _headers() -> dict[str, str]:
    return {
        "User-Agent": "Repozen/0.1 (dependency vulnerability scanner)",
        "Accept": "application/json",
    }


class OsvClient:
    def __init__(self, base_url: str | None = None, timeout: float | None = None) -> None:
        settings = get_settings()
        self.base_url = (base_url or settings.osv_api_url).rstrip("/")
        self.timeout = timeout or settings.osv_timeout_seconds
        self._client = httpx.Client(
            base_url=self.base_url,
            timeout=httpx.Timeout(self.timeout, connect=10),
            headers=_headers(),
        )

    def close(self) -> None:
        self._client.close()

    def query_batch(self, queries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not queries:
            return []
        results: list[dict[str, Any]] = []
        batch_size = get_settings().osv_max_batch
        try:
            for start in range(0, len(queries), batch_size):
                batch = queries[start : start + batch_size]
                response = self._client.post("/querybatch", json={"queries": batch})
                if response.status_code >= 400:
                    raise OsvUnavailable(
                        f"OSV API returned {response.status_code}: {response.text[:200]}"
                    )
                payload = response.json()
                results.extend(payload.get("results", []))
        except httpx.HTTPError as exc:
            raise OsvUnavailable(f"OSV API request failed: {exc}") from exc
        return results

    def get_vuln(self, vuln_id: str) -> dict[str, Any]:
        try:
            response = self._client.get(f"/vulns/{urllib.parse.quote(vuln_id, safe='')}")
            if response.status_code == 404:
                raise OsvUnavailable(f"Advisory {vuln_id} not found")
            if response.status_code >= 400:
                raise OsvUnavailable(
                    f"OSV advisory request returned {response.status_code}"
                )
            return response.json()
        except httpx.HTTPError as exc:
            raise OsvUnavailable(f"OSV advisory request failed: {exc}") from exc


@dataclass
class OsvResolution:
    vulns_by_package: dict[tuple[str, str, str], list[dict[str, Any]]] = field(default_factory=dict)
    complete: bool = True
    warnings: list[str] = field(default_factory=list)
    packages_checked: int = 0
    cache_hits: int = 0


def _cache_get(db: Session, ecosystem: str, name: str, version: str) -> dict[str, Any] | None:
    entry = db.scalar(
        select(AdvisoryCache).where(
            AdvisoryCache.ecosystem == ecosystem,
            AdvisoryCache.name == name,
            AdvisoryCache.version == version,
        )
    )
    if entry and entry.expires_at > utcnow():
        return entry.payload
    return None


def _cache_put(
    db: Session, ecosystem: str, name: str, version: str, payload: dict[str, Any], ttl_hours: int
) -> None:
    entry = db.scalar(
        select(AdvisoryCache).where(
            AdvisoryCache.ecosystem == ecosystem,
            AdvisoryCache.name == name,
            AdvisoryCache.version == version,
        )
    )
    expires = utcnow() + timedelta(hours=ttl_hours)
    if entry:
        entry.payload = payload
        entry.fetched_at = utcnow()
        entry.expires_at = expires
    else:
        db.add(
            AdvisoryCache(
                ecosystem=ecosystem,
                name=name,
                version=version,
                payload=payload,
                expires_at=expires,
            )
        )


def resolve_vulnerabilities(
    db: Session, dependencies: list[Dependency], client: OsvClient | None = None
) -> OsvResolution:
    """Return vulnerability details for packages, using bounded caching."""
    settings = get_settings()
    resolution = OsvResolution()
    unique: dict[tuple[str, str, str], list[Dependency]] = {}
    for dep in dependencies:
        if not dep.version or not dep.ecosystem:
            continue
        key = (dep.ecosystem, dep.name, dep.version)
        unique.setdefault(key, []).append(dep)
    resolution.packages_checked = len(unique)
    if not unique:
        return resolution

    package_vuln_ids: dict[tuple[str, str, str], list[str]] = {}
    missing_queries: list[tuple[str, str, str]] = []
    for key, _deps in unique.items():
        cached = _cache_get(db, key[0], key[1], key[2])
        if cached is not None:
            resolution.cache_hits += 1
            package_vuln_ids[key] = list(cached.get("vuln_ids", []))
        else:
            missing_queries.append(key)

    owns_client = client is None
    client = client or OsvClient()
    try:
        if missing_queries:
            queries = [
                {"package": {"ecosystem": key[0], "name": key[1]}, "version": key[2]}
                for key in missing_queries
            ]
            try:
                results = client.query_batch(queries)
            except OsvUnavailable as exc:
                resolution.complete = False
                resolution.warnings.append(str(exc))
                results = []
            for key, result in zip(missing_queries, results, strict=False):
                vulns = result.get("vulns") or []
                ids = [v.get("id") for v in vulns if v.get("id")]
                package_vuln_ids[key] = ids
                _cache_put(
                    db,
                    key[0],
                    key[1],
                    key[2],
                    {"vuln_ids": ids, "checked_at": utcnow().isoformat()},
                    settings.osv_cache_hours,
                )

        detail_ids: set[str] = set()
        for ids in package_vuln_ids.values():
            detail_ids.update(ids)
        details: dict[str, dict[str, Any]] = {}
        missing_details: list[str] = []
        for vuln_id in sorted(detail_ids):
            cached = _cache_get(db, "osv", vuln_id, "detail")
            if cached is not None:
                details[vuln_id] = cached
            else:
                missing_details.append(vuln_id)

        if missing_details:
            def fetch(vuln_id: str) -> tuple[str, dict[str, Any] | None, str | None]:
                try:
                    return vuln_id, client.get_vuln(vuln_id), None
                except OsvUnavailable as exc:
                    return vuln_id, None, str(exc)

            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = [pool.submit(fetch, vuln_id) for vuln_id in missing_details[:500]]
                for future in as_completed(futures):
                    vuln_id, data, error = future.result()
                    if data is not None:
                        details[vuln_id] = data
                        _cache_put(
                            db, "osv", vuln_id, "detail", data, settings.osv_cache_hours
                        )
                    elif error:
                        resolution.complete = False
                        resolution.warnings.append(error[:300])

        for key, ids in package_vuln_ids.items():
            resolution.vulns_by_package[key] = [
                details[vuln_id]
                for vuln_id in ids
                if vuln_id in details and not details[vuln_id].get("withdrawn")
            ]
        db.commit()
    finally:
        if owns_client:
            client.close()
    return resolution


# ---------------------------------------------------------------------------
# Severity and advisory normalisation
# ---------------------------------------------------------------------------

SEVERITY_MAP = {
    "CRITICAL": "critical",
    "HIGH": "high",
    "MODERATE": "medium",
    "MEDIUM": "medium",
    "LOW": "low",
    "INFO": "info",
}


def advisory_severity(vuln: dict[str, Any]) -> tuple[str, str]:
    """Return (severity, confidence) from structured advisory data only."""
    db_specific = vuln.get("database_specific") or {}
    raw = str(db_specific.get("severity") or "").upper()
    if raw in SEVERITY_MAP:
        return SEVERITY_MAP[raw], "high"
    for entry in vuln.get("severity") or []:
        score_text = str(entry.get("score") or "")
        try:
            numeric = float(score_text)
        except ValueError:
            numeric = None
        if numeric is not None and 0 <= numeric <= 10:
            return severity_from_score(numeric), "high"
        score = cvss_v3_score(score_text)
        if score is not None:
            return severity_from_score(score), "high"
    affected = vuln.get("affected") or []
    for entry in affected:
        eco_severity = str((entry.get("ecosystem_specific") or {}).get("severity") or "").upper()
        if eco_severity in SEVERITY_MAP:
            return SEVERITY_MAP[eco_severity], "high"
    return "medium", "low"


def affected_versions(vuln: dict[str, Any], ecosystem: str, name: str) -> tuple[list[str], bool]:
    fixed_versions: list[str] = []
    listed = False
    for affected in vuln.get("affected") or []:
        package = affected.get("package") or {}
        if package.get("ecosystem") != ecosystem or package.get("name") != name:
            continue
        listed = True
        for version in affected.get("versions") or []:
            if version:
                listed = True
        for range_entry in affected.get("ranges") or []:
            for event in range_entry.get("events") or []:
                fixed = event.get("fixed")
                if fixed:
                    fixed_versions.append(str(fixed))
    return sorted(set(fixed_versions)), listed


def advisory_references(vuln: dict[str, Any]) -> list[dict[str, str]]:
    refs = []
    for ref in (vuln.get("references") or [])[:12]:
        url = ref.get("url")
        if isinstance(url, str) and url.startswith(("https://", "http://")):
            refs.append({"type": str(ref.get("type") or "WEB"), "url": url})
    database = (vuln.get("database_specific") or {}).get("url")
    if isinstance(database, str) and database.startswith(("https://", "http://")):
        refs.append({"type": "ADVISORY", "url": database})
    return refs[:12]


# ---------------------------------------------------------------------------
# Outdated detection (kept separate from vulnerability status)
# ---------------------------------------------------------------------------

def _parse_version(value: str):
    try:
        from packaging.version import Version

        normalized = value.strip().lstrip("v=")
        return Version(normalized)
    except Exception:
        return None


def _registry_latest(ecosystem: str, name: str, client: httpx.Client) -> str | None:
    if ecosystem == "npm":
        url = f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='')}/latest"
        response = client.get(url)
        if response.status_code >= 400:
            return None
        return str((response.json() or {}).get("version") or "") or None
    if ecosystem == "PyPI":
        url = f"https://pypi.org/pypi/{urllib.parse.quote(name, safe='')}/json"
        response = client.get(url)
        if response.status_code >= 400:
            return None
        return str(((response.json() or {}).get("info") or {}).get("version") or "") or None
    return None


@dataclass
class OutdatedResult:
    checked: int = 0
    outdated: int = 0
    unknown: int = 0
    warnings: list[str] = field(default_factory=list)
    complete: bool = True


def check_outdated(db: Session, dependencies: list[Dependency], ctx=None) -> OutdatedResult:  # type: ignore[no-untyped-def]
    settings = get_settings()
    result = OutdatedResult()
    if not settings.outdated_check_enabled:
        result.warnings.append("Outdated dependency checks are disabled by configuration")
        return result
    candidates = [
        dep
        for dep in dependencies
        if dep.direct
        and dep.version
        and dep.ecosystem in {"npm", "PyPI"}
        and dep.scope in {"runtime", "dev", "optional"}
    ][:80]
    if not candidates:
        return result
    # Deduplicate package coordinates.
    unique: dict[tuple[str, str], list[Dependency]] = {}
    for dep in candidates:
        unique.setdefault((dep.ecosystem, dep.name), []).append(dep)
    latest_map: dict[tuple[str, str], str | None] = {}
    missing: list[tuple[str, str]] = []
    for key in unique:
        cached = _cache_get(db, f"{key[0]}:latest", key[1], "latest")
        if cached is not None:
            latest_map[key] = cached.get("latest")
        else:
            missing.append(key)
    client = httpx.Client(
        timeout=httpx.Timeout(15, connect=8),
        headers={"User-Agent": "Repozen/0.1"},
        follow_redirects=True,
    )
    try:
        if missing:
            def fetch(key: tuple[str, str]) -> tuple[tuple[str, str], str | None, str | None]:
                try:
                    return key, _registry_latest(key[0], key[1], client), None
                except Exception as exc:
                    return key, None, str(exc)

            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = [pool.submit(fetch, key) for key in missing[:80]]
                for future in as_completed(futures):
                    key, latest, error = future.result()
                    if latest:
                        latest_map[key] = latest
                        _cache_put(
                            db,
                            f"{key[0]}:latest",
                            key[1],
                            "latest",
                            {"latest": latest},
                            settings.outdated_cache_hours,
                        )
                    else:
                        latest_map[key] = None
                        if error:
                            result.warnings.append(f"{key[0]}/{key[1]}: {error[:160]}")
                        else:
                            result.warnings.append(f"{key[0]}/{key[1]}: latest version unavailable")
        for key, deps in unique.items():
            latest = latest_map.get(key)
            for dep in deps:
                metadata = dict(dep.metadata_json or {})
                metadata["latest_version"] = latest
                current = _parse_version(dep.version or "")
                latest_parsed = _parse_version(latest or "")
                if latest and current and latest_parsed:
                    metadata["outdated"] = latest_parsed > current
                    result.checked += 1
                    if metadata["outdated"]:
                        result.outdated += 1
                else:
                    metadata["outdated"] = None
                    result.unknown += 1
                dep.metadata_json = metadata
        db.commit()
    finally:
        client.close()
    return result


def short_advisory_ids(vuln: dict[str, Any]) -> list[str]:
    ids = [str(vuln.get("id") or "")]
    for alias in vuln.get("aliases") or []:
        if isinstance(alias, str):
            ids.append(alias)
    return [value for value in ids if value][:8]


def safe_description(vuln: dict[str, Any]) -> str:
    from repozen.security import redact_text

    text = str(vuln.get("details") or vuln.get("summary") or "")
    return redact_text(text, max_length=6000).strip()
