"""Least-privilege GitHub API integration.

Repositories are fetched through the GitHub tarball API rather than by cloning
with credentials. No repository code, hooks or submodules are executed.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import re
import socket
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any

import httpx

from repozen.config import get_settings
from repozen.errors import ApiError
from repozen.ingestion.archive import (
    ArchiveSecurityError,
    ExtractionLimits,
    extract_tar_gz,
)
from repozen.security import redact_text, redact_url

FULL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
ALLOWED_API_HOSTS = {"api.github.com", "github.com"}
ALLOWED_REDIRECT_SUFFIXES = (".github.com", ".githubusercontent.com")

GITHUB_NOT_CONFIGURED = (
    "GitHub is not configured. Add a GitHub personal access token in "
    "workspace settings or set REPOZEN_GITHUB_TOKEN."
)


class GitHubError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = redact_text(message, max_length=1000)
        self.status_code = status_code


def configured_token() -> str:
    return get_settings().github_token


def validate_full_name(full_name: str) -> tuple[str, str]:
    if not FULL_NAME_RE.match(full_name) or ".." in full_name:
        raise ApiError(400, "invalid_repository", "Repository must be in owner/name format")
    owner, name = full_name.split("/", 1)
    if owner.startswith(".") or name.startswith("."):
        raise ApiError(400, "invalid_repository", "Invalid repository name")
    return owner, name


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "Repozen/0.1",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _client(timeout: float = 30) -> httpx.Client:
    validate_github_api_url(get_settings().github_api_url)
    return httpx.Client(
        base_url=get_settings().github_api_url.rstrip("/"),
        timeout=httpx.Timeout(timeout, connect=10),
        follow_redirects=False,
        headers=_headers(None),
    )


def validate_github_api_url(url: str) -> str:
    """Reject GitHub API base URLs that could pivot to private or local services."""
    settings = get_settings()
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"https", "http"}:
        raise GitHubError("GitHub API URL must use http or https", 400)
    if parsed.username or parsed.password:
        raise GitHubError("GitHub API URL must not contain credentials", 400)
    if not parsed.hostname:
        raise GitHubError("GitHub API URL must include a hostname", 400)
    if parsed.hostname in ALLOWED_API_HOSTS:
        if parsed.scheme != "https":
            raise GitHubError("GitHub API URL must use HTTPS", 400)
        return url.rstrip("/")
    if settings.is_production and parsed.scheme != "https":
        raise GitHubError("GitHub API URL must use HTTPS in production", 400)
    try:
        hostname_ip = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        hostname_ip = None
    if hostname_ip is not None and (
        hostname_ip.is_private
        or hostname_ip.is_loopback
        or hostname_ip.is_link_local
        or hostname_ip.is_multicast
        or hostname_ip.is_reserved
        or hostname_ip.is_unspecified
    ):
        raise GitHubError("GitHub API URL must not resolve to a private or local address", 400)
    if settings.is_test and (parsed.hostname.lower() == "localhost" or parsed.scheme != "https"):
        raise GitHubError("GitHub API URL must not use local or plain HTTP targets", 400)
    if settings.is_production or parsed.scheme != "http":
        try:
            addresses = socket.getaddrinfo(
                parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM
            )
        except OSError as exc:
            raise GitHubError("Could not resolve GitHub API hostname", 502) from exc
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                raise GitHubError(
                    "GitHub API URL must not resolve to a private or local address", 400
                )
    elif parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise GitHubError("Local GitHub API URLs are only allowed for development", 400)
    return url.rstrip("/")


def _validate_download_url(url: str) -> str:
    """Validate a redirect destination before making a request to it."""
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError as exc:
        raise GitHubError("GitHub returned an unsafe download URL", 502) from exc
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise GitHubError("GitHub returned an unsafe download URL", 502)
    try:
        port = parsed.port
    except ValueError as exc:
        raise GitHubError("GitHub returned an unsafe download URL", 502) from exc
    if port not in {None, 443}:
        raise GitHubError("GitHub returned an unsafe download URL", 502)
    host = parsed.hostname.lower()
    if host not in ALLOWED_API_HOSTS and not host.endswith(ALLOWED_REDIRECT_SUFFIXES):
        raise GitHubError("GitHub returned an unexpected download host", 502)
    if parsed.fragment:
        raise GitHubError("GitHub returned an unsafe download URL", 502)
    return url


def _open_archive_response(
    client: httpx.Client, url: str, headers: dict[str, str]
) -> httpx.Response:
    """Follow only bounded, explicitly validated GitHub archive redirects.

    Authorization is sent only to the configured GitHub API endpoint. Redirect
    targets receive no request headers beyond the client's non-secret defaults.
    """
    for redirect_count in range(6):
        response = client.send(
            client.build_request("GET", url, headers=headers), stream=True
        )
        if response.status_code not in {301, 302, 303, 307, 308}:
            return response
        location = response.headers.get("Location")
        try:
            redirect_url = urllib.parse.urljoin(str(response.url), location or "")
        except ValueError as exc:
            response.close()
            raise GitHubError("GitHub returned an invalid download redirect", 502) from exc
        response.close()
        client.cookies.clear()
        if not location or redirect_count == 5:
            raise GitHubError("GitHub returned too many or invalid download redirects", 502)
        url = _validate_download_url(redirect_url)
        headers = {}
    raise GitHubError("GitHub returned too many download redirects", 502)


def _handle_archive_error(response: httpx.Response) -> None:
    """Map streaming archive failures without buffering an untrusted body."""
    if response.status_code in {401, 403, 404}:
        _handle_error(response)
    raise GitHubError(f"GitHub archive request failed with status {response.status_code}", 502)


def _handle_error(response: httpx.Response) -> None:
    if response.status_code == 401:
        raise GitHubError("GitHub rejected the credentials (401). Check the token.", 401)
    if response.status_code == 403:
        remaining = response.headers.get("X-RateLimit-Remaining")
        if remaining == "0":
            raise GitHubError("GitHub API rate limit exceeded. Try again later.", 429)
        raise GitHubError(
            "GitHub denied access (403). The token needs repository read access.", 403
        )
    if response.status_code == 404:
        raise GitHubError("Repository not found or not accessible with these credentials.", 404)
    raise GitHubError(
        f"GitHub request failed with status {response.status_code}: {response.text[:300]}",
        502,
    )


def get_authenticated_user(token: str) -> dict[str, Any]:
    if not token:
        raise GitHubError(GITHUB_NOT_CONFIGURED)
    with _client() as client:
        response = client.get("/user", headers=_headers(token))
    if response.status_code >= 400:
        _handle_error(response)
    data = response.json()
    return {
        "login": data.get("login"),
        "name": data.get("name"),
        "scopes": [
            s.strip() for s in response.headers.get("X-OAuth-Scopes", "").split(",") if s.strip()
        ],
    }


def get_repository(full_name: str, token: str | None = None) -> dict[str, Any]:
    owner, name = validate_full_name(full_name)
    with _client() as client:
        response = client.get(
            f"/repos/{owner}/{name}", headers=_headers(token or configured_token())
        )
    if response.status_code >= 400:
        _handle_error(response)
    data = response.json()
    return {
        "id": str(data.get("id", "")),
        "full_name": data.get("full_name", full_name),
        "name": data.get("name", name),
        "owner": (data.get("owner") or {}).get("login", owner),
        "private": bool(data.get("private")),
        "visibility": data.get("visibility", "private" if data.get("private") else "public"),
        "default_branch": data.get("default_branch") or "main",
        "language": data.get("language"),
        "size_kb": int(data.get("size") or 0),
        "html_url": data.get("html_url"),
        "description": data.get("description") or "",
        "archived": bool(data.get("archived")),
    }


def list_repositories(token: str, limit: int = 200) -> list[dict[str, Any]]:
    if not token:
        raise GitHubError(GITHUB_NOT_CONFIGURED)
    items: list[dict[str, Any]] = []
    page = 1
    with _client() as client:
        while len(items) < limit and page <= 3:
            response = client.get(
                "/user/repos",
                headers=_headers(token),
                params={
                    "per_page": min(100, limit - len(items)),
                    "page": page,
                    "sort": "updated",
                    "affiliation": "owner,collaborator,organization_member",
                },
            )
            if response.status_code >= 400:
                _handle_error(response)
            batch = response.json()
            if not isinstance(batch, list) or not batch:
                break
            for repo in batch:
                items.append(
                    {
                        "id": str(repo.get("id", "")),
                        "full_name": repo.get("full_name"),
                        "name": repo.get("name"),
                        "owner": (repo.get("owner") or {}).get("login"),
                        "private": bool(repo.get("private")),
                        "default_branch": repo.get("default_branch") or "main",
                        "language": repo.get("language"),
                        "size_kb": int(repo.get("size") or 0),
                        "updated_at": repo.get("updated_at"),
                        "html_url": repo.get("html_url"),
                    }
                )
            page += 1
    return items[:limit]


def get_branch_commit(full_name: str, branch: str, token: str | None) -> str:
    owner, name = validate_full_name(full_name)
    with _client() as client:
        response = client.get(
            f"/repos/{owner}/{name}/commits",
            headers=_headers(token),
            params={"sha": branch, "per_page": 1},
        )
    if response.status_code >= 400:
        _handle_error(response)
    commits = response.json()
    if not isinstance(commits, list) or not commits:
        raise GitHubError(f"Branch '{branch}' has no commits")
    return str(commits[0].get("sha", ""))


def fetch_repository_archive(
    full_name: str,
    branch: str | None,
    token: str | None,
    destination: Path,
) -> dict[str, Any]:
    """Download and safely extract a repository tarball. Returns metadata."""
    settings = get_settings()
    meta = get_repository(full_name, token)
    ref = branch or meta["default_branch"]
    if meta["size_kb"] * 1024 > settings.repo_download_max_mb * 1024 * 1024:
        raise GitHubError(
            f"Repository is larger than the configured {settings.repo_download_max_mb} MB limit"
        )
    commit_sha = get_branch_commit(full_name, ref, token)
    owner, name = validate_full_name(full_name)
    tarball_path = f"/repos/{owner}/{name}/tarball/{urllib.parse.quote(ref, safe='')}"
    destination.mkdir(parents=True, exist_ok=True)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix="repozen-gh-", suffix=".tar.gz", dir=settings.data_dir / "tmp", delete=False
        ) as handle:
            temp_path = Path(handle.name)
            with _client(timeout=120) as client:
                response = _open_archive_response(
                    client, tarball_path, _headers(token or configured_token())
                )
                try:
                    _validate_download_url(str(response.url))
                    if response.status_code >= 400:
                        _handle_archive_error(response)
                    total = 0
                    max_bytes = settings.repo_download_max_mb * 1024 * 1024
                    for chunk in response.iter_bytes(256 * 1024):
                        total += len(chunk)
                        if total > max_bytes:
                            raise GitHubError("Repository archive exceeds the download limit")
                        handle.write(chunk)
                finally:
                    response.close()
        report = extract_tar_gz(temp_path, destination, ExtractionLimits.from_settings())
    except ArchiveSecurityError as exc:
        raise GitHubError(f"Repository archive rejected: {exc}", 400) from exc
    except httpx.HTTPError as exc:
        raise GitHubError(f"Could not reach GitHub: {exc}", 502) from exc
    finally:
        if temp_path:
            temp_path.unlink(missing_ok=True)
    return {
        "meta": meta,
        "commit_sha": commit_sha,
        "ref": ref,
        "extraction": report.as_dict(),
    }


def post_pull_request_comment(
    full_name: str, pr_number: int, body: str, token: str | None
) -> dict[str, Any]:
    """Create or update Repozen's redacted summary comment with bounded retries."""
    auth_token = token or configured_token()
    if not auth_token:
        raise GitHubError(GITHUB_NOT_CONFIGURED, 400)
    owner, name = validate_full_name(full_name)
    comments_url = f"/repos/{owner}/{name}/issues/{int(pr_number)}/comments"
    repository_comments_url = f"/repos/{owner}/{name}/issues/comments"
    comment_id_url = f"/repos/{owner}/{name}/issues/comments/"
    marker_hash = hmac.new(
        auth_token.encode(),
        f"{owner}/{name}#{int(pr_number)}".encode(),
        hashlib.sha256,
    ).hexdigest()[:32]
    marker = f"<!-- repozen-pr-summary:{marker_hash} -->"
    safe_body = f"{redact_text(body, max_length=60_000).rstrip()}\n\n{marker}"

    for attempt in range(3):
        response: httpx.Response | None = None
        try:
            with _client() as client:
                existing_id: int | None = None
                lookup = client.get(
                    repository_comments_url,
                    headers=_headers(auth_token),
                    params={"per_page": 100, "sort": "created", "direction": "desc"},
                )
                if lookup.status_code >= 400:
                    response = lookup
                else:
                    try:
                        comments = lookup.json()
                    except ValueError as exc:
                        raise GitHubError(
                            "GitHub returned an invalid pull request comment list", 502
                        ) from exc
                    if not isinstance(comments, list):
                        raise GitHubError(
                            "GitHub returned an invalid pull request comment list", 502
                        )
                    for comment in comments:
                        if (
                            isinstance(comment, dict)
                            and marker in str(comment.get("body") or "")
                            and str(comment.get("issue_url") or "")
                            .casefold()
                            .endswith(f"/repos/{owner}/{name}/issues/{int(pr_number)}".casefold())
                            and isinstance(comment.get("id"), int)
                        ):
                            existing_id = comment["id"]
                            break
                    if existing_id is None:
                        response = client.post(
                            comments_url,
                            headers=_headers(auth_token),
                            json={"body": safe_body},
                        )
                    else:
                        response = client.patch(
                            f"{comment_id_url}{existing_id}",
                            headers=_headers(auth_token),
                            json={"body": safe_body},
                        )
        except httpx.HTTPError as exc:
            if attempt < 2:
                time.sleep(0.5 * (2**attempt))
                continue
            raise GitHubError(f"Could not reach GitHub: {exc}", 502) from exc

        if response is None:
            raise GitHubError("GitHub did not return a comment response", 502)
        if response.status_code >= 400:
            retryable = response.status_code in {408, 429, 500, 502, 503, 504} or (
                response.status_code == 403
                and response.headers.get("X-RateLimit-Remaining") == "0"
            )
            if retryable and attempt < 2:
                try:
                    delay = min(5.0, max(0.0, float(response.headers.get("Retry-After", ""))))
                except ValueError:
                    delay = 0.5 * (2**attempt)
                time.sleep(delay)
                continue
            _handle_error(response)
        try:
            data = response.json()
        except ValueError as exc:
            raise GitHubError(
                "GitHub returned an invalid pull request comment response", 502
            ) from exc
        return {"id": data.get("id"), "html_url": data.get("html_url")}

    raise GitHubError("GitHub comment retries exhausted", 502)


def parse_added_line_numbers(patch: str) -> set[int]:
    """Return added line numbers from a unified diff patch."""
    added: set[int] = set()
    new_line: int | None = None
    for line in patch.splitlines():
        if line.startswith("@@"):
            match = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", line)
            new_line = int(match.group(1)) if match else None
        elif new_line is None or line.startswith("\\"):
            continue
        elif line.startswith("+"):
            added.add(new_line)
            new_line += 1
        elif line.startswith("-"):
            continue
        elif line.startswith(" "):
            new_line += 1
    return added


def pull_request_changed_lines(
    full_name: str, pr_number: int, token: str | None
) -> tuple[dict[str, set[int]], bool]:
    """Return added lines, with a completeness flag for truncated/unavailable patches."""
    auth_token = token or configured_token()
    if not auth_token:
        raise GitHubError(GITHUB_NOT_CONFIGURED, 400)
    owner, name = validate_full_name(full_name)
    changed: dict[str, set[int]] = {}
    complete = True
    with _client() as client:
        for page in range(1, 4):
            response = client.get(
                f"/repos/{owner}/{name}/pulls/{int(pr_number)}/files",
                headers=_headers(auth_token),
                params={"per_page": 100, "page": page},
            )
            if response.status_code >= 400:
                _handle_error(response)
            try:
                files = response.json()
            except ValueError as exc:
                raise GitHubError("GitHub returned invalid pull request file data", 502) from exc
            if not isinstance(files, list):
                raise GitHubError("GitHub returned invalid pull request file data", 502)
            for item in files:
                if not isinstance(item, dict):
                    complete = False
                    continue
                path = item.get("filename")
                patch = item.get("patch")
                if not isinstance(path, str) or not path:
                    complete = False
                    continue
                if not isinstance(patch, str):
                    complete = False
                    continue
                changed.setdefault(path, set()).update(parse_added_line_numbers(patch))
            if len(files) < 100:
                break
            if page == 3:
                complete = False
    return changed, complete


def create_pull_request_check(
    full_name: str,
    head_sha: str,
    *,
    title: str,
    summary: str,
    conclusion: str,
    annotations: list[dict[str, Any]],
    token: str | None,
) -> dict[str, Any]:
    """Publish a commit-specific GitHub Check Run with bounded safe annotations."""
    auth_token = token or configured_token()
    if not auth_token:
        raise GitHubError(GITHUB_NOT_CONFIGURED, 400)
    if not re.fullmatch(r"[0-9a-fA-F]{40}", head_sha):
        raise GitHubError("GitHub check requires a full commit SHA", 400)
    if conclusion not in {
        "success",
        "failure",
        "neutral",
        "cancelled",
        "timed_out",
        "action_required",
    }:
        raise GitHubError("Invalid GitHub check conclusion", 400)
    owner, name = validate_full_name(full_name)
    safe_annotations: list[dict[str, Any]] = []
    for annotation in annotations[:50]:
        path = annotation.get("path")
        start_line = annotation.get("start_line")
        end_line = annotation.get("end_line")
        level = annotation.get("annotation_level")
        message = annotation.get("message")
        normalized_path = path.replace("\\", "/") if isinstance(path, str) else ""
        if (
            not isinstance(path, str)
            or path.startswith(("/", "\\"))
            or re.match(r"^[A-Za-z]:", path)
            or "\x00" in path
            or any(part == ".." for part in normalized_path.split("/"))
            or not isinstance(start_line, int)
            or not isinstance(end_line, int)
            or start_line < 1
            or end_line < start_line
            or level not in {"notice", "warning", "failure"}
            or not isinstance(message, str)
        ):
            continue
        safe_annotations.append(
            {
                "path": path[:1000],
                "start_line": start_line,
                "end_line": end_line,
                "annotation_level": level,
                "message": redact_text(message, max_length=1000),
                "title": redact_text(
                    str(annotation.get("title") or "Repozen finding"), max_length=200
                ),
            }
        )
    payload = {
        "name": "Repozen Security",
        "head_sha": head_sha.lower(),
        "status": "completed",
        "conclusion": conclusion,
        "output": {
            "title": redact_text(title, max_length=250),
            "summary": redact_text(summary, max_length=60_000),
            "annotations": safe_annotations,
        },
    }
    try:
        with _client() as client:
            response = client.post(
                f"/repos/{owner}/{name}/check-runs",
                headers=_headers(auth_token),
                json=payload,
            )
    except httpx.HTTPError as exc:
        raise GitHubError(f"Could not reach GitHub: {exc}", 502) from exc
    if response.status_code >= 400:
        _handle_error(response)
    try:
        data = response.json()
    except ValueError as exc:
        raise GitHubError("GitHub returned an invalid check response", 502) from exc
    if not isinstance(data, dict):
        raise GitHubError("GitHub returned an invalid check response", 502)
    return {"id": data.get("id"), "html_url": data.get("html_url")}


def verify_webhook_signature(secret: str, body: bytes, signature_header: str | None) -> bool:
    import hashlib
    import hmac

    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    provided = signature_header.removeprefix("sha256=")
    return hmac.compare_digest(expected, provided)


def github_repo_url(full_name: str) -> str:
    owner, name = validate_full_name(full_name)
    return f"https://github.com/{owner}/{name}"


def safe_remote_url(url: str | None) -> str | None:
    return redact_url(url)
