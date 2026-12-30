"""HTML pages of the evidence report: self-contained, no JavaScript, nothing loaded from outside."""

from __future__ import annotations

from html import escape
from pathlib import Path

from .judge import GAPS, exact, rounded

ASSETS = Path(__file__).parent / "assets"
STATUS_ORDER = ("pass", "untested", "no result", "fail")  # order in the status bar: fails at the right end

LIGHT = "--paper:#F7F9FC;--ink:#0E1A2B;--mut:#5A6577;--rule:#D9DFE8;--acc:#5B4BFF;--mark:#5B4BFF;--pass:#2E8B57;"
LIGHT += "--fail:#C62828;--nr:#B26A00;--ut:#6B7280;color-scheme:light"
DARK = "--paper:#0B1422;--ink:#EEF2F8;--mut:#93A0B4;--rule:#22324A;--acc:#A69DFF;--mark:#C8F03C;--pass:#4FB878;"
DARK += "--fail:#FF7A7A;--nr:#F0B440;--ut:#93A0B4;color-scheme:dark"

# Theme: follows the reader's system setting; the Auto / Light / Dark switch overrides it with CSS only (:has).
CSS = f"""
:root{{{LIGHT}}}
@media (prefers-color-scheme:dark){{:root:not(:has(#theme-light:checked)){{{DARK}}}}}
:root:has(#theme-dark:checked){{{DARK}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--paper);color:var(--ink);
  font:15px/1.6 Inter,system-ui,-apple-system,"Segoe UI",sans-serif}}
code,.mono,.lbl{{font-family:"JetBrains Mono",ui-monospace,"SFMono-Regular",Menlo,Consolas,monospace}}
.lbl{{font-size:11px;letter-spacing:.04em;color:var(--mut);text-transform:uppercase}}
.page{{max-width:1080px;margin:0 auto;padding:44px 32px 72px;display:grid;grid-template-columns:minmax(0,1fr) 260px;
  column-gap:48px}}
.full{{grid-column:1/-1;min-width:0}}
.top{{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;border-bottom:1.5px solid var(--ink);
  padding-bottom:14px;margin-bottom:36px}}
.brand{{display:flex;align-items:center;gap:8px}}.brand svg{{width:28px;height:28px}}
.brand circle{{fill:var(--ink)}}.brand path{{stroke:var(--mark)}}
.meta{{text-align:right}}.meta .lbl,.lbl .v{{text-transform:none}}  /* data keeps its case */
.theme{{display:inline-flex;border:1px solid var(--rule);border-radius:6px;overflow:hidden;margin-top:8px}}
.theme input{{position:absolute;opacity:0;pointer-events:none}}
.theme label{{font:11px "JetBrains Mono",ui-monospace,monospace;padding:3px 9px;color:var(--mut);cursor:pointer}}
.theme input:checked+label{{background:var(--rule);color:var(--ink)}}
.theme input:focus-visible+label{{outline:2px solid var(--acc)}}
h1{{font-size:clamp(34px,5vw,58px);line-height:1.04;letter-spacing:-.035em;font-weight:600;margin:0 0 14px}}
h1 em{{font-style:normal;background:#C8F03C;color:#0E1A2B;padding:0 .12em}}
.lede{{font-size:18px;color:var(--mut);max-width:34em;margin:0 0 26px}}
.sbar{{display:flex;height:14px;border-radius:7px;overflow:hidden;margin:8px 0 12px;background:var(--rule)}}
.sbar a{{flex:1;background:var(--pass)}}.sbar a:hover{{filter:brightness(1.15)}}
.sbar .fail,.k.fail i{{background:var(--fail)}}.sbar .noresult,.k.noresult i{{background:var(--nr)}}
.sbar .untested,.k.untested i{{background:var(--ut)}}.k.pass i{{background:var(--pass)}}
.sbar .norequirement,.k.norequirement i{{background:var(--paper);box-shadow:inset 0 0 0 1px var(--ut)}}
.sbar .norequirement:first-child{{border-radius:7px 0 0 7px}}
.sbar .norequirement:last-child{{border-radius:0 7px 7px 0}}
.legend{{display:flex;flex-wrap:wrap;gap:6px 22px;font-size:13px;color:var(--mut)}}
.legend b{{color:var(--ink);font-size:15px;margin-right:4px}}
.legend i{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}}
.key{{gap:12px 14px;margin:0 0 12px}}.key div{{flex:1 0 120px}}.key dt{{color:var(--ink);white-space:nowrap}}
.key dd{{margin:0;line-height:1.45}}.key+p{{font-size:13px;color:var(--mut);margin:0 0 20px}}
.side{{font-size:12.5px;color:var(--mut);border-left:1px solid var(--rule);padding-left:16px}}
.side p{{margin:0 0 16px}}.side b{{color:var(--ink)}}.side a{{color:var(--acc)}}
h2{{font-size:22px;letter-spacing:-.02em;margin:52px 0 4px;font-weight:600}}
h2+.lbl{{display:block;margin-bottom:18px}}
.gap{{display:grid;grid-template-columns:90px minmax(0,1fr);gap:20px;padding:18px 0;border-top:1px solid var(--rule)}}
.gap .r{{font:600 40px/1 Inter,system-ui,sans-serif;letter-spacing:-.03em;color:var(--acc)}}
.gap h3{{margin:0;font-size:17px}}.gap p{{margin:4px 0 0;color:var(--mut)}}
.gap p.mono{{font-size:13px;color:var(--ink)}}
.s-fail{{color:var(--fail);font-weight:600}}.s-noresult{{color:var(--nr);font-weight:600}}
.s-untested{{color:var(--ut);font-weight:600}}
.table{{overflow-x:auto}}.table:focus-visible{{outline:2px solid var(--acc);outline-offset:4px}}
.tests{{margin-top:6px;font-size:12px;color:var(--mut)}}.tests summary{{cursor:pointer}}
.tests ul{{margin:4px 0 0;padding-left:18px;overflow-wrap:anywhere}}
table{{width:100%;border-collapse:collapse;font-size:13.5px}}
th{{text-align:left;font:500 11px "JetBrains Mono",ui-monospace,monospace;letter-spacing:.04em;color:var(--mut);
  text-transform:uppercase;padding:8px 10px 8px 0;border-bottom:1.5px solid var(--ink)}}
td{{padding:11px 10px 11px 0;border-bottom:1px solid var(--rule);vertical-align:top}}
td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums}}td.id{{white-space:nowrap}}
td small{{display:block;color:var(--mut)}}
tr:target{{background:color-mix(in srgb,var(--acc) 14%,transparent)}}
.point th{{font:600 15px/1.4 Inter,system-ui,sans-serif;letter-spacing:0;color:var(--ink);text-transform:none;
  padding-top:28px;border-bottom:1px solid var(--ink)}}.point small{{display:block;font-weight:400;color:var(--mut)}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:18px 24px}}
.grid b{{font-size:13px}}.grid .sbar{{height:8px;margin:6px 0 4px}}
.cells{{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}}
.cells i{{width:12px;height:12px;border-radius:3px;border:1px solid var(--rule)}}
.cells i.m{{background:var(--ink);border-color:var(--ink)}}.cells i.g{{border:2px solid var(--acc)}}
.hash{{font-size:11px;word-break:break-all;color:var(--mut)}}
footer{{grid-column:1/-1;margin-top:56px;padding-top:16px;border-top:1.5px solid var(--ink);display:flex;
  justify-content:space-between;align-items:center;gap:20px;font-size:12px;color:var(--mut)}}
.powered{{display:inline-flex;align-items:center;gap:8px;color:var(--mut);text-decoration:none;font-size:11.5px;
  white-space:nowrap}}.powered svg{{height:28px;width:auto}}
@media (max-width:860px){{.page{{grid-template-columns:minmax(0,1fr);padding:28px 18px}}
  .top{{flex-direction:column}}.meta{{text-align:left}}.side{{border-left:0;padding-left:0;margin-top:8px}}
  .gap{{grid-template-columns:60px minmax(0,1fr)}}table{{font-size:12px}}
  footer{{flex-direction:column;align-items:flex-start}}}}
@page{{size:A4;margin:14mm}}
@media print{{:root,:root:not(:has(#theme-light:checked)),:root:has(#theme-dark:checked){{{LIGHT}}}
  .page{{padding:0;max-width:none}}.theme{{display:none}}h2,.point{{break-after:avoid}}tr,.gap{{break-inside:avoid}}
  .sbar,.legend i,.cells i{{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
  thead{{display:table-header-group}}.table{{overflow:visible}}
  details::details-content{{content-visibility:visible;height:auto}}}}
"""

THEME_SWITCH = (
    '<div class="theme" role="radiogroup" aria-label="Colour theme">'
    '<input type="radio" name="theme" id="theme-auto" checked><label for="theme-auto">Auto</label>'
    '<input type="radio" name="theme" id="theme-light"><label for="theme-light">Light</label>'
    '<input type="radio" name="theme" id="theme-dark"><label for="theme-dark">Dark</label></div>'
)


def _svg(name: str) -> str:
    """Inline one of the bundled SVG marks, without its fixed size so CSS can size it."""
    text = (ASSETS / name).read_text(encoding="utf-8")
    return text.replace(' width="48" height="48"', "").replace(' width="824" height="240"', "")


def _e(value) -> str:
    if value is None:
        return ""
    return escape(f"{value:g}" if isinstance(value, float) else str(value))


def _cls(status: str) -> str:
    return status.replace(" ", "")


def _crit(q: dict) -> str:
    if not q["metric"]:
        return "linked tests pass (no acceptance criterion)"
    return f"{_e(q['metric'])} {_e(q['comparator'])} {exact(q['threshold'])}"


def _value(q: dict) -> str:
    return rounded(q["value"], q["comparator"], q["threshold"])


def _bar(reqs: list[dict]) -> str:
    """One slice per requirement, grouped by status; each slice links to its table row."""
    rank = {s: i for i, s in enumerate(STATUS_ORDER)}
    slices = "".join(
        f'<a class="{_cls(q["status"])}" href="#req-{_e(q["id"])}" title="{_e(q["id"])}: {_e(q["status"])}, '
        f'risk {_e(q["risk"])}" aria-label="{_e(q["id"])} {_e(q["status"])}"></a>'
        for q in sorted(reqs, key=lambda q: (rank[q["status"]], q["risk"]))
    )
    return f'<div class="sbar">{slices}</div>'


def _tests(tests: list[dict], shown: str = "") -> str:
    """The linked tests by name, folded unless `shown` is " open": a requirement can have hundreds."""
    if not tests:
        return ""
    items = "".join(
        f"<li>{_e(t['name'])} ({_e(t['outcome'])}{', ' + _e(t['note']) if t['note'] else ''})</li>" for t in tests
    )
    summary = f"{len(tests)} linked test{'s' if len(tests) > 1 else ''}"
    summary += " (with a note)" if any(t["note"] for t in tests) else ""
    return f'<details class="tests mono"{shown}><summary>{summary}</summary><ul>{items}</ul></details>'


def _table(name: str, head: list[str], rows: list[str], numeric: frozenset[int] = frozenset()) -> str:
    """A wide table scrolls sideways on a small screen; tabindex lets the keyboard do it too."""
    th = "".join(f"<th{' class=num' if i in numeric else ''}>{h}</th>" for i, h in enumerate(head))
    return (
        f'<div class="table" role="region" aria-label="{name}" tabindex="0"><table>'
        f"<thead><tr>{th}</tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
    )


def _short(pack_title: str) -> str:
    return pack_title.split(",")[0]


def _side(r: dict) -> str:
    parts = []
    d = r["diff"]
    if d:
        lines = [f"<b>{_e(c['id'])}</b> {_e(c['from'])} → {_e(c['to'])}" for c in d["changed"]]
        lines += [f"<b>{_e(c['id'])}</b> criterion {_e(c['from'])} → {_e(c['to'])}" for c in d["criteria"]]
        lines += [f"<b>{_e(c['id'])}</b> {_e(c['field'])} {_e(c['from'])} → {_e(c['to'])}" for c in d["edited"]]
        lines += [f"<b>{_e(i)}</b> new requirement" for i in d["added"]]
        lines += [f"<b>{_e(i)}</b> removed" for i in d["removed"]]
        parts.append(
            f'<p><span class="lbl">Changes since <span class="v">{_e(d["previous_release"])}</span></span><br>'
            + ("<br>".join(lines) or "No changes.")
            + "</p>"
        )
    packs = list(dict.fromkeys((c["pack"], c["pack_status"]) for c in r["clauses"]))
    if packs:
        cov = " · ".join(
            f"{_e(_short(p))} {sum(1 for c in r['clauses'] if c['pack'] == p and c['requirements'])}"
            f"/{sum(1 for c in r['clauses'] if c['pack'] == p)}"
            for p, _ in packs
        )
        status = ", ".join(sorted({_e(st) for _, st in packs}))
        parts.append(
            f'<p><span class="lbl">Clauses mapped</span><br>{cov}<br>Pack status: {status}. '
            "Informative, not legal advice.</p>"
        )
    return "".join(parts)


def _gaps(r: dict) -> str:
    by_id = {q["id"]: q for q in r["requirements"]}
    changed = {c["id"]: c for c in r["diff"]["changed"]} if r["diff"] else {}
    out = []
    for i in r["gaps"]:
        q, was = by_id[i], changed.get(i)
        out.append(
            f'<div class="gap"><div class="r">{_e(q["risk"])}<div class="lbl">risk</div></div><div>'
            f'<h3>{_e(i)} · <span class="s-{_cls(q["status"])}">{_e(q["status"])}</span></h3>'
            f"<p>{_e(q['statement'])}</p><p class=mono>{_crit(q)}"
            + (f" &nbsp; measured <b>{_value(q)}</b>" if q["value"] is not None else "")
            + (f" &nbsp;·&nbsp; was {_e(was['value_from'])} ({_e(was['from'])})" if was else "")
            + f"</p><p>{_e(q['reason'])}"
            + (f". Why this threshold: {_e(q['rationale'])}" if q["rationale"] else "")
            + "</p></div></div>"
        )
    return "".join(out) or "<p>None.</p>"


def _unlinked(names: list[str]) -> str:
    if not names:
        return ""
    items = "".join(f"<li>{_e(name)}</li>" for name in names)
    return (
        "<h2>Failed tests without a requirement</h2>"
        f"<p>{len(names)} failed test(s) are linked to no requirement, so they change no verdict.</p>"
        f'<div class="tests mono"><ul>{items}</ul></div>'
    )


def _components(reqs: list[dict]) -> str:
    comps = list(dict.fromkeys(c for q in reqs for c in q.get("components", [])))
    if not comps:
        return ""
    cells = []
    for c in comps:
        mine = [q for q in reqs if c in q.get("components", [])]
        ok = sum(q["status"] not in GAPS for q in mine)
        cells.append(f'<div><b>{_e(c)}</b>{_bar(mine)}<span class="lbl">{ok} of {len(mine)} pass</span></div>')
    return (
        '<h2>Requirements by component</h2><span class="lbl">One bar per component</span>'
        f'<div class="grid">{"".join(cells)}</div>'
    )


def _clauses(clauses: list[dict]) -> str:
    if not clauses:
        return ""
    groups: dict[tuple[str, str], list[dict]] = {}
    for c in clauses:
        groups.setdefault((_short(c["pack"]), c["ref"].split("(")[0].split(",")[0].strip()), []).append(c)
    cells = []
    for (pack, part), cl in groups.items():
        marks = []
        for c in cl:
            kind = "g" if any(x["status"] in GAPS for x in c["requirements"]) else "m" if c["requirements"] else ""
            mapped = ", ".join(f"{_e(x['id'])} ({_e(x['status'])})" for x in c["requirements"]) or "none mapped"
            marks.append(f'<i class="{kind}" title="{_e(c["ref"])}: {mapped}"></i>')
        cells.append(
            f'<div><span class="lbl">{_e(pack)}</span><br><b>{_e(part)}</b>'
            f'<div class="cells">{"".join(marks)}</div></div>'
        )
    return (
        '<h2>Clause coverage</h2><span class="lbl">One cell per clause · filled = mapped · framed = mapped with a gap'
        " · empty = not mapped · informative mapping, not legal advice</span>"
        f'<div class="grid">{"".join(cells)}</div>'
    )


def _provenance(r: dict) -> str:
    rows = [
        f'<tr><td>{_e(i["role"])}</td><td class="mono">{_e(i["path"])}</td>'
        f'<td class="mono hash">{_e(i["sha256"])}</td></tr>'
        for i in r["inputs"]
    ]
    title = '<h2>Provenance</h2><span class="lbl">SHA-256 of every input</span>'
    return title + _table("Provenance", ["Input", "File", "SHA-256"], rows)


def _page(r: dict, name: str, intro: str, side: str, parts: list[str]) -> str:
    meta = f"{_e(r['generated_at'])} · {_e(r['tool']['name'])} {_e(r['tool']['version'])}"
    meta += f" · commit {_e(r['commit'])}" if r["commit"] else ""
    meta += f" · results from {_e(r['results_generated_at'])}" if r["results_generated_at"] else ""
    return (
        "\n".join(
            [
                "<!DOCTYPE html>",
                '<html lang="en"><head><meta charset="utf-8">',
                '<meta name="viewport" content="width=device-width, initial-scale=1">',
                f"<title>{name}: {_e(r['release'])}</title><style>{CSS}</style></head>",
                '<body><div class="page">',
                f'<div class="top full"><div class="brand">{_svg("snoutfox-symbol.svg")}<b>Snoutfox</b>'
                f'<span class="lbl">{name}</span></div>'
                f'<div class="meta"><div class="lbl">Release {_e(r["release"])}<br>{meta}</div>'
                f"{THEME_SWITCH}</div></div>",
                f"<div>{intro}</div>",
                f'<aside class="side">{side}</aside>',
                '<div class="full">',
                *parts,
                _provenance(r),
                "</div>",
                "<footer><span>Rendered from the report JSON, which is the evidence record. "
                "Clause mappings are informative, not legal advice.</span>"
                '<a class="powered" href="https://www.bugzapper-testing.com/"><span>Snoutfox, powered by</span>'
                f"{_svg('bugzapper-lockup.svg')}</a></footer>",
                "</div></body></html>",
            ]
        )
        + "\n"
    )


def render_html(r: dict) -> str:
    s, reqs, n_gaps = r["summary"], r["requirements"], len(r["gaps"])
    if n_gaps:
        headline = f"<em>{n_gaps} open gap{'s' if n_gaps > 1 else ''}</em> in {len(reqs)} requirements."
        lede = "This release has requirements without passing evidence."
    else:
        headline = f"No open gaps in {len(reqs)} requirements."
        lede = "Every requirement has passing evidence in this run."
    loose = r["unlinked_failed_tests"]
    lede += f" {len(loose)} failed test(s) are linked to no requirement." if loose else ""
    lede += " One slice per requirement; fails sit at the right end of the bar."
    legend = "".join(f'<span class="k {_cls(k)}"><i></i><b>{s[k]}</b>{escape(k)}</span>' for k in STATUS_ORDER)
    rows = [
        f'<tr id="req-{_e(q["id"])}"><td class="mono id">{_e(q["id"])}</td><td>{_e(q["statement"])}'
        + (f"<small>{_e(q['rationale'])}</small>" if q["rationale"] else "")
        + (f"<small>Value from {_e(q['value_source'])}</small>" if q["value_source"] else "")
        + _tests(q["tests"])
        + f'</td><td class="mono">{_crit(q)}</td><td class="num mono">{_value(q)}</td>'
        f'<td class="num">{q["tests_passed"]}/{q["tests_failed"]}/{q["tests_not_run"]}</td>'
        f'<td class="num">{_e(q["risk"])}</td>'
        f'<td class="s-{_cls(q["status"])}">{_e(q["status"])}</td></tr>'
        for q in reqs
    ]
    head = ["ID", "Requirement and reason", "Criterion", "Value", "Tests pass/fail/not run", "Risk", "Status"]
    return _page(
        r,
        "Evidence report",
        f'<h1>{headline}</h1><p class="lede">{lede}</p>{_bar(reqs)}<div class="legend">{legend}</div>',
        _side(r),
        [
            '<h2>Gaps, highest risk first</h2><span class="lbl">Risk = impact × likelihood × change, 1 to 27</span>',
            _gaps(r),
            _unlinked(loose),
            f'<h2>All requirements</h2><span class="lbl">{len(reqs)} rows</span>',
            _table("All requirements", head, rows, frozenset({3, 4, 5})),
            _components(reqs),
            _clauses(r["clauses"]),
        ],
    )


CRA_NOTES = """\
<p><span class="lbl">What it is for</span><br>Annex VII, point 6 of the
<a href="https://eur-lex.europa.eu/eli/reg/2024/2847/oj">Cyber Resilience Act</a> asks for reports of the tests carried
out to verify conformity with the applicable requirements of Annex I. This page helps to find them and doesn't replace
them.</p>
<p><span class="lbl">What it does not say</span><br>A pass is about the requirement and its tests, not about the point.
Which points of Part I (2) apply is for the manufacturer's risk assessment to say (Article 13(3)). For a point that does
not apply, the technical documentation needs a clear justification (Article 13(4)).</p>
<p><span class="lbl">Not on this page</span><br>Requirements that name no point of Annex I: {elsewhere} of {all}. The
full report lists every requirement.</p>
<p>Titles can be short labels from the clause pack instead of the wording of the law. Pack status: {status}.
Informative, not legal advice.</p>"""
CRA_POINTS = {  # the worst first: a point has the first of these that fits
    "fail": "A test failed or a value missed its limit.",
    "no result": "A measured value is missing.",
    "untested": "Nothing was tested or measured for a requirement.",
    "pass": "Every requirement that names the point passes.",
    "no requirement": "No requirement names the point.",
}


def render_cra_index(r: dict) -> str:
    """The tests by point of CRA Annex I, or "" if the report has no such points."""
    # The entry p1.2 only introduces the points (2)(a) to (m), so nothing is missing if no requirement names it
    points = [c for c in r["clauses"] if c["id"].startswith("cra:annex1.")]
    points = [c for c in points if c["requirements"] or c["id"] != "cra:annex1.p1.2"]
    if not points:
        return ""
    by_id = {q["id"]: q for q in r["requirements"]}
    elsewhere = by_id.keys() - {q["id"] for c in points for q in c["requirements"]}
    kinds, bar, rows = [], "", []
    for c in points:
        reqs = [by_id[q["id"]] for q in c["requirements"]]
        kind = next((s for s in CRA_POINTS if s in {q["status"] for q in reqs}), "no requirement")
        kinds.append(kind)
        i, ref, title, said = _e(c["id"]), _e(c["ref"]), _e(c["title"]), CRA_POINTS[kind]
        bar += f'<a class="{_cls(kind)}" href="#{i}" title="{ref}: {said}" aria-label="{ref}: {said}"></a>'
        rows.append(
            f'<tr class="point" id="{i}"><th colspan="5" scope="colgroup">{ref}<small>{title}</small></th></tr>'
        )
        rows += [
            f'<tr><td class="mono id">{_e(q["id"])}</td>'
            f"<td>{_e(q['statement'])}<small>{_e(q['reason'])}</small>{_tests(q['tests'], ' open')}</td>"
            f'<td class="mono">{_crit(q)}</td><td class="num mono">{_value(q)}</td>'
            f'<td class="s-{_cls(q["status"])}">{_e(q["status"])}</td></tr>'
            for q in reqs
        ]
        if not reqs:
            rows.append('<tr><td colspan="5">No requirement names this point.</td></tr>')
    legend = "".join(
        f'<div class="k {_cls(k)}"><dt><i></i><b>{kinds.count(k)}</b>{k}</dt><dd>{said}</dd></div>'
        for k, said in CRA_POINTS.items()
    )
    head = ["ID", "Requirement, reason and tests", "Criterion", "Value", "Status"]
    return _page(
        r,
        "CRA test index",
        '<h1>Tests by point of Annex I</h1><p class="lede">The tests for each point, their results and the gaps.</p>'
        f'<span class="lbl">Test status per point, in the order of the law</span><div class="sbar">{bar}</div>'
        f'<dl class="legend key">{legend}</dl>'
        "<p>If the requirements that name a point differ, the worst status counts.</p>",
        CRA_NOTES.format(elsewhere=len(elsewhere), all=len(by_id), status=_e(points[0]["pack_status"])),
        [
            '<h2>All points</h2><span class="lbl">A requirement that names several points is listed under each of them'
            "</span>",
            _table("All points", head, rows, frozenset({3})),
            _unlinked(r["unlinked_failed_tests"]),
        ],
    )
