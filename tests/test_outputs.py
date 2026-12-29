"""What people read, word for word: one made-up example that has every kind of row, and one that has none of them."""

import json
import re
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path

import pytest

from snoutfox.cli import main

FILES = {
    "r.csv": """\
id,statement,metric,comparator,threshold,rationale,impact,likelihood,change,clauses,component
REQ-1,Opens in time,open_ms,<=,100,Loop period,3,2,1,law:1;law:2,Door
REQ-2,Rejects a replay,,,,,3,3,3,,Radio
REQ-3,Keeps a log,log_days,>=,30,Faults show up late,1,1,1,,
REQ-4,Shows a warning,,,,,1,2,1,,
REQ-5,Starts again,,,,,2,2,2,law:2;law:3,Radio
REQ-6,Fits,size_kb,<,64,Flash size,1,1,1,std:1,
""",
    "res.json": """{"schema": "evidence-results/1", "release": "2.0", "generated_at": "2026-12-28T10:00:00Z",
 "commit": "abc1234", "results": [
  {"requirement": "REQ-1", "metric": "open_ms", "value": 130, "source": "bench.py"},
  {"requirement": "REQ-6", "metric": "size_kb", "value": 63.5}]}
""",
    "j.xml": """<testsuite>
  <testcase classname="t" name="REQ-1 opens"><flakyFailure/></testcase>
  <testcase classname="t" name="REQ-2 new key"><failure/></testcase>
  <testcase classname="t" name="REQ-2 old key"><skipped type="pytest.xfail"/></testcase>
  <testcase classname="t" name="REQ-2 no key"/>
  <testcase classname="t" name="REQ-4 shows" status="blocked"/>
  <testcase classname="t" name="REQ-5 cold"><flakyFailure/></testcase>
  <testcase classname="t" name="REQ-5 warm"><skipped/></testcase>
  <testcase classname="t" name="other"><system-out>not ok 1 x</system-out></testcase>
</testsuite>
""",
    "law.toml": """
schema = "evidence-pack/1"
id = "law"
title = "Law on doors, 2026"
status = "draft"
source = "https://example.com/law"
clauses = [
  { id = "1", ref = "Article 1(1)", title = "Opening" },
  { id = "2", ref = "Article 1 (2)", title = "Starting" },
  { id = "3", ref = "Annex I, point 3", title = "Keys", text = "(a) Keys are\\n   changed." },
  { id = "4", ref = "Annex I, point 4", title = "Logs" },
]
""",
    "std.toml": """
schema = "evidence-pack/1"
id = "std"
title = "Standard"
status = "agreed"
source = "https://example.com/std"
clauses = [{ id = "1", ref = "Clause 1", title = "Scope" }]
""",
    "old.json": """{"schema": "evidence-report/1", "release": "1.0", "generated_at": "2026-12-01T08:00:00Z",
 "commit": "0123456789abcdef", "requirements": [
  {"id": "REQ-0", "status": "pass", "value": null},
  {"id": "REQ-1", "status": "pass", "value": 84.0, "metric": "open_ms", "comparator": "<=", "threshold": 100},
  {"id": "REQ-2", "status": "untested", "value": null},
  {"id": "REQ-3", "status": "no result", "value": null, "metric": "log_days", "comparator": ">=", "threshold": 90},
  {"id": "REQ-5", "status": "pass", "value": null, "statement": "Starts again at once"},
  {"id": "REQ-6", "status": "pass", "value": 63.0, "metric": "size_kb", "comparator": "<", "threshold": 64}]}
""",
    "clean.csv": "id,statement,impact,likelihood,change\nREQ-1,Works,1,1,1\n",
    "clean.xml": '<testsuite><testcase classname="t" name="REQ-1"/></testsuite>',
}
INPUTS = "--requirements r.csv --results res.json --junit j.xml --pack law.toml --pack std.toml".split()
CLEAN = "--requirements clean.csv --junit clean.xml".split()


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, text in FILES.items():
        Path(name).write_text(text, encoding="utf-8")


def read(name: str) -> str:
    return Path(name).read_text(encoding="utf-8")


def reports(code: int, *args: str) -> tuple[dict, str, list[str], str]:
    """Run `check` and return the JSON, the Markdown, the words of the HTML page and the pull request comment."""
    assert main(["check", *args, "--report-dir", ".", "--pr-comment", "c.md"]) == code
    (path,) = Path().glob("evidence-*.json")
    report = json.loads(read(path))
    assert read(path) == json.dumps(report, indent=2) + "\n"  # a person can read this one, too
    return report, read(path.with_suffix(".md")), Page(read(path.with_suffix(".html"))).words, read("c.md")


class Page(HTMLParser):
    """The words that a page shows. Each tag has to be closed, in the right order."""

    def __init__(self, html: str):
        super().__init__()
        self.open, self.words = [], []
        self.feed(html)
        assert html.startswith("<!DOCTYPE html>\n<html lang=") and html.endswith("</html>\n") and self.open == []

    def handle_starttag(self, tag, attrs):
        if tag not in ("meta", "br", "input"):
            self.open.append(tag)

    def handle_endtag(self, tag):
        assert self.open.pop() == tag

    def handle_data(self, data):
        if not {"head", "svg"} & {*self.open}:
            self.words += data.split()


def test_terminal(capsys):
    main(["check", *INPUTS, "--previous", "old.json", "--report-dir", "."])
    expected = """\
wrote evidence-2.0.json
wrote evidence-2.0.md
wrote evidence-2.0.html
2 pass, 2 fail, 1 no result, 1 untested

Gaps, highest risk first:
  27  fail       REQ-2: 2 of 3 linked test(s) failed
      failed test: t::REQ-2 new key
      failed test: t::REQ-2 old key: it is marked as known to fail
   6  fail       REQ-1: 130 is not <= 100
      passed test: t::REQ-1 opens: it passed only after 1 failed run(s)
   2  untested   REQ-4: no metric, and its 1 linked test(s) count as not run
      not run: t::REQ-4 shows: the result file says 'blocked'
   1  no result  REQ-3: no measured value in this run

Passed, with a note, for a person to look at:
  REQ-5: t::REQ-5 cold: it passed only after 1 failed run(s)
  REQ-5: 1 linked test(s) count as not run

1 failed test(s) are linked to no requirement, so they change no verdict:
  t::other: 1 of 1 checks inside it failed (not ok)

Requirements changed or removed since the previous report, for a person to check:
  REQ-3: criterion changed
  REQ-5: statement changed
  REQ-0: removed
"""
    assert capsys.readouterr().out == expected


def test_json():
    report, _, _, _ = reports(1, *INPUTS, "--previous", "old.json")
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", report.pop("generated_at"))
    assert re.fullmatch(r"\d+\.\d+\.\d+\w*", report["tool"].pop("version"))
    measured, unmeasured = (report["requirements"].pop(i) for i in (0, 2))
    assert measured == {
        "id": "REQ-1",
        "statement": "Opens in time",
        "status": "fail",
        "value": 130.0,
        "value_source": "bench.py",
        "metric": "open_ms",
        "comparator": "<=",
        "threshold": 100.0,
        "rationale": "Loop period",
        "impact": 3,
        "likelihood": 2,
        "change": 1,
        "risk": 6,
        "clauses": ["law:1", "law:2"],
        "components": ["Door"],
        "tests_passed": 1,
        "tests_failed": 0,
        "tests_not_run": 0,
        "failed_tests": [],
        "tests": [
            {"name": "t::REQ-1 opens", "outcome": "passed", "note": "it passed only after 1 failed run(s)"},
        ],
        "reason": "130 is not <= 100",
    }
    assert unmeasured == {
        "id": "REQ-4",
        "statement": "Shows a warning",
        "status": "untested",
        "value": None,
        "value_source": None,
        "metric": None,
        "comparator": None,
        "threshold": None,
        "rationale": "",
        "impact": 1,
        "likelihood": 2,
        "change": 1,
        "risk": 2,
        "clauses": [],
        "components": [],
        "tests_passed": 0,
        "tests_failed": 0,
        "tests_not_run": 1,
        "failed_tests": [],
        "tests": [{"name": "t::REQ-4 shows", "outcome": "skipped", "note": "the result file says 'blocked'"}],
        "reason": "no metric, and its 1 linked test(s) count as not run",
    }
    rest = report.pop("requirements")
    assert [(q["id"], q["status"], q["tests_passed"], q["tests_not_run"], q["failed_tests"]) for q in rest] == [
        ("REQ-2", "fail", 1, 0, ["t::REQ-2 new key", "t::REQ-2 old key"]),
        ("REQ-3", "no result", 0, 0, []),
        ("REQ-5", "pass", 1, 1, []),
        ("REQ-6", "pass", 0, 0, []),
    ]
    opening, start, keys, logs, scope = report.pop("clauses")
    assert start == {
        "id": "law:2",
        "ref": "Article 1 (2)",
        "title": "Starting",
        "pack": "Law on doors, 2026",
        "pack_status": "draft",
        "requirements": [{"id": "REQ-1", "status": "fail"}, {"id": "REQ-5", "status": "pass"}],
    }
    assert [c["id"] for c in (opening, keys, logs, scope)] == ["law:1", "law:3", "law:4", "std:1"]
    named = {"requirements": "r.csv", "results": "res.json", "junit": "j.xml", "pack": "law.toml"}
    given = [*named.items(), ("pack", "std.toml")]
    assert report == {
        "schema": "evidence-report/1",
        "tool": {"name": "snoutfox"},
        "release": "2.0",
        "results_generated_at": "2026-12-28T10:00:00Z",
        "commit": "abc1234",
        "inputs": [
            {"role": role, "path": name, "sha256": sha256(Path(name).read_bytes()).hexdigest()} for role, name in given
        ],
        "summary": {"pass": 2, "fail": 2, "no result": 1, "untested": 1},
        "gaps": ["REQ-2", "REQ-1", "REQ-4", "REQ-3"],
        "unlinked_failed_tests": ["t::other"],
        "diff": {
            "previous_release": "1.0",
            "previous_generated_at": "2026-12-01T08:00:00Z",
            "previous_commit": "0123456789abcdef",
            "changed": [
                {"id": "REQ-1", "from": "pass", "to": "fail", "value_from": 84.0, "value_to": 130.0},
                {"id": "REQ-2", "from": "untested", "to": "fail", "value_from": None, "value_to": None},
            ],
            "criteria": [{"id": "REQ-3", "from": "log_days >= 90", "to": "log_days >= 30"}],
            "edited": [
                {"id": "REQ-5", "field": "statement", "from": "Starts again at once", "to": "Starts again"},
            ],
            "added": ["REQ-4"],
            "removed": ["REQ-0"],
        },
    }


def test_markdown():
    report, markdown, _, _ = reports(1, *INPUTS, "--previous", "old.json")
    now, version = report["generated_at"], report["tool"]["version"]
    sha = {name: sha256(Path(name).read_bytes()).hexdigest() for name in FILES}
    expected = f"""\
# Evidence report: 2.0

Generated {now} by snoutfox {version} · commit `abc1234` · results from 2026-12-28T10:00:00Z

**2 pass · 2 fail · 1 no result · 1 untested**

## Gaps, highest risk first

| Risk | Status | Requirement | Why |
|---:|---|---|---|
| 27 | fail | REQ-2 | 2 of 3 linked test(s) failed |
| 6 | fail | REQ-1 | 130 is not <= 100 |
| 2 | untested | REQ-4 | no metric, and its 1 linked test(s) count as not run |
| 1 | no result | REQ-3 | no measured value in this run |

1 failed test(s) are linked to no requirement, so they change no verdict:

- `t::other`

## Changes since 1.0

- REQ-1: pass → fail
- REQ-2: untested → fail
- REQ-3: criterion log_days >= 90 → log_days >= 30
- REQ-5: statement Starts again at once → Starts again
- REQ-4: new requirement
- REQ-0: removed

## All requirements

| Requirement | Statement | Criterion | Reason for threshold | Value | Tests (pass/fail/not run) | Risk | Status |
|---|---|---|---|---:|---|---:|---|
| REQ-1 | Opens in time | open_ms <= 100 | Loop period | 130 (bench.py) | 1/0/0 (with a note) | 6 | fail |
| REQ-2 | Rejects a replay | linked tests pass (no acceptance criterion) |  |  | 1/2/0 (with a note) | 27 | fail |
| REQ-3 | Keeps a log | log_days >= 30 | Faults show up late |  | 0/0/0 | 1 | no result |
| REQ-4 | Shows a warning | linked tests pass (no acceptance criterion) |  |  | 0/0/1 (with a note) | 2 | untested |
| REQ-5 | Starts again | linked tests pass (no acceptance criterion) |  |  | 1/0/1 (with a note) | 8 | pass |
| REQ-6 | Fits | size_kb < 64 | Flash size | 63.5 | 0/0/0 | 1 | pass |

Notes on linked tests:

- REQ-1: `t::REQ-1 opens` (passed): it passed only after 1 failed run(s)
- REQ-2: `t::REQ-2 old key` (failed): it is marked as known to fail
- REQ-4: `t::REQ-4 shows` (not run): the result file says 'blocked'
- REQ-5: `t::REQ-5 cold` (passed): it passed only after 1 failed run(s)

## Requirements by component

```mermaid
flowchart TB
  subgraph c1["Radio"]
    c1r0("REQ-2"):::gap
    c1r1("REQ-5"):::pass
  end
  style c1 fill:#f7f9fc,stroke:#0e1a2b
  subgraph c0["Door"]
    c0r0("REQ-1"):::gap
  end
  style c0 fill:#f7f9fc,stroke:#0e1a2b
  classDef pass fill:#e6f4ea,stroke:#1e7e34
  classDef gap fill:#fde8e8,stroke:#c62828
```

| Component | Requirements | Gaps |
|---|---|---|
| Door | REQ-1 (fail) | 1 |
| Radio | REQ-2 (fail), REQ-5 (pass) | 1 |

## Clause coverage

Informative mapping, not legal advice. Titles can be short labels from the clause pack instead of the wording of the \
law. A pass is about the requirement and its tests, not about the clause.

| Clause | Title | Requirements | Gaps |
|---|---|---|---|
| Article 1(1) | Opening | REQ-1 (fail) | 1 |
| Article 1 (2) | Starting | REQ-1 (fail), REQ-5 (pass) | 1 |
| Annex I, point 3 | Keys | REQ-5 (pass) | 0 |
| Annex I, point 4 | Logs | none mapped | 0 |
| Clause 1 | Scope | REQ-6 (pass) | 0 |

## Provenance

| Input | File | SHA-256 |
|---|---|---|
| requirements | r.csv | `{sha["r.csv"]}` |
| results | res.json | `{sha["res.json"]}` |
| junit | j.xml | `{sha["j.xml"]}` |
| pack | law.toml | `{sha["law.toml"]}` |
| pack | std.toml | `{sha["std.toml"]}` |
"""
    assert markdown == expected


def test_pull_request_comment():
    _, _, _, comment = reports(1, *INPUTS, "--previous", "old.json")
    expected = """\
### Snoutfox: 4 open gaps, 3 requirements changed or removed

2 pass · 2 fail · 1 no result · 1 untested

1 failed test(s) are linked to no requirement, so they change no verdict:

- `t::other`

Compared with the report for `1.0`, commit `0123456789ab` (2026-12-01T08:00:00Z):

| Change | Requirement | Before | Now | Why |
|---|---|---|---|---|
| Worse | REQ-1 | pass | fail | 130 is not <= 100 |
| Statement changed | REQ-5 | Starts again at once | Starts again |  |
| Criterion changed | REQ-3 | log_days >= 90 | log_days >= 30 | Faults show up late |
| Removed | REQ-0 |  |  |  |
| Changed | REQ-2 | untested | fail | 2 of 3 linked test(s) failed |
| New | REQ-4 |  | untested | no metric, and its 1 linked test(s) count as not run |
"""
    assert comment == expected


def test_html():
    report, _, words, _ = reports(1, *INPUTS, "--previous", "old.json")
    sha = {name: sha256(Path(name).read_bytes()).hexdigest() for name in FILES}
    assert (
        words
        == f"""
        Snoutfox Evidence report
        Release 2.0 {report["generated_at"]} · snoutfox {report["tool"]["version"]} · commit abc1234
        · results from 2026-12-28T10:00:00Z Auto Light Dark

        4 open gaps in 6 requirements.
        This release has requirements without passing evidence. 1 failed test(s) are linked to no requirement.
        One slice per requirement; fails sit at the right end of the bar.
        2 pass 1 untested 1 no result 2 fail

        Changes since 1.0
        REQ-1 pass → fail
        REQ-2 untested → fail
        REQ-3 criterion log_days >= 90 → log_days >= 30
        REQ-5 statement Starts again at once → Starts again
        REQ-4 new requirement
        REQ-0 removed
        Clauses mapped Law on doors 3/4 · Standard 1/1 Pack status: agreed, draft. Informative, not legal advice.

        Gaps, highest risk first Risk = impact × likelihood × change, 1 to 27
        27 risk REQ-2 · fail Rejects a replay
        linked tests pass (no acceptance criterion) · was (untested) 2 of 3 linked test(s) failed
        6 risk REQ-1 · fail Opens in time
        open_ms <= 100 measured 130 · was 84 (pass) 130 is not <= 100. Why this threshold: Loop period
        2 risk REQ-4 · untested Shows a warning
        linked tests pass (no acceptance criterion) no metric, and its 1 linked test(s) count as not run
        1 risk REQ-3 · no result Keeps a log
        log_days >= 30 no measured value in this run. Why this threshold: Faults show up late

        Failed tests without a requirement
        1 failed test(s) are linked to no requirement, so they change no verdict. t::other

        All requirements 6 rows
        ID Requirement and reason Criterion Value Tests pass/fail/not run Risk Status
        REQ-1 Opens in time Loop period Value from bench.py
        1 linked test (with a note) t::REQ-1 opens (passed, it passed only after 1 failed run(s))
        open_ms <= 100 130 1/0/0 6 fail
        REQ-2 Rejects a replay
        3 linked tests (with a note) t::REQ-2 new key (failed) t::REQ-2 old key (failed, it is marked as known to fail)
        t::REQ-2 no key (passed)
        linked tests pass (no acceptance criterion) 1/2/0 27 fail
        REQ-3 Keeps a log Faults show up late
        log_days >= 30 0/0/0 1 no result
        REQ-4 Shows a warning
        1 linked test (with a note) t::REQ-4 shows (skipped, the result file says 'blocked')
        linked tests pass (no acceptance criterion) 0/0/1 2 untested
        REQ-5 Starts again
        2 linked tests (with a note) t::REQ-5 cold (passed, it passed only after 1 failed run(s))
        t::REQ-5 warm (skipped)
        linked tests pass (no acceptance criterion) 1/0/1 8 pass
        REQ-6 Fits Flash size size_kb < 64 63.5 0/0/0 1 pass

        Requirements by component One bar per component
        Door 0 of 1 pass
        Radio 1 of 2 pass

        Clause coverage One cell per clause · filled = mapped · framed = mapped with a gap · empty = not mapped
        · informative mapping, not legal advice
        Law on doors Article 1
        Law on doors Annex I
        Standard Clause 1

        Provenance SHA-256 of every input
        Input File SHA-256
        requirements r.csv {sha["r.csv"]}
        results res.json {sha["res.json"]}
        junit j.xml {sha["j.xml"]}
        pack law.toml {sha["law.toml"]}
        pack std.toml {sha["std.toml"]}

        Rendered from the report JSON, which is the evidence record. Clause mappings are informative, not legal advice.
        Snoutfox, powered by
    """.split()
    )


def test_html_shows_the_status_in_colours_links_and_tooltips():
    reports(1, *INPUTS, "--previous", "old.json")
    html = read("evidence-2.0.html")
    slices = re.findall(r'<a class="(.*?)" href="#(.*?)" title="(.*?)" aria-label="(.*?)"></a>', html)
    small = ("pass", "req-REQ-6", "REQ-6: pass, risk 1", "REQ-6 pass")
    passed = ("pass", "req-REQ-5", "REQ-5: pass, risk 8", "REQ-5 pass")
    untested = ("untested", "req-REQ-4", "REQ-4: untested, risk 2", "REQ-4 untested")
    no_result = ("noresult", "req-REQ-3", "REQ-3: no result, risk 1", "REQ-3 no result")
    low = ("fail", "req-REQ-1", "REQ-1: fail, risk 6", "REQ-1 fail")
    high = ("fail", "req-REQ-2", "REQ-2: fail, risk 27", "REQ-2 fail")
    assert slices == [small, passed, untested, no_result, low, high, low, passed, high]  # all, then each component
    assert re.findall(r'<tr id="(.*?)">', html) == [f"req-REQ-{n}" for n in range(1, 7)]  # where the links lead
    assert re.findall(r'<span class="k (.*?)">', html) == ["pass", "untested", "noresult", "fail"]
    assert re.findall(r'<span class="s-(.*?)">', html) == ["fail", "fail", "untested", "noresult"]
    assert re.findall(r'<td class="s-(.*?)">', html) == ["fail", "fail", "noresult", "untested", "pass", "pass"]
    assert re.findall(r'<i class="(.?)" title="(.*?)"></i>', html) == [
        ("g", "Article 1(1): REQ-1 (fail)"),
        ("g", "Article 1 (2): REQ-1 (fail), REQ-5 (pass)"),
        ("m", "Annex I, point 3: REQ-5 (pass)"),
        ("", "Annex I, point 4: none mapped"),
        ("m", "Clause 1: REQ-6 (pass)"),
    ]
    assert re.findall("<th class=num>(.*?)</th>", html) == ["Value", "Tests pass/fail/not run", "Risk"]
    # On its own, with the system set to dark, with the switch set to dark, and on paper
    assert re.findall("--paper:(.*?);", html) == ["#F7F9FC", "#0B1422", "#0B1422", "#F7F9FC"]
    assert re.findall("<svg xmlns.*?>", html) == [  # without a width and a height, so that CSS can size them
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">',
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 206 60">',
    ]


def test_nothing_to_report(capsys):
    report, markdown, words, comment = reports(0, *CLEAN)
    expected = """\
wrote evidence-unversioned.json
wrote evidence-unversioned.md
wrote evidence-unversioned.html
1 pass, 0 fail, 0 no result, 0 untested
"""
    assert capsys.readouterr().out == expected
    now, version = report["generated_at"], report["tool"]["version"]
    csv, xml = (sha256(Path(name).read_bytes()).hexdigest() for name in ("clean.csv", "clean.xml"))
    expected = f"""\
# Evidence report: unversioned

Generated {now} by snoutfox {version}

**1 pass · 0 fail · 0 no result · 0 untested**

## Gaps, highest risk first

None.

## All requirements

| Requirement | Statement | Criterion | Reason for threshold | Value | Tests (pass/fail/not run) | Risk | Status |
|---|---|---|---|---:|---|---:|---|
| REQ-1 | Works | linked tests pass (no acceptance criterion) |  |  | 1/0/0 | 1 | pass |

## Provenance

| Input | File | SHA-256 |
|---|---|---|
| requirements | clean.csv | `{csv}` |
| junit | clean.xml | `{xml}` |
"""
    assert markdown == expected
    assert (
        words
        == f"""
        Snoutfox Evidence report Release unversioned {now} · snoutfox {version} Auto Light Dark
        No open gaps in 1 requirements. Every requirement has passing evidence in this run.
        One slice per requirement; fails sit at the right end of the bar.
        1 pass 0 untested 0 no result 0 fail
        Gaps, highest risk first Risk = impact × likelihood × change, 1 to 27 None.
        All requirements 1 rows ID Requirement and reason Criterion Value Tests pass/fail/not run Risk Status
        REQ-1 Works 1 linked test t::REQ-1 (passed) linked tests pass (no acceptance criterion) 1/0/0 1 pass
        Provenance SHA-256 of every input Input File SHA-256 requirements clean.csv {csv} junit clean.xml {xml}
        Rendered from the report JSON, which is the evidence record. Clause mappings are informative, not legal advice.
        Snoutfox, powered by
    """.split()
    )
    expected = """\
### Snoutfox: no open gaps

1 pass · 0 fail · 0 no result · 0 untested

No earlier report to compare with yet.
"""
    assert comment == expected


def test_one_gap():
    _, _, words, comment = reports(1, "--requirements", "clean.csv")
    assert " 1 open gap in 1 requirements. " in " ".join(words)
    assert comment.startswith("### Snoutfox: 1 open gap\n\n0 pass · 0 fail · 0 no result · 1 untested\n\n")


def test_the_same_result_twice():
    before, _, _, _ = reports(0, *CLEAN)
    _, markdown, words, comment = reports(0, *CLEAN, "--previous", "evidence-unversioned.json")
    assert "\n\n## Changes since unversioned\n\nNo changes.\n\n## All requirements\n" in markdown
    assert "Changes since unversioned No changes. Gaps," in " ".join(words)
    expected = f"""\
### Snoutfox: no open gaps

1 pass · 0 fail · 0 no result · 0 untested

Compared with the report for `unversioned` ({before["generated_at"]}):

No requirement changed.
"""
    assert comment == expected


SAME = {"id": "REQ-1", "status": "pass", "value": None, "statement": "Works"}


@pytest.mark.parametrize(
    ("before", "change", "row"),
    [
        ([SAME | {"status": "fail"}], "REQ-1: fail → pass", "Better | REQ-1 | fail | pass | 1 linked test(s) passed"),
        (
            [SAME | {"metric": "ms", "comparator": "<", "threshold": 0.5}],
            "REQ-1: criterion ms < 0.5 → linked tests pass (no acceptance criterion)",
            "Criterion changed | REQ-1 | ms < 0.5 | linked tests pass (no acceptance criterion) |  |",
        ),
        ([SAME | {"risk": 2}], "REQ-1: risk 2 → 1", "Risk changed | REQ-1 | 2 | 1 |  |"),
        ([SAME | {"risk": 1, "change": 2}], "REQ-1: change score 2 → 1", "Change score changed | REQ-1 | 2 | 1 |  |"),
        ([], "REQ-1: new requirement", "New | REQ-1 |  | pass | 1 linked test(s) passed"),
        ([SAME, SAME | {"id": "REQ-0"}], "REQ-0: removed", "Removed | REQ-0 |  |  |  |"),
    ],
)
def test_one_change_is_enough_to_show(before, change, row):
    old = {"schema": "evidence-report/1", "release": "1", "requirements": before}
    Path("one.json").write_text(json.dumps(old), encoding="utf-8")
    _, markdown, words, comment = reports(0, *CLEAN, "--previous", "one.json")
    assert f"\n\n## Changes since 1\n\n- {change}\n\n## All requirements\n" in markdown
    assert f"Changes since 1 {change.replace(':', '')} Gaps," in " ".join(words)
    assert f"\n|---|---|---|---|---|\n| {row}" in comment


def test_validate(capsys):
    assert main(["validate", *INPUTS]) == 0
    assert main(["validate", "--requirements", "r.csv"]) == 0
    assert capsys.readouterr().out == (
        "ok: 6 requirements, 2 results, 8 tests, 2 clause pack(s)\n"
        "ok: 6 requirements, 0 results, 0 tests, 0 clause pack(s)\n"
    )


def test_clauses(capsys):
    assert main(["clauses", "law.toml"]) == 0
    expected = """\
Law on doors, 2026 (draft). Informative, not legal advice.
law:1  Article 1(1): Opening
law:2  Article 1 (2): Starting
law:3  Annex I, point 3: Keys
    (a) Keys are changed.
law:4  Annex I, point 4: Logs
"""
    assert capsys.readouterr().out == expected


@pytest.mark.parametrize(
    ("args", "said"),
    [
        (["check", *INPUTS, "--pr-comment", "c.md"], "invalid: --pr-comment needs --report-dir\n"),
        (
            ["check", *INPUTS, "--previous", "res.json", "--report-dir", "."],
            "invalid: res.json: not an 'evidence-report/1' report\n",
        ),
        (
            ["clauses", "nope"],
            "invalid: nope: no such file, and not a bundled pack (ai-act, cra, example-ai-act)\n",
        ),
    ],
)
def test_errors_say_what_is_wrong(capsys, args, said):
    assert main(args) == 2
    assert capsys.readouterr() == ("", said)


@pytest.mark.parametrize(
    ("args", "said"),
    [
        ([], "the following arguments are required: command"),
        (["check"], "the following arguments are required: --requirements"),
        (["validate", *INPUTS, "--report-dir", "."], "unrecognized arguments: --report-dir ."),
    ],
)
def test_a_wrong_command_line_is_invalid_input(capsys, args, said):
    with pytest.raises(SystemExit) as e:
        main(args)
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith("usage: snoutfox ") and err.endswith(f"error: {said}\n")
