"""
Turns a comparison into a document the reviewer can keep or send on.

HTML rather than PDF: it opens as a document anywhere, prints to PDF from the
browser, and needs no new dependency. Everything written into it comes from a
contract or from the model, so every value is escaped.
"""

import html
import re
from datetime import datetime

from app.documents.shapes import utc_now
from app.services.comparison import ClauseChange, ComparedClause, count_changes

CHANGE_WORDS = {
    ClauseChange.UNCHANGED: "Same",
    ClauseChange.CHANGED: "Changed",
    ClauseChange.ADDED: "Only in the second",
    ClauseChange.REMOVED: "Only in the first",
}

NO_SUMMARY = "No summary was written for this comparison."
NO_CLAUSE = "Not in this contract"

_STYLE = """
body { font-family: Segoe UI, Arial, sans-serif; color: #1f2328; margin: 2rem auto; max-width: 60rem; }
h1 { font-size: 1.4rem; margin-bottom: 0.25rem; }
.meta { color: #656d76; font-size: 0.85rem; margin-bottom: 1.5rem; }
.summary { background: #f6f8fa; border: 1px solid #d0d7de; border-radius: 6px; padding: 1rem; }
.counts { margin: 1.5rem 0; font-size: 0.9rem; }
.counts span { margin-right: 1.5rem; }
table { border-collapse: collapse; width: 100%; font-size: 0.85rem; }
th, td { border: 1px solid #d0d7de; padding: 0.5rem 0.7rem; text-align: left; vertical-align: top; }
th { background: #f6f8fa; }
td.change { white-space: nowrap; }
td.missing { color: #656d76; font-style: italic; }
"""


def build_report(
    left_name: str,
    right_name: str,
    compared: list[ComparedClause],
    change_summary: str | None = None,
    generated_at: datetime | None = None,
) -> str:
    """The whole comparison as one self-contained HTML document."""
    counts = count_changes(compared)
    when = (generated_at or utc_now()).strftime("%d %B %Y at %H:%M UTC")

    counted = " ".join(
        f"<span><strong>{counts[change]}</strong> {CHANGE_WORDS[change].lower()}</span>"
        for change in ClauseChange
    )
    rows = "\n".join(_row(clause) for clause in compared) or (
        '<tr><td colspan="4">Neither contract has any clauses to compare.</td></tr>'
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Contract comparison: {_safe(left_name)} and {_safe(right_name)}</title>
<style>{_STYLE}</style>
</head>
<body>
<h1>Contract comparison</h1>
<p class="meta">{_safe(left_name)} compared with {_safe(right_name)} &middot; {when}</p>

<div class="summary">{_safe(change_summary or NO_SUMMARY)}</div>

<p class="counts">{counted}</p>

<table>
<thead>
<tr><th>Clause</th><th>Outcome</th><th>{_safe(left_name)}</th><th>{_safe(right_name)}</th></tr>
</thead>
<tbody>
{rows}
</tbody>
</table>
</body>
</html>
"""


def report_filename(left_name: str, right_name: str) -> str:
    return f"comparison-{_slug(left_name)}-vs-{_slug(right_name)}.html"


def _row(clause: ComparedClause) -> str:
    return (
        "<tr>"
        f"<td>{_safe(clause.label)}</td>"
        f'<td class="change">{CHANGE_WORDS[clause.change]}</td>'
        f"{_cell(clause.left.text if clause.left else None)}"
        f"{_cell(clause.right.text if clause.right else None)}"
        "</tr>"
    )


def _cell(text: str | None) -> str:
    if text is None:
        return f'<td class="missing">{NO_CLAUSE}</td>'
    return f"<td>{_safe(text)}</td>"


def _safe(text: str) -> str:
    # contract wording and the model's summary are both untrusted here
    return html.escape(text)


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:40] or "contract"
