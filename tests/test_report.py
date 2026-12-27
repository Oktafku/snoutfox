import json
import re
import tomllib
from pathlib import Path

from snoutfox import report
from snoutfox.cli import main
from snoutfox.report import COMMENT_ROWS, REPORT_SCHEMA, diff, render_comment

ROOT = Path(__file__).resolve().parents[1]
RM = ROOT / "examples/rm-export"
BASE = [
    "check",
    "--requirements",
    str(RM / "requirements-export.csv"),
    "--mapping",
    str(RM / "mapping.toml"),
    "--junit",
    str(RM / "junit.xml"),
    "--pack",
    "example-ai-act",
]


def run(tmp_path, results_value, release, previous=None):
    res = tmp_path / f"res-{release}.json"
    res.write_text(
        json.dumps(
            {
                "schema": "evidence-results/0",
                "release": release,
                "generated_at": "2026-12-16T12:00:00Z",
                "commit": "abc1234",
                "results": [{"requirement": "SRS-101", "metric": "latency_p99_ms", "value": results_value}],
            }
        ),
        encoding="utf-8",
    )
    args = BASE + ["--results", str(res), "--report-dir", str(tmp_path / "out")]
    args += ["--previous", str(previous)] if previous else []
    code = main(args)
    out = tmp_path / "out"
    return (
        code,
        json.loads((out / f"evidence-{release}.json").read_text(encoding="utf-8")),
        (out / f"evidence-{release}.md").read_text(encoding="utf-8"),
    )


def test_report_contents(tmp_path):
    code, rep, md = run(tmp_path, 84, "1.0.0")
    assert code == 1
    assert rep["schema"] == REPORT_SCHEMA and rep["release"] == "1.0.0" and rep["commit"] == "abc1234"
    assert rep["summary"] == {"pass": 1, "fail": 1, "no result": 0, "untested": 1}
    assert rep["gaps"] == ["SRS-102", "SRS-103"]
    roles = [i["role"] for i in rep["inputs"]]
    assert roles == ["requirements", "mapping", "results", "junit", "pack"]
    assert all(len(i["sha256"]) == 64 for i in rep["inputs"])
    assert rep["inputs"][-1]["path"] == "bundled:example-ai-act"
    art15 = next(c for c in rep["clauses"] if c["id"] == "aia:art15")
    assert [q["id"] for q in art15["requirements"]] == ["SRS-101", "SRS-102"]
    assert rep["diff"] is None
    for heading in (
        "# Evidence report: 1.0.0",
        "## Gaps, highest risk first",
        "## All requirements",
        "## Clause coverage",
        "## Provenance",
        "not legal advice",
    ):
        assert heading in md
    assert "latency_p99_ms <= 100 | Control loop period is 100 ms | 84" in md


def test_diff_between_releases(tmp_path):
    _, first, _ = run(tmp_path, 84, "1.0.0")
    code, second, md = run(tmp_path, 130, "1.1.0", previous=tmp_path / "out/evidence-1.0.0.json")
    assert second["diff"]["previous_release"] == "1.0.0"
    assert second["diff"]["changed"] == [
        {"id": "SRS-101", "from": "pass", "to": "fail", "value_from": 84.0, "value_to": 130.0}
    ]
    assert "## Changes since 1.0.0" in md and "SRS-101: pass → fail" in md


def test_diff_added_and_removed():
    prev = {"release": "a", "requirements": [{"id": "X", "status": "pass", "value": None}]}
    cur = {"requirements": [{"id": "Y", "status": "pass", "value": None}]}
    d = diff(prev, cur)
    assert (d["added"], d["removed"], d["changed"]) == (["Y"], ["X"], [])


def _req(id, status="pass", threshold=100, risk=1):
    return {
        "id": id,
        "status": status,
        "value": 90,
        "metric": "latency_ms",
        "comparator": "<=",
        "threshold": threshold,
        "rationale": "loop period",
        "risk": risk,
        "reason": f"{id} is {status}",
    }


def _comment(before, after):
    cur = {
        "requirements": after,
        "gaps": [q["id"] for q in after if q["status"] != "pass"],
        "summary": {s: sum(q["status"] == s for q in after) for s in ("pass", "fail", "no result", "untested")},
        "unlinked_failed_tests": [],
    }
    prev = {"release": "abc1234", "generated_at": "2026-12-20T10:00:00Z", "requirements": before}
    cur["diff"] = diff(prev, cur) if before else None
    return render_comment(cur)


def test_comment_lists_changes_worst_first():
    md = _comment(
        [_req("A", risk=2), _req("B", "fail"), _req("C"), _req("D"), _req("E"), _req("G", "fail"), _req("H", risk=9)],
        [
            _req("B"),
            _req("A", "fail", risk=2),
            _req("C", threshold=250),
            _req("E"),
            _req("F"),
            _req("G", "no result"),
            _req("H", "untested", risk=9),
            _req("I", "untested"),
        ],
    )
    assert "4 open gaps" in md and "`abc1234`" in md
    rows = [line for line in md.splitlines() if line.startswith("|")][2:]
    assert rows == [
        "| Worse | H | pass | untested | H is untested |",
        "| Worse | A | pass | fail | A is fail |",
        "| Criterion changed | C | latency_ms <= 100 | latency_ms <= 250 | loop period |",
        "| Removed | D |  |  |  |",
        "| Changed | G | fail | no result | G is no result |",
        "| New | I |  | untested | I is untested |",
        "| Better | B | fail | pass | B is pass |",
        "| New | F |  | pass | F is pass |",
    ]


def test_comment_without_changes_or_without_a_previous_report():
    assert "No requirement changed" in _comment([_req("A", "fail")], [_req("A", "fail")])
    assert "1 open gap\n" in _comment([_req("A", "fail")], [_req("A", "fail")])
    first = _comment([], [_req("A")])
    assert "no open gaps" in first and "No earlier report" in first


def test_comment_is_capped():
    md = _comment([_req("A")], [_req("A")] + [_req(f"N{i}") for i in range(COMMENT_ROWS + 7)])
    assert "7 more in the full report." in md


def test_loosened_threshold_shows_in_every_output(tmp_path):
    out = tmp_path / "out"
    head = "id,statement,impact,likelihood,change,metric,comparator,threshold,rationale\n"
    for limit, name in ((100, "a"), (250, "b")):
        reqs = tmp_path / f"{name}.csv"
        reqs.write_text(f"{head}R-1,Fast,1,1,1,latency,<=,{limit},why\n", encoding="utf-8")
        args = ["check", "--requirements", str(reqs), "--report-dir", str(out / name)]
        if name == "b":
            args += ["--previous", str(out / "a/evidence-unversioned.json"), "--pr-comment", str(tmp_path / "c.md")]
        assert main(args) == 1
    change = "latency <= 100 → latency <= 250"
    assert change in (out / "b/evidence-unversioned.md").read_text(encoding="utf-8")
    assert change.replace("<", "&lt;") in (out / "b/evidence-unversioned.html").read_text(encoding="utf-8")
    assert "| Criterion changed | R-1 | latency <= 100 | latency <= 250 | why |" in (tmp_path / "c.md").read_text(
        encoding="utf-8"
    )
    assert main(["check", "--requirements", str(reqs), "--pr-comment", str(tmp_path / "c.md")]) == 2


def test_previous_must_be_a_report(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"schema": "evidence-results/0"}', encoding="utf-8")
    assert main(BASE + ["--report-dir", str(tmp_path), "--previous", str(bad)]) == 2
    assert main(BASE + ["--previous", str(bad)]) == 2
    assert "needs --report-dir" in capsys.readouterr().err


def test_markdown_escapes_pipes(tmp_path):
    reqs = tmp_path / "r.csv"
    reqs.write_text("id,statement,impact,likelihood,change\nR-1,a | b,1,1,1\n", encoding="utf-8")
    main(["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "o")])
    md = (tmp_path / "o/evidence-unversioned.md").read_text(encoding="utf-8")
    assert "a \\| b" in md


def test_markdown_shows_input_text_as_text(tmp_path):
    hostile = r"<img src=x> &lt;b&gt; ![a](u) [b](u) **c** _d_ `e` ~~f~~ \| https://x.eu<b>g</b> www.x.eu @ghost"
    release = "1.0\n\n# x `<b>`"
    reqs, res, junit = tmp_path / "r.csv", tmp_path / "res.json", tmp_path / "j.xml"
    reqs.write_text(
        f'id,statement,impact,likelihood,change,component\n{hostile},{hostile},1,1,1,"<b>x</b>\n```"\n',
        encoding="utf-8",
    )
    meta = {"schema": "evidence-results/0", "release": release, "generated_at": hostile, "commit": release}
    res.write_text(json.dumps(meta | {"results": []}), encoding="utf-8")
    junit.write_text("<testsuite/>", encoding="utf-8")
    args = ["check", "--requirements", str(reqs), "--results", str(res), "--report-dir", str(tmp_path / "o")]
    comment = tmp_path / "c.md"
    main(args)
    report = next((tmp_path / "o").glob("*.json"))
    old = json.loads(report.read_text(encoding="utf-8"))
    old["requirements"][0].update(id="gone " + hostile, status=hostile)
    (tmp_path / "old.json").write_text(json.dumps(old), encoding="utf-8")
    main([*args, "--previous", str(tmp_path / "old.json"), "--pr-comment", str(comment)])
    shown = r"&lt;img src=x> &amp;lt;b&amp;gt; !\[a](u) \[b](u) \*\*c\*\* \_d\_ \`e\` \~\~f\~\~ \\\| "
    shown += "https:\\//x.eu&lt;b>g&lt;/b> www\\.x.eu @\u200bghost"
    for md in (report.with_suffix(".md").read_text(encoding="utf-8"), comment.read_text(encoding="utf-8")):
        assert shown in md
        text = re.sub(r"```mermaid\n.*?\n```\n", "", md, flags=re.S)  # a diagram is drawn, not read as Markdown
        text = re.sub(r"(?<!\\)`[^`\n]+`", "", text)  # nothing inside `code` is markup
        assert not re.search(r"(?<!\\)(<\w|\[a|\[b|\*\*c|_d|~~f|&lt;b&|://|www\.)|@ghost", text)
        assert "\n# x" not in md and len(re.findall("^```", md, re.M)) in (0, 2)


def test_markdown_keeps_ordinary_text_readable(tmp_path):
    reqs = tmp_path / "r.csv"
    reqs.write_text(
        "id,statement,impact,likelihood,change\nREQ_1-a,mae_worst < 5 & x@y.eu (see #3),1,1,1\n", encoding="utf-8"
    )
    main(["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "o")])
    assert "| REQ_1-a | mae_worst < 5 & x@y.eu (see #3) |" in (tmp_path / "o/evidence-unversioned.md").read_text(
        encoding="utf-8"
    )


def test_diagram_labels_are_plain_text(tmp_path):
    reqs = tmp_path / "r.csv"
    reqs.write_text(
        'id,statement,impact,likelihood,change,component\nR_1.a-b,s,1,1,1,"`<a href=//x>` ""é"" #35"\n',
        encoding="utf-8",
    )
    main(["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "o")])
    md = (tmp_path / "o/evidence-unversioned.md").read_text(encoding="utf-8")
    assert '["#96;#60;a href#61;#47;#47;x#62;#96; #34;é#34; #35;35"]' in md
    assert '("R_1.a-b"):::gap' in md


def test_requirements_by_component(tmp_path):
    tel = ROOT / "examples/telemetry"
    out = tmp_path / "out"
    code = main(
        [
            "check",
            "--requirements",
            str(tel / "requirements.csv"),
            "--results",
            str(tel / "real/results-speed-mph.json"),
            "--report-dir",
            str(out),
        ]
    )
    assert code == 1
    rep = json.loads(next(out.glob("*.json")).read_text(encoding="utf-8"))
    mon2 = next(q for q in rep["requirements"] if q["id"] == "REQ-MON-02")
    assert mon2["components"] == ["Speed signal"]
    md = next(out.glob("*.md")).read_text(encoding="utf-8")
    assert "## Requirements by component" in md and "```mermaid" in md
    assert '("REQ-MON-02"):::gap' in md
    assert (
        "| Speed signal | REQ-DQ-02 (pass), REQ-DQ-04 (pass), REQ-DQ-05 (pass), "
        "REQ-MON-01 (pass), REQ-MON-02 (fail) | 1 |" in md
    )


def test_no_component_section_without_components(tmp_path):
    _, _, md = run(tmp_path, 84, "1.0.0")
    assert "Requirements by component" not in md


def test_html_report_is_self_contained(tmp_path):
    run(tmp_path, 84, "1.0.0")
    run(tmp_path, 130, "1.1.0", previous=tmp_path / "out/evidence-1.0.0.json")
    html = (tmp_path / "out/evidence-1.1.0.html").read_text(encoding="utf-8")
    for part in (
        "<title>Evidence report: 1.1.0</title>",
        "Release 1.1.0",
        "open gap",
        "Gaps, highest risk first",
        'Changes since <span class="v">1.0.0</span>',
        "All requirements",
        "Clause coverage",
        "not legal advice",
        "Provenance",
        "bundled:example-ai-act",
        "prefers-color-scheme:dark",
        'id="theme-dark"',
        "@media print",
        "Snoutfox, powered by",
    ):
        assert part in html, part
    # nothing is fetched: no scripts, stylesheets, images, frames, fonts or CSS imports
    for fetch in ("<script", "<link", "<img", "<iframe", "src=", "url(", "@import"):
        assert fetch not in html, fetch
    bar = html.split('<div class="sbar">', 1)[1].split("</div>", 1)[0]
    assert re.findall(r'class="(\w+)"', bar) == ["untested", "fail", "fail"]  # fails at the right end


def test_html_escapes_input_text(tmp_path):
    reqs = tmp_path / "r.csv"
    reqs.write_text('id,statement,impact,likelihood,change\nR-1,"<script>x</script> & co",1,1,1\n', encoding="utf-8")
    main(["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "o")])
    html = (tmp_path / "o/evidence-unversioned.html").read_text(encoding="utf-8")
    assert "&lt;script&gt;x&lt;/script&gt; &amp; co" in html and "<script>" not in html


def _guard(tmp_path, before, after, *flags):
    """Run a baseline and a second check against it. Each new requirement has a passing test."""
    head = "id,statement,impact,likelihood,change,metric,comparator,threshold,rationale,clauses\n"
    old, new = tmp_path / "old.csv", tmp_path / "new.csv"
    old.write_text(head + before, encoding="utf-8")
    new.write_text(head + after, encoding="utf-8")
    ids = [line.split(",")[0] for line in after.splitlines()]
    cases = "".join(f'<testcase name="{i}"/>' for i in ids)
    junit = tmp_path / "junit.xml"
    junit.write_text(f"<testsuite>{cases}</testsuite>", encoding="utf-8")
    main(["check", "--requirements", str(old), "--report-dir", str(tmp_path / "old")])
    args = ["check", "--requirements", str(new), "--junit", str(junit), "--report-dir", str(tmp_path / "new")]
    args += ["--previous", str(tmp_path / "old/evidence-unversioned.json"), "--pr-comment", str(tmp_path / "c.md")]
    return main([*args, *flags]), (tmp_path / "c.md").read_text(encoding="utf-8")


STRICT = "--fail-on-requirement-change"


def test_reworded_requirement_shows_in_every_output(tmp_path, capsys):
    before = "R-1,Reject replayed messages,3,2,2,,,,why,\n"
    code, comment = _guard(tmp_path, before, "R-1,Do nothing much,1,1,1,,,,because,x:1\n")
    assert code == 0  # reported, not failed, unless asked
    assert "### Snoutfox: no open gaps, 1 requirement changed or removed\n" in comment
    assert "| Statement changed | R-1 | Reject replayed messages | Do nothing much |  |" in comment
    assert "| Risk changed | R-1 | 12 | 1 |  |" in comment
    assert "| Reason changed | R-1 | why | because |  |" in comment
    assert "| Clauses changed | R-1 |  | x:1 |  |" in comment
    assert "R-1: statement changed" in capsys.readouterr().out
    for suffix in ("md", "html"):
        text = (tmp_path / f"new/evidence-unversioned.{suffix}").read_text(encoding="utf-8")
        assert "Reject replayed messages → Do nothing much" in text


def test_strict_fails_when_a_requirement_is_changed_or_removed(tmp_path):
    a, b = "R-1,Fast,1,1,1,,,,why,\n", "R-2,Safe,1,1,1,,,,why,\n"
    assert _guard(tmp_path, a + b, a, STRICT)[0] == 1
    assert _guard(tmp_path, a, a.replace("Fast", "Slow"), STRICT)[0] == 1
    assert _guard(tmp_path, a, a + b, STRICT)[0] == 0  # a new requirement weakens nothing
    assert _guard(tmp_path, a, a, STRICT)[0] == 0


def test_strict_sees_a_limit_that_differs_in_the_seventh_digit(tmp_path):
    row = "R-1,Small,1,1,1,size,<=,%s,why,\n"
    code, comment = _guard(tmp_path, row % 1000000, row % 1000004, STRICT)
    assert code == 1
    assert "| Criterion changed | R-1 | size <= 1000000 | size <= 1000004 | why |" in comment
    html = (tmp_path / "new/evidence-unversioned.html").read_text(encoding="utf-8")
    assert "size &lt;= 1000000 → size &lt;= 1000004" in html and '<td class="mono">size &lt;= 1000004</td>' in html


def test_a_value_is_not_rounded_onto_its_limit(tmp_path):
    reqs, res = tmp_path / "r.csv", tmp_path / "res.json"
    head = "id,statement,impact,likelihood,change,metric,comparator,threshold,rationale\n"
    reqs.write_text(f"{head}A,s,1,1,1,size,<=,1000000,why\nB,s,1,1,1,mae,<=,5,why\n", encoding="utf-8")
    values = [
        {"requirement": "A", "metric": "size", "value": 1000003},
        {"requirement": "B", "metric": "mae", "value": 4.522884287587151},
    ]
    meta = {"schema": "evidence-results/1", "release": "r", "generated_at": "t", "results": values}
    res.write_text(json.dumps(meta), encoding="utf-8")
    main(["check", "--requirements", str(reqs), "--results", str(res), "--report-dir", str(tmp_path)])
    md, html = ((tmp_path / f"evidence-r.{suffix}").read_text(encoding="utf-8") for suffix in ("md", "html"))
    assert "| A | 1000003 is not <= 1000000 |" in md and "| size <= 1000000 | why | 1000003 |" in md
    assert "measured <b>1000003</b>" in html and '<td class="num mono">1000003</td>' in html
    assert "| mae <= 5 | why | 4.52288 |" in md  # else six digits are enough


def test_strict_needs_a_previous_report(tmp_path, capsys):
    assert main(BASE + ["--report-dir", str(tmp_path), STRICT]) == 2
    assert "needs --previous" in capsys.readouterr().err


def test_a_report_without_a_field_is_not_read_as_a_change():
    old = _req("A")
    del old["risk"]
    assert diff({"requirements": [old]}, {"requirements": [_req("A")]})["edited"] == []


def test_html_tables_can_be_scrolled_with_the_keyboard(tmp_path):
    run(tmp_path, 84, "1.0.0")
    html = (tmp_path / "out/evidence-1.0.0.html").read_text(encoding="utf-8")
    for name in ("All requirements", "Provenance"):
        assert f'<div class="table" role="region" aria-label="{name}" tabindex="0">' in html
    assert ".table:focus-visible" in html


def test_comment_names_the_commit_it_compares_with(tmp_path):
    run(tmp_path, 84, "1.0.0")
    previous = tmp_path / "out/evidence-1.0.0.json"
    comment = tmp_path / "c.md"
    args = ["--report-dir", str(tmp_path / "o"), "--previous", str(previous), "--pr-comment", str(comment)]
    main(BASE + ["--results", str(tmp_path / "res-1.0.0.json"), *args])
    assert "Compared with the report for `1.0.0`, commit `abc1234` (" in comment.read_text(encoding="utf-8")


def test_the_version_comes_from_the_source_tree_when_run_from_there(tmp_path, monkeypatch):
    """The GitHub Action runs from its folder, and the job may have another version installed for the pytest marker."""
    monkeypatch.setattr(report, "version", lambda name: "installed")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    monkeypatch.setattr(report, "__file__", str(ROOT / "src/snoutfox/report.py"))
    assert report._tool_version() == project["version"]
    monkeypatch.setattr(report, "__file__", str(tmp_path / "src/snoutfox/report.py"))
    assert report._tool_version() == "installed"
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "gateway"\nversion = "9.9.9"\n', encoding="utf-8")
    assert report._tool_version() == "installed"
