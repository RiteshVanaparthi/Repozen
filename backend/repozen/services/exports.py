"""Finding export renderers: CSV, JSON, SARIF 2.1.0, HTML and PDF."""

from __future__ import annotations

import csv
import html
import io
import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from repozen.serializers import iso

MAX_EXPORT_FINDINGS = 5000
MAX_PDF_FINDINGS = 400


def _cell(value: Any) -> str:
    text = "" if value is None else str(value)
    # Remove NULs before inspecting the prefix: otherwise a leading NUL can
    # hide a formula marker that becomes the first character in the CSV cell.
    text = text.replace("\x00", "")
    # Spreadsheet applications may ignore whitespace, line breaks, or a BOM
    # before a formula marker. Quote both direct and disguised prefixes.
    formula_probe = text.lstrip()
    while formula_probe.startswith("\ufeff"):
        formula_probe = formula_probe[1:].lstrip()
    if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) or formula_probe.startswith(
        ("=", "+", "-", "@")
    ):
        text = "'" + text
    return text


def finding_rows(findings: list, repository_names: dict[str, str]) -> list[dict[str, Any]]:
    rows = []
    for finding in findings[:MAX_EXPORT_FINDINGS]:
        evidence = finding.evidence or {}
        rows.append(
            {
                "id": finding.id,
                "repository": repository_names.get(finding.repository_id, ""),
                "category": finding.category,
                "scanner": finding.scanner,
                "rule_id": finding.rule_id,
                "title": finding.title,
                "severity": finding.severity,
                "confidence": finding.confidence,
                "priority_score": finding.priority_score,
                "status": finding.status,
                "package": finding.package_name or "",
                "package_version": finding.package_version or "",
                "manifest_path": finding.manifest_path or "",
                "path": evidence.get("path") or "",
                "start_line": evidence.get("start_line") or "",
                "end_line": evidence.get("end_line") or "",
                "fix_available": finding.fix_available,
                "fixed_version": finding.fixed_version or "",
                "occurrence_count": finding.occurrence_count,
                "first_seen_scan_id": finding.first_seen_scan_id or "",
                "created_at": iso(finding.created_at) or "",
                "updated_at": iso(finding.updated_at) or "",
                "description": finding.description or "",
                "remediation": finding.remediation or "",
                "snippet": evidence.get("snippet") or "",
            }
        )
    return rows


def render_csv(
    rows: list[dict[str, Any]], provenance: dict[str, Any] | None = None
) -> bytes:
    buffer = io.StringIO()
    fields = list(rows[0].keys()) if rows else [
        "id",
        "repository",
        "category",
        "scanner",
        "rule_id",
        "title",
        "severity",
    ]
    if provenance is not None:
        writer = csv.DictWriter(
            buffer,
            fieldnames=["record_type", *fields, "scan_provenance_json"],
            extrasaction="ignore",
        )
        writer.writeheader()
        writer.writerow(
            {
                "record_type": "provenance",
                "scan_provenance_json": json.dumps(provenance, ensure_ascii=False),
            }
        )
        for row in rows:
            writer.writerow(
                {"record_type": "finding", **{key: _cell(value) for key, value in row.items()}}
            )
        return buffer.getvalue().encode("utf-8")
    if not rows:
        buffer.write("id,repository,category,scanner,rule_id,title,severity\n")
        return buffer.getvalue().encode("utf-8")
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0].keys()), extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: _cell(value) for key, value in row.items()})
    return buffer.getvalue().encode("utf-8")


def render_json(
    rows: list[dict[str, Any]],
    *,
    workspace_id: str,
    generated_by: str,
    filters: dict[str, Any] | None = None,
    provenance: dict[str, Any] | None = None,
) -> bytes:
    payload = {
        "format": "repozen-findings",
        "version": 1,
        "generated_at": datetime.now(UTC).isoformat(),
        "generated_by": generated_by,
        "workspace_id": workspace_id,
        "filters": filters or {},
        "provenance": provenance or {},
        "count": len(rows),
        "findings": rows,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


SARIF_LEVEL = {
    "critical": "error",
    "high": "error",
    "medium": "warning",
    "low": "note",
    "info": "note",
}


def _sarif_line(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        line = value
    elif isinstance(value, str) and value.strip().isdecimal():
        try:
            line = int(value.strip())
        except (ValueError, OverflowError):
            return None
    else:
        return None
    return line if 1 <= line <= 2_147_483_647 else None


def render_sarif(
    rows: list[dict[str, Any]], provenance: dict[str, Any] | None = None
) -> bytes:
    rules: dict[str, dict[str, Any]] = {}
    results = []
    for row in rows:
        rule_key = f"{row['scanner']}:{row['rule_id']}"
        if rule_key not in rules:
            rule: dict[str, Any] = {
                "id": row["rule_id"],
                "name": row["rule_id"],
                "shortDescription": {"text": str(row["title"])[:1000]},
                "properties": {"category": row["category"], "scanner": row["scanner"]},
            }
            if row.get("remediation"):
                rule["help"] = {"text": str(row["remediation"])[:4000]}
            rules[rule_key] = rule
        region: dict[str, Any] = {}
        start_line = _sarif_line(row.get("start_line"))
        end_line = _sarif_line(row.get("end_line"))
        if start_line is not None:
            region["startLine"] = start_line
        if end_line is not None and start_line is not None and end_line >= start_line:
            region["endLine"] = end_line
        physical: dict[str, Any] = {}
        if row.get("path"):
            path = str(row["path"]).replace("\\", "/")
            physical["artifactLocation"] = {"uri": quote(path, safe="/-._~")}
        if region:
            physical["region"] = region
        result: dict[str, Any] = {
            "ruleId": row["rule_id"],
            "level": SARIF_LEVEL.get(str(row["severity"]), "warning"),
            "message": {"text": f"{row['title']}\n\n{row.get('description') or ''}".strip()[:8000]},
            "properties": {
                "severity": row["severity"],
                "confidence": row["confidence"],
                "priority": row["priority_score"],
                "status": row["status"],
                "repository": row["repository"],
                "package": row.get("package"),
                "packageVersion": row.get("package_version"),
                "fixedVersion": row.get("fixed_version"),
            },
        }
        if physical:
            result["locations"] = [{"physicalLocation": physical}]
        if row.get("fixed_version"):
            result["fixes"] = [
                {
                    "description": {
                        "text": f"Upgrade to {row['fixed_version']} or later"
                    }
                }
            ]
        results.append(result)
    payload = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Repozen",
                        "informationUri": "https://github.com/RiteshVanaparthi/Repozen",
                        "rules": list(rules.values()),
                    }
                },
                "results": results,
                "properties": provenance or {},
            }
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")


def render_html(
    rows: list[dict[str, Any]],
    *,
    title: str,
    workspace_id: str,
    generated_by: str,
    provenance: dict[str, Any] | None = None,
) -> bytes:
    prov = provenance or {}
    prov_lines = []
    if prov.get("commit_sha"):
        sha = html.escape(str(prov["commit_sha"]))
        prov_lines.append(f"<li><strong>Commit SHA</strong>: {sha}</li>")
    if prov.get("scan_timestamp"):
        prov_lines.append(
            f"<li><strong>Latest Scan</strong>: {html.escape(str(prov['scan_timestamp']))}</li>"
        )
    if prov.get("enabled_scanners"):
        scanners_str = ", ".join(str(s) for s in prov["enabled_scanners"])
        prov_lines.append(f"<li><strong>Active Scanners</strong>: {html.escape(scanners_str)}</li>")
    if prov.get("tool_versions"):
        tv_str = ", ".join(f"{k}={v}" for k, v in prov["tool_versions"].items())
        prov_lines.append(f"<li><strong>Tool Versions</strong>: {html.escape(tv_str)}</li>")
    if prov.get("skipped_items"):
        skipped = html.escape(json.dumps(prov["skipped_items"]))
        prov_lines.append(f"<li><strong>Skipped Items</strong>: {skipped}</li>")
    if prov.get("limitations"):
        lims = "; ".join(str(item) for item in prov["limitations"][:10])
        prov_lines.append(f"<li><strong>Coverage Limitations</strong>: {html.escape(lims)}</li>")
    if "coverage_complete" in prov:
        coverage = "complete" if prov["coverage_complete"] else "incomplete"
        prov_lines.append(f"<li><strong>Scan Coverage</strong>: {coverage}</li>")
    for run in prov.get("scanner_runs") or []:
        scanner = str(run.get("scanner") or "unknown")
        status = str(run.get("status") or "unknown")
        version = str(run.get("version") or "unavailable")
        warnings = run.get("warnings") or []
        detail = f"{scanner}: {status} (version {version})"
        if warnings:
            detail += f"; warnings: {'; '.join(str(item) for item in warnings[:3])}"
        prov_lines.append(f"<li><strong>Scanner Run</strong>: {html.escape(detail)}</li>")
    prov_html = (
        "<div class='prov'><h2>Scan Provenance &amp; Coverage</h2>"
        f"<ul>{''.join(prov_lines)}</ul></div>"
        if prov_lines
        else ""
    )
    counts: dict[str, int] = {}
    statuses: dict[str, int] = {}
    for row in rows:
        counts[str(row["severity"])] = counts.get(str(row["severity"]), 0) + 1
        statuses[str(row["status"])] = statuses.get(str(row["status"]), 0) + 1
    summary = "".join(
        f"<li><strong>{html.escape(severity)}</strong>: {count}</li>"
        for severity, count in sorted(counts.items())
    )
    status_html = "".join(
        f"<li><strong>{html.escape(status)}</strong>: {count}</li>"
        for status, count in sorted(statuses.items())
    )
    table_rows = []
    for row in rows:
        location = html.escape(str(row.get("path") or row.get("manifest_path") or ""))
        line = html.escape(str(row.get("start_line") or ""))
        table_rows.append(
            "<tr>"
            f"<td><span class='sev {html.escape(str(row['severity']))}'>"
            f"{html.escape(str(row['severity']))}</span></td>"
            f"<td>{html.escape(str(row['title']))}</td>"
            f"<td>{html.escape(str(row['repository']))}</td>"
            f"<td>{html.escape(str(row['category']))}</td>"
            f"<td>{html.escape(str(row['status']))}</td>"
            f"<td class='mono'>{location}:{line}</td>"
            "</tr>"
        )
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
:root {{ color-scheme: light; }}
body {{ font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif;
       margin: 2rem; color: #111827; background: #ffffff; }}
h1 {{ font-size: 1.5rem; margin-bottom: .25rem; }}
.meta {{ color: #6b7280; font-size: .85rem; margin-bottom: 1.5rem; }}
.cards {{ display: flex; gap: 2rem; flex-wrap: wrap; margin-bottom: 1.5rem; }}
.cards ul {{ margin: .25rem 0; padding-left: 1.2rem; }}
table {{ border-collapse: collapse; width: 100%; font-size: .85rem; }}
th, td {{ border-bottom: 1px solid #e5e7eb; padding: .45rem .5rem; text-align: left;
          vertical-align: top; }}
th {{ background: #f9fafb; font-weight: 600; }}
.mono {{ font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: .8rem; }}
.sev {{ padding: .1rem .4rem; border-radius: .25rem; font-weight: 600; }}
.sev.critical {{ background: #7f1d1d; color: white; }}
.sev.high {{ background: #fee2e2; color: #991b1b; }}
.sev.medium {{ background: #fef3c7; color: #92400e; }}
.sev.low {{ background: #dbeafe; color: #1e40af; }}
.sev.info {{ background: #f3f4f6; color: #374151; }}
</style>
</head>
<body>
<h1>{html.escape(title)}</h1>
<div class="meta">Generated {html.escape(datetime.now(UTC).isoformat())} by
{html.escape(generated_by)} &middot; workspace {html.escape(workspace_id)}</div>
{prov_html}
<div class="cards">
<div><h2>Severity</h2><ul>{summary or '<li>None</li>'}</ul></div>
<div><h2>Status</h2><ul>{status_html or '<li>None</li>'}</ul></div>
<div><h2>Total</h2><p><strong>{len(rows)}</strong> findings</p></div>
</div>
<table>
<thead><tr><th>Severity</th><th>Finding</th><th>Repository</th>
<th>Category</th><th>Status</th><th>Location</th></tr></thead>
<tbody>{''.join(table_rows) or '<tr><td colspan="6">No findings</td></tr>'}</tbody>
</table>
</body>
</html>"""
    return document.encode("utf-8")


def _pdf_text(value: str, limit: int = 1200) -> str:
    cleaned = value.encode("latin-1", "replace").decode("latin-1")
    return cleaned[:limit]


def render_pdf(
    rows: list[dict[str, Any]],
    *,
    title: str,
    workspace_id: str,
    generated_by: str,
    provenance: dict[str, Any] | None = None,
) -> bytes:
    from fpdf import FPDF
    from fpdf.enums import WrapMode

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(pdf.epw, 8, _pdf_text(title, 200), wrapmode=WrapMode.CHAR)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "", 8)
    pdf.set_text_color(100, 100, 100)
    pdf.multi_cell(
        pdf.epw,
        5,
        _pdf_text(
            f"Generated {datetime.now(UTC).isoformat()} by {generated_by} "
            f"| workspace {workspace_id} | {len(rows)} findings",
            300,
        ),
        wrapmode=WrapMode.CHAR,
    )
    pdf.ln(3)
    severity_counts: dict[str, int] = {}
    for row in rows:
        severity_counts[str(row["severity"])] = severity_counts.get(str(row["severity"]), 0) + 1
    pdf.set_text_color(20, 20, 20)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(0, 6, "Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "", 9)
    summary_text = ", ".join(f"{key}: {value}" for key, value in sorted(severity_counts.items()))
    pdf.multi_cell(pdf.epw, 5, _pdf_text(summary_text or "No findings", 500))
    prov = provenance or {}
    if prov:
        pdf.ln(2)
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 5, "Scan Provenance & Limitations", new_x="LMARGIN", new_y="NEXT")
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "", 8)
        prov_parts = []
        if prov.get("commit_sha"):
            prov_parts.append(f"Commit: {str(prov['commit_sha'])[:16]}")
        if prov.get("scan_timestamp"):
            prov_parts.append(f"Scan time: {prov['scan_timestamp']}")
        if prov.get("enabled_scanners"):
            prov_parts.append("Scanners: " + ", ".join(str(s) for s in prov["enabled_scanners"]))
        if prov.get("tool_versions"):
            prov_parts.append(
                "Tools: " + ", ".join(f"{k}={v}" for k, v in prov["tool_versions"].items())
            )
        if "coverage_complete" in prov:
            prov_parts.append(
                "Coverage: " + ("complete" if prov["coverage_complete"] else "incomplete")
            )
        if prov.get("scanner_runs"):
            prov_parts.append(
                "Scanner runs: "
                + ", ".join(
                    f"{run.get('scanner', 'unknown')}={run.get('status', 'unknown')}"
                    for run in prov["scanner_runs"]
                )
            )
        if prov.get("skipped_items"):
            prov_parts.append(f"Skipped: {json.dumps(prov['skipped_items'])}")
        if prov.get("limitations"):
            prov_parts.append(
                "Limitations: " + "; ".join(str(x) for x in prov["limitations"][:5])
            )
        if prov_parts:
            pdf.multi_cell(
                pdf.epw, 4.5, _pdf_text(" | ".join(prov_parts), 900), wrapmode=WrapMode.CHAR
            )
    pdf.ln(3)
    for index, row in enumerate(rows[:MAX_PDF_FINDINGS], start=1):
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "B", 9)
        pdf.multi_cell(
            pdf.epw,
            5,
            _pdf_text(f"{index}. [{row['severity'].upper()}] {row['title']}", 300),
            wrapmode=WrapMode.CHAR,
        )
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "", 8)
        location = str(row.get("path") or row.get("manifest_path") or "")
        if row.get("start_line"):
            location = f"{location}:{row['start_line']}"
        details = (
            f"{row['repository']} | {row['category']} | {row['status']}"
            + (f" | {location}" if location else "")
        )
        pdf.set_text_color(90, 90, 90)
        pdf.multi_cell(pdf.epw, 4.5, _pdf_text(details, 300), wrapmode=WrapMode.CHAR)
        pdf.set_text_color(30, 30, 30)
        if row.get("remediation"):
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(
                pdf.epw,
                4.5,
                _pdf_text(f"Remediation: {row['remediation']}", 500),
                wrapmode=WrapMode.CHAR,
            )
        pdf.ln(2)
    if len(rows) > MAX_PDF_FINDINGS:
        pdf.set_x(pdf.l_margin)
        pdf.set_font("Helvetica", "I", 8)
        pdf.multi_cell(
            pdf.epw,
            5,
            f"Report truncated: {len(rows) - MAX_PDF_FINDINGS} additional findings are "
            "available in CSV or SARIF format.",
        )
    return bytes(pdf.output())
