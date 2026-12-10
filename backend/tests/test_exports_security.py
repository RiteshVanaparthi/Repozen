"""Security regressions for report export formats."""

from __future__ import annotations

import csv
import io

from repozen.services.exports import render_csv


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
