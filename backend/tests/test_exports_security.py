"""Security regressions for report export formats."""

from __future__ import annotations

import csv
import io
import json

from repozen.services.exports import render_csv, render_html, render_sarif


def test_csv_export_escapes_formula_prefixes_after_ignored_characters() -> None:
    dangerous = [
        "=1+1",
        "+1+1",
        "-1+1",
        "@SUM(1,1)",
        " \t\r\n=HYPERLINK(\"https://attacker.invalid\",\"open\")",
        "\ufeff=1+1",
        "\u00a0\ufeff \u00a0=1+1",
        "\x00=1+1",
    ]
    rows = [{"title": value} for value in dangerous]

    rendered = render_csv(rows).decode("utf-8")
    exported = list(csv.DictReader(io.StringIO(rendered, newline="")))

    assert [row["title"] for row in exported] == [
        "'" + value.replace("\x00", "") for value in dangerous
    ]


def test_csv_export_preserves_ordinary_text() -> None:
    rendered = render_csv([{"title": "ordinary finding title"}]).decode("utf-8")

    assert next(csv.DictReader(io.StringIO(rendered, newline="")))["title"] == (
        "ordinary finding title"
    )


def test_csv_export_includes_provenance_without_faking_a_finding() -> None:
    provenance = {
        "commit_sha": "a" * 40,
        "coverage_complete": False,
        "scanner_runs": [{"scanner": "sast", "status": "degraded"}],
    }

    rows = list(
        csv.DictReader(
            io.StringIO(render_csv([], provenance=provenance).decode("utf-8"), newline="")
        )
    )

    assert len(rows) == 1
    assert rows[0]["record_type"] == "provenance"
    assert json.loads(rows[0]["scan_provenance_json"]) == provenance


def test_html_report_escapes_untrusted_finding_and_provenance_text() -> None:
    payload = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    rendered = render_html(
        [
            {
                "severity": 'high" onclick="alert(1)',
                "title": payload,
                "repository": payload,
                "category": payload,
                "status": payload,
                "path": payload,
            }
        ],
        title=payload,
        workspace_id=payload,
        generated_by=payload,
        provenance={
            "limitations": [payload],
            "coverage_complete": False,
            "scanner_runs": [{"scanner": payload, "status": "degraded", "warnings": [payload]}],
        },
    ).decode("utf-8")

    assert "<script>" not in rendered
    assert "<img src=x" not in rendered
    assert "&lt;script&gt;" in rendered
    assert "&lt;img src=x onerror=alert(1)&gt;" in rendered
    assert "Scan Coverage</strong>: incomplete" in rendered


def test_sarif_export_encodes_paths_and_ignores_invalid_line_numbers() -> None:
    rows = [
        {
            "scanner": "semgrep",
            "rule_id": "rule-1",
            "title": 'Untrusted "finding"',
            "category": "sast",
            "remediation": "Review safely",
            "start_line": "not-a-number",
            "end_line": 0,
            "path": "src/<script>alert(1)</script>.py",
            "severity": "high",
            "confidence": "high",
            "priority_score": 7.5,
            "status": "open",
            "repository": "demo",
            "package": None,
            "package_version": None,
            "fixed_version": None,
            "description": "Details",
        }
    ]

    sarif = json.loads(render_sarif(rows))
    result = sarif["runs"][0]["results"][0]
    physical = result["locations"][0]["physicalLocation"]

    assert result["message"]["text"] == 'Untrusted "finding"\n\nDetails'
    assert physical["artifactLocation"]["uri"] == (
        "src/%3Cscript%3Ealert%281%29%3C/script%3E.py"
    )
    assert "region" not in physical
