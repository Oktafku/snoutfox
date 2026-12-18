"""HTML rendering of the evidence report: one self-contained page, no JavaScript, no external files."""

from __future__ import annotations

from html import escape

from .judge import GAPS

CSS = """
:root { --ink: #0e1a2b; --paper: #f7f9fc; --line: #d5dbe5; --muted: #5a6577; --accent: #5b4bff;
  --pass: #1e7e34; --fail: #c62828; --noresult: #b26a00; --untested: #6b7280; color-scheme: light dark; }
@media (prefers-color-scheme: dark) {
  :root { --ink: #e8edf5; --paper: #0e1a2b; --line: #2c3a50; --muted: #9aa6b8; --accent: #9d93ff;
    --pass: #5cc47a; --fail: #ff7a7a; --noresult: #f0b440; --untested: #9aa6b8; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--paper); color: var(--ink); line-height: 1.45;
  font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 72rem; margin: 0 auto; padding: 2rem 1.25rem 4rem; }
h1 { font-size: 1.6rem; margin: 0 0 .25rem; }
h2 { font-size: 1.15rem; margin: 2.25rem 0 .75rem; padding-bottom: .3rem; border-bottom: 1px solid var(--line); }
p { margin: .4rem 0; }
.meta, .note { color: var(--muted); font-size: .9rem; }
code, .mono { font-family: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; font-size: .85em; }
.bar { display: flex; height: .9rem; border: 1px solid var(--line); margin: 1rem 0 .5rem; }
.bar span { display: block; }
.counts { display: flex; flex-wrap: wrap; gap: .5rem 1.5rem; margin: 0; padding: 0; list-style: none; }
.counts b { font-size: 1.3rem; margin-right: .3rem; }
.s { white-space: nowrap; font-weight: 600; }
.s::before { content: ""; display: inline-block; width: .6rem; height: .6rem; margin-right: .35rem;
  background: currentColor; }
.pass { color: var(--pass); } .fail { color: var(--fail); }
.noresult { color: var(--noresult); } .untested { color: var(--untested); }
.bar .pass { background: var(--pass); } .bar .fail { background: var(--fail); }
.bar .noresult { background: var(--noresult); } .bar .untested { background: var(--untested); }
.table { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: .9rem; }
th, td { text-align: left; vertical-align: top; padding: .45rem .6rem; border-bottom: 1px solid var(--line); }
th { font-weight: 600; color: var(--muted); }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tbody tr:hover { background: color-mix(in srgb, var(--accent) 6%, transparent); }
.hash { word-break: break-all; }
footer { margin-top: 3rem; color: var(--muted); font-size: .85rem; }
@page { size: A4 landscape; margin: 12mm; }
@media print {
  :root { --ink: #000; --paper: #fff; --line: #bbb; --muted: #444; --pass: #1e7e34; --fail: #c62828;
    --noresult: #b26a00; --untested: #6b7280; color-scheme: light; }
  body { font-size: 10pt; } main { max-width: none; padding: 0; }
  .bar, .s::before { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  h2 { break-after: avoid; } tr { break-inside: avoid; } thead { display: table-header-group; }
  .table { overflow: visible; } tbody tr:hover { background: none; }
}
"""


def _e(value) -> str:
    if value is None:
        return ""
    return escape(f"{value:g}" if isinstance(value, float) else str(value))


def _status(status: str) -> str:
    return f'<span class="s {status.replace(" ", "")}">{escape(status)}</span>'


def _table(head: list[str], rows: list[list[str]], numeric: set[int] = frozenset()) -> list[str]:
    """Cells in `rows` are already escaped HTML."""
    th = "".join(f"<th{' class=num' if i in numeric else ''}>{h}</th>" for i, h in enumerate(head))
    out = ['<div class="table"><table>', f"<thead><tr>{th}</tr></thead>", "<tbody>"]
    for row in rows:
        out.append("<tr>" + "".join(f"<td{' class=num' if i in numeric else ''}>{c}</td>" for i, c in enumerate(row)))
    return out + ["</tbody></table></div>"]


def render_html(r: dict) -> str:
    s = r["summary"]
    total = sum(s.values()) or 1
    by_id = {q["id"]: q for q in r["requirements"]}
    meta = f"Generated {_e(r['generated_at'])} by {_e(r['tool']['name'])} {_e(r['tool']['version'])}"
    meta += f" · commit <code>{_e(r['commit'])}</code>" if r["commit"] else ""
    meta += f" · results from {_e(r['results_generated_at'])}" if r["results_generated_at"] else ""
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        '<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Evidence report: {_e(r['release'])}</title>",
        f"<style>{CSS}</style></head>",
        "<body><main>",
        f"<h1>Evidence report: {_e(r['release'])}</h1>",
        f'<p class="meta">{meta}</p>',
        '<div class="bar" aria-hidden="true">'
        + "".join(
            f'<span class="{k.replace(" ", "")}" style="width:{100 * n / total:.2f}%"></span>'
            for k, n in s.items()
            if n
        )
        + "</div>",
        '<ul class="counts">'
        + "".join(f'<li><b>{n}</b><span class="s {k.replace(" ", "")}">{escape(k)}</span></li>' for k, n in s.items())
        + "</ul>",
        "<h2>Gaps, highest risk first</h2>",
    ]
    if r["gaps"]:
        rows = [[_e(by_id[i]["risk"]), _status(by_id[i]["status"]), _e(i), _e(by_id[i]["reason"])] for i in r["gaps"]]
        out += _table(["Risk", "Status", "Requirement", "Why"], rows, {0})
    else:
        out.append("<p>None.</p>")
    if r["diff"]:
        d = r["diff"]
        out.append(f"<h2>Changes since {_e(d['previous_release'])}</h2>")
        items = [f"<li>{_e(c['id'])}: {_status(c['from'])} → {_status(c['to'])}</li>" for c in d["changed"]]
        items += [f"<li>{_e(i)}: new requirement</li>" for i in d["added"]]
        items += [f"<li>{_e(i)}: removed</li>" for i in d["removed"]]
        out.append(f"<ul>{''.join(items)}</ul>" if items else "<p>No status changes.</p>")
    rows = []
    for q in r["requirements"]:
        crit = (
            f"<code>{_e(q['metric'])} {_e(q['comparator'])} {_e(q['threshold'])}</code>"
            if q["metric"]
            else "linked tests pass (no acceptance criterion)"
        )
        rows.append(
            [
                _e(q["id"]),
                _e(q["statement"]),
                crit,
                _e(q["rationale"]),
                _e(q["value"]),
                f"{q['tests_passed']}/{q['tests_failed']}",
                _e(q["risk"]),
                _status(q["status"]),
            ]
        )
    out.append("<h2>All requirements</h2>")
    head = ["Requirement", "Statement", "Criterion", "Reason for threshold", "Value", "Tests (pass/fail)", "Risk"]
    out += _table(head + ["Status"], rows, {4, 6})
    comps = list(dict.fromkeys(c for q in r["requirements"] for c in q.get("components", [])))
    if comps:
        rows = []
        for c in comps:
            mine = [q for q in r["requirements"] if c in q.get("components", [])]
            listed = ", ".join(f"{_e(q['id'])} {_status(q['status'])}" for q in mine)
            rows.append([_e(c), listed, _e(sum(q["status"] in GAPS for q in mine))])
        out.append("<h2>Requirements by component</h2>")
        out += _table(["Component", "Requirements", "Gaps"], rows, {2})
    if r["clauses"]:
        packs = dict.fromkeys(f"{c['pack']} ({c['pack_status']})" for c in r["clauses"])
        out += [
            "<h2>Clause coverage</h2>",
            '<p class="note">Informative mapping, not legal advice. Packs: ' + _e("; ".join(packs)) + ".</p>",
        ]
        rows = []
        for c in r["clauses"]:
            reqs = ", ".join(f"{_e(q['id'])} {_status(q['status'])}" for q in c["requirements"]) or "none mapped"
            rows.append([_e(c["ref"]), _e(c["title"]), reqs, _e(sum(q["status"] in GAPS for q in c["requirements"]))])
        out += _table(["Clause", "Title", "Requirements", "Gaps"], rows, {3})
    out.append("<h2>Provenance</h2>")
    rows = [[_e(i["role"]), _e(i["path"]), f'<code class="hash">{_e(i["sha256"])}</code>'] for i in r["inputs"]]
    out += _table(["Input", "File", "SHA-256"], rows)
    out += [
        "<footer>Rendered from the report JSON, which is the evidence record. "
        "Clause mappings are informative, not legal advice.</footer>",
        "</main></body></html>",
    ]
    return "\n".join(out) + "\n"
