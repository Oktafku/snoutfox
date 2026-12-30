"""Evidence report: JSON (machine-readable, input to the next diff), Markdown and HTML (for people)."""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from os.path import commonprefix
from pathlib import Path

from .formats import SHA256, FormatError, Pack, Results, load_json, load_toml
from .htmlreport import render_cra_index, render_html
from .judge import GAPS, Verdict, exact, ranked_gaps, rounded

REPORT_SCHEMA = "evidence-report/1"
REPORT_SCHEMAS = (REPORT_SCHEMA, "evidence-report/0")  # readable as --previous
STATUSES = ("pass", *GAPS)
# GitHub rejects a comment over 65,536 characters. With these two it stays below, even if every character is escaped
COMMENT_ROWS, COMMENT_CELL = 30, 180


def _tool_version() -> str:
    source = Path(__file__).parents[2] / "pyproject.toml"  # there when run from the source tree, as the Action does
    project = load_toml(source).get("project", {}) if source.is_file() else {}
    if project.get("name") == "snoutfox":
        return project["version"]
    try:
        return version("snoutfox")
    except PackageNotFoundError:
        return "unknown"


def build_report(
    verdicts: list[Verdict],
    results: Results | None,
    packs: list[Pack],
    inputs: list[tuple[str, str, Path]],
    previous: dict | None = None,
    release: str | None = None,
    commit: str | None = None,
    unlinked_failures: list[str] | None = None,
) -> dict:
    """`release` and `commit` fill in what the results file doesn't say."""
    report = {
        "schema": REPORT_SCHEMA,
        "tool": {"name": "snoutfox", "version": _tool_version()},
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "release": results.release if results else release or "unversioned",
        "results_generated_at": results.generated_at if results else None,
        "commit": (results.commit if results else None) or commit,
        "inputs": [{"role": role, "path": shown, "sha256": SHA256[p]} for role, shown, p in inputs],
        "summary": {s: sum(v.status == s for v in verdicts) for s in STATUSES},
        "requirements": [
            {
                "id": v.requirement.id,
                "statement": v.requirement.statement,
                "status": v.status,
                "value": v.value,
                "value_source": v.source,
                "metric": v.requirement.metric,
                "comparator": v.requirement.comparator,
                "threshold": v.requirement.threshold,
                "rationale": v.requirement.rationale,
                "impact": v.requirement.impact,
                "likelihood": v.requirement.likelihood,
                "change": v.requirement.change,
                "risk": v.requirement.risk,
                "clauses": list(v.requirement.clauses),
                "components": list(v.requirement.components),
                "tests_passed": v.tests_passed,
                "tests_failed": len(v.failed_tests),
                "tests_not_run": v.tests_not_run,
                "failed_tests": list(v.failed_tests),
                "tests": [{"name": t.name, "outcome": t.outcome, "note": t.note} for t in v.tests],
                "reason": v.reason,
            }
            for v in verdicts
        ],
        "gaps": [v.requirement.id for v in ranked_gaps(verdicts)],
        "unlinked_failed_tests": unlinked_failures or [],
        "clauses": [
            {
                "id": f"{p.id}:{c.id}",
                "ref": c.ref,
                "title": c.title,
                "pack": p.title,
                "pack_status": p.status,
                "requirements": [
                    {"id": v.requirement.id, "status": v.status}
                    for v in verdicts
                    if f"{p.id}:{c.id}" in v.requirement.clauses
                ],
            }
            for p in packs
            for c in p.clauses
        ],
    }
    report["diff"] = diff(previous, report) if previous else None
    return report


def _comparable(q) -> bool:
    """Whether a requirement from an earlier report has what `diff` reads."""
    if not isinstance(q, dict) or not isinstance(q.get("id"), str) or not {"status", "value"} <= q.keys():
        return False
    return not q.get("metric") or {"comparator", "threshold"} <= q.keys()


def load_previous(path: str | Path) -> dict:
    path = Path(path)
    data = load_json(path)
    if not isinstance(data, dict) or data.get("schema") not in REPORT_SCHEMAS:
        raise FormatError(path, [f"not an {REPORT_SCHEMA!r} report"])
    reqs = data.get("requirements")
    if not isinstance(reqs, list) or not all(_comparable(q) for q in reqs):
        raise FormatError(path, ["requirements are missing or incomplete"])
    return data


# What a requirement asks for, next to its criterion: report key -> name in the outputs.
EDITABLE = {
    "statement": "statement",
    "rationale": "reason",
    "risk": "risk",
    "clauses": "clauses",
    "components": "component",
}
# The factors of the risk score. If the score changed, that says it already
FACTORS = {"impact": "impact", "likelihood": "likelihood", "change": "change score"}


def _text(value) -> str:
    return "; ".join(map(str, value)) if isinstance(value, list) else _fmt(value)


def diff(previous: dict, current: dict) -> dict:
    before = {r["id"]: r for r in previous["requirements"]}
    after = {r["id"]: r for r in current["requirements"]}
    return {
        "previous_release": previous.get("release"),
        "previous_generated_at": previous.get("generated_at"),
        "previous_commit": previous.get("commit"),
        "changed": [
            {
                "id": i,
                "from": before[i]["status"],
                "to": after[i]["status"],
                "value_from": before[i]["value"],
                "value_to": after[i]["value"],
            }
            for i in after
            if i in before and before[i]["status"] != after[i]["status"]
        ],
        "criteria": [
            {"id": i, "from": _criterion(before[i]), "to": _criterion(after[i])}
            for i in after
            if i in before and _criterion(before[i]) != _criterion(after[i])
        ],
        "edited": [
            {"id": i, "field": name, "from": _text(before[i][key]), "to": _text(after[i][key])}
            for i in after
            if i in before
            for key, name in (EDITABLE | (FACTORS if before[i].get("risk") == after[i].get("risk") else {})).items()
            if key in before[i] and key in after[i] and before[i][key] != after[i][key]
        ],
        "added": [i for i in after if i not in before],
        "removed": [i for i in before if i not in after],
    }


def requirement_changes(d: dict) -> dict[str, list[str]]:
    """Existing requirements that ask for something else now, or are gone: ID -> what changed. For a person to check."""
    out: dict[str, list[str]] = {c["id"]: ["criterion changed"] for c in d["criteria"]}
    for c in d["edited"]:
        out.setdefault(c["id"], []).append(f"{c['field']} changed")
    return out | {i: ["removed"] for i in d["removed"]}


def _fmt(value) -> str:
    return "" if value is None else f"{value:g}" if isinstance(value, float) else str(value)


# What GitHub would read as markup: punctuation, web addresses, and `_` unless it stands inside a word.
_MARKUP = re.compile(
    r"[\\`*\[~|]|(?<=:)//|(?<=www)\.|(?<![^\W_])_|_(?![^\W_])|^(?:#{1,6}|[+-])(?=\s|$)|^>", re.IGNORECASE
)


def _cell(value) -> str:
    """Text from an input file, on one line and shown as written: no links, images, HTML or mentions."""
    text = _MARKUP.sub(r"\\\g<0>", " ".join(_fmt(value).splitlines()).strip())
    text = re.sub(r"^(\d{1,9})([.)])(?=\s|$)", r"\1\\\2", text)  # `1.` starts a list
    text = re.sub(r"&(?=#?\w+;)", "&amp;", text)
    text = re.sub(r"<(?=[A-Za-z/!?])", "&lt;", text)
    return re.sub(r"(?<!\w)@(?=\w)", "@\u200b", text)  # a zero-width space keeps @name from notifying anyone


def _code(value) -> str:
    return "`" + " ".join(str(value).splitlines()).replace("`", "'") + "`"


def _criterion(q: dict) -> str:
    if not q.get("metric"):
        return "linked tests pass (no acceptance criterion)"
    return f"{q['metric']} {q['comparator']} {exact(q['threshold'])}"


def _list(title: str, items: list[str]) -> list[str]:
    """Long lists are cut: GitHub limits a comment and a summary."""
    if not items:
        return []
    lines = ["", title, "", *(f"- {item}" for item in items[:COMMENT_ROWS])]
    if len(items) > COMMENT_ROWS:
        lines.append(f"- {len(items) - COMMENT_ROWS} more in the JSON and HTML reports")
    return lines


def _unlinked(r: dict) -> list[str]:
    """Failed tests that no requirement names."""
    names = r["unlinked_failed_tests"]
    title = f"{len(names)} failed test(s) are linked to no requirement, so they change no verdict:"
    return _list(title, [_code(name[:200]) for name in names])


def _notes(reqs: list[dict]) -> list[str]:
    """What makes the result of a linked test weaker than it looks."""
    noted = [(q["id"], t) for q in reqs for t in q["tests"] if t["note"]]
    said = {"passed": "passed", "failed": "failed", "skipped": "not run"}
    items = [f"{_cell(i)}: {_code(t['name'][:200])} ({said[t['outcome']]}): {_cell(t['note'][:200])}" for i, t in noted]
    return _list("Notes on linked tests:", items)


def render_markdown(r: dict) -> str:
    s = r["summary"]
    lines = [
        f"# Evidence report: {_cell(r['release'])}",
        "",
        f"Generated {r['generated_at']} by {r['tool']['name']} {r['tool']['version']}"
        + (f" · commit {_code(r['commit'])}" if r["commit"] else "")
        + (f" · results from {_cell(r['results_generated_at'])}" if r["results_generated_at"] else ""),
        "",
        f"**{s['pass']} pass · {s['fail']} fail · {s['no result']} no result · {s['untested']} untested**",
        "",
    ]
    by_id = {q["id"]: q for q in r["requirements"]}
    lines += ["## Gaps, highest risk first", ""]
    if r["gaps"]:
        lines += ["| Risk | Status | Requirement | Why |", "|---:|---|---|---|"]
        lines += [
            f"| {by_id[i]['risk']} | {by_id[i]['status']} | {_cell(i)} | {_cell(by_id[i]['reason'])} |"
            for i in r["gaps"]
        ]
    else:
        lines.append("None.")
    lines += _unlinked(r)
    if r["diff"]:
        d = r["diff"]
        lines += ["", f"## Changes since {_cell(d['previous_release'])}", ""]
        if not (d["changed"] or d["criteria"] or d["edited"] or d["added"] or d["removed"]):
            lines.append("No changes.")
        lines += [f"- {_cell(c['id'])}: {_cell(c['from'])} → {c['to']}" for c in d["changed"]]
        lines += [f"- {_cell(c['id'])}: criterion {_cell(c['from'])} → {_cell(c['to'])}" for c in d["criteria"]]
        lines += [f"- {_cell(c['id'])}: {c['field']} {_cell(c['from'])} → {_cell(c['to'])}" for c in d["edited"]]
        lines += [f"- {_cell(i)}: new requirement" for i in d["added"]]
        lines += [f"- {_cell(i)}: removed" for i in d["removed"]]
    lines += [
        "",
        "## All requirements",
        "",
        "| Requirement | Statement | Criterion | Reason for threshold | Value | Tests (pass/fail/not run) "
        "| Risk | Status |",
        "|---|---|---|---|---:|---|---:|---|",
    ]
    for q in r["requirements"]:
        noted = " (with a note)" if any(t["note"] for t in q["tests"]) else ""
        value = rounded(q["value"], q["comparator"], q["threshold"])
        value += f" ({_cell(q['value_source'])})" if q["value_source"] else ""
        lines.append(
            f"| {_cell(q['id'])} | {_cell(q['statement'])} | {_cell(_criterion(q))} | {_cell(q['rationale'])} "
            f"| {value} | {q['tests_passed']}/{q['tests_failed']}/{q['tests_not_run']}{noted} "
            f"| {q['risk']} | {q['status']} |"
        )
    lines += _notes(r["requirements"])
    lines += _components(r["requirements"])
    if r["clauses"]:
        lines += [
            "",
            "## Clause coverage",
            "",
            "Informative mapping, not legal advice. Titles can be short labels from the clause pack instead of the "
            "wording of the law. A pass is about the requirement and its tests, not about the clause.",
            "",
            "| Clause | Title | Requirements | Gaps |",
            "|---|---|---|---|",
        ]
        for c in r["clauses"]:
            reqs = ", ".join(f"{q['id']} ({q['status']})" for q in c["requirements"]) or "none mapped"
            gaps = sum(q["status"] in GAPS for q in c["requirements"])
            lines.append(f"| {_cell(c['ref'])} | {_cell(c['title'])} | {_cell(reqs)} | {gaps} |")
    lines += ["", "## Provenance", "", "| Input | File | SHA-256 |", "|---|---|---|"]
    lines += [f"| {i['role']} | {_cell(i['path'])} | `{i['sha256']}` |" for i in r["inputs"]]
    return "\n".join(lines) + "\n"


def _cut(text: str) -> str:
    half = COMMENT_CELL // 2
    return text if len(text) <= COMMENT_CELL else f"{text[:half]} … {text[-half:]}"


def _differing(old: str, new: str) -> tuple[str, str]:
    """Two texts to compare. Long ones lose the start and end that they share, so the first and last change show."""
    if max(len(old), len(new)) <= COMMENT_CELL:
        return old, new
    start = len(commonprefix([old, new]))
    end = min(len(commonprefix([old[::-1], new[::-1]])), len(old) - start, len(new) - start)
    start, end = max(0, start - 40), max(0, end - 40)  # some of it, to find the place
    old, new = ("…" * (start > 0) + text[start : len(text) - end] + "…" * (end > 0) for text in (old, new))
    return old, new


def render_comment(r: dict) -> str:
    """Short Markdown for a pull request comment: what changed since the previous report, worst first."""
    s, d = r["summary"], r["diff"]
    n = len(r["gaps"])
    title = f"### Snoutfox: {n or 'no'} open {'gap' if n == 1 else 'gaps'}"
    touched = len(requirement_changes(d)) if d else 0
    if touched:
        title += f", {touched} {'requirement' if touched == 1 else 'requirements'} changed or removed"
    lines = [
        title,
        "",
        f"{s['pass']} pass · {s['fail']} fail · {s['no result']} no result · {s['untested']} untested",
        *_unlinked(r),
        "",
    ]
    if not d:
        return "\n".join([*lines, "No earlier report to compare with yet."]) + "\n"
    by_id = {q["id"]: q for q in r["requirements"]}
    risk = {i: -q["risk"] for i, q in by_id.items()}
    rows = []  # (sort key, what, requirement, before, now, why)
    for c in d["changed"]:
        rank, what = (0, "Worse") if c["from"] == "pass" else (5, "Better") if c["to"] == "pass" else (3, "Changed")
        rows.append(((rank, risk[c["id"]]), what, c["id"], c["from"], c["to"], by_id[c["id"]]["reason"]))
    for c in d["criteria"]:
        why = by_id[c["id"]]["rationale"] or ""
        rows.append(((1, risk[c["id"]]), "Criterion changed", c["id"], c["from"], c["to"], why))
    for c in d["edited"]:
        rows.append(((1, risk[c["id"]]), f"{c['field'].capitalize()} changed", c["id"], c["from"], c["to"], ""))
    rows += [((2, 0), "Removed", i, "", "", "") for i in d["removed"]]
    for i in d["added"]:
        q = by_id[i]
        rows.append(((6 if q["status"] == "pass" else 4, risk[i]), "New", i, "", q["status"], q["reason"]))
    rows.sort(key=lambda row: row[0])
    commit = f", commit {_code(str(d['previous_commit'])[:12])}" if d["previous_commit"] else ""
    lines.append(
        f"Compared with the report for {_code(_cut(str(d['previous_release'])))}{commit} "
        f"({_cell(d['previous_generated_at'])}):"
    )
    lines.append("")
    if rows:
        lines += ["| Change | Requirement | Before | Now | Why |", "|---|---|---|---|---|"]
        for _, *row in rows[:COMMENT_ROWS]:
            what, i, old, new, why = map(_fmt, row)
            lines.append("| " + " | ".join(_cell(_cut(x)) for x in (what, i, *_differing(old, new), why)) + " |")
        if len(rows) > COMMENT_ROWS:
            lines += ["", f"{len(rows) - COMMENT_ROWS} more in the full report."]
    else:
        lines.append("No requirement changed.")
    return "\n".join(lines) + "\n"


def _mermaid(text: str) -> str:
    """A diagram label shown as written: Mermaid renders HTML, links and Markdown in labels, but not character codes."""
    return re.sub(r"[^\w .-]", lambda m: f"#{ord(m[0])};", " ".join(text.splitlines()))


def _components(reqs: list[dict]) -> list[str]:
    """Requirements grouped by component: a Mermaid diagram (GitHub renders it) plus the same data as a table."""
    comps = list(dict.fromkeys(c for q in reqs for c in q.get("components", [])))
    if not comps:
        return []
    lines = ["", "## Requirements by component", "", "```mermaid", "flowchart TB"]
    # One box per component, its requirements inside: no crossing lines. Mermaid lays out unlinked
    # subgraphs right to left, so emit them reversed to read in table order.
    for i, c in reversed(list(enumerate(comps))):
        lines.append(f'  subgraph c{i}["{_mermaid(c)}"]')
        mine = [q for q in reqs if c in q.get("components", [])]
        lines += [
            f'    c{i}r{j}("{_mermaid(q["id"])}"):::{"pass" if q["status"] == "pass" else "gap"}'
            for j, q in enumerate(mine)
        ]
        lines += ["  end", f"  style c{i} fill:#f7f9fc,stroke:#0e1a2b"]
    lines += [
        "  classDef pass fill:#e6f4ea,stroke:#1e7e34",
        "  classDef gap fill:#fde8e8,stroke:#c62828",
        "```",
        "",
        "| Component | Requirements | Gaps |",
        "|---|---|---|",
    ]
    for c in comps:
        mine = [q for q in reqs if c in q.get("components", [])]
        listed = ", ".join(f"{q['id']} ({q['status']})" for q in mine)
        lines.append(f"| {_cell(c)} | {_cell(listed)} | {sum(q['status'] in GAPS for q in mine)} |")
    return lines


def link_in_checkout(name: str) -> Path | None:
    """A link on the way to this path that lies in a Git checkout or below the current folder, or None.

    Someone else's branch can bring one, and text from the branch would then go to a place that the branch chooses."""
    here = Path.cwd()
    path = here / name
    at, rest, links = Path(path.anchor), [*path.parts[1:]], 0
    while rest and links < 40:  # as Linux does: more links than that are a loop
        step = rest.pop(0)
        at = at.parent if step == ".." else at / step
        if at.is_symlink():
            folder = Path(os.path.realpath(at.parent))
            if any(os.path.exists(p / ".git") or p == here != p.parent for p in (folder, *folder.parents)):
                return at
            target = at.parent / os.readlink(at)  # where it leads can go through a link of the branch
            at, rest, links = Path(target.anchor), [*target.parts[1:], *rest], links + 1
    return None


def pages(report: dict) -> dict[str, str]:
    """The files for people: what each one's name ends in, and its text, or "" if the report has no such page."""
    return {".md": render_markdown(report), ".html": render_html(report), ".cra.html": render_cra_index(report)}


def write_report(report: dict, out_dir: str | Path) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stem = "evidence-" + (re.sub(r"[^A-Za-z0-9._-]+", "_", report["release"]) or "unversioned")[:100]
    texts = {f"{stem}.json": json.dumps(report, indent=2) + "\n"}
    texts |= {stem + end: text for end, text in pages(report).items()}
    # Written next to the last report, then moved over it: a full disk leaves no mix of two reports, and a link is
    # replaced, not followed. Not in a folder from `tempfile`: on Windows, its files stay closed to other users
    new = out / f".snoutfox-{secrets.token_hex(4)}"
    new.mkdir()
    try:
        for name, text in texts.items():
            (new / name).write_text(text, encoding="utf-8")
        for name, text in texts.items():
            if text:
                (new / name).replace(out / name)
            else:  # a page that this report doesn't have, but an earlier one could have left
                (out / name).unlink(missing_ok=True)
    finally:
        shutil.rmtree(new, ignore_errors=True)
    return [out / name for name, text in texts.items() if text]
