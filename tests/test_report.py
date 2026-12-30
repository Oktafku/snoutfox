import errno
import json
import os
import re
import sys
import tomllib
from pathlib import Path

import pytest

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
    """What it means comes first, then the risk, then the order of the file. Here a higher risk never means worse."""
    old = {"statement": "s"}
    md = _comment(
        [
            _req("A", risk=2),
            _req("B", "fail", risk=8),
            _req("C", risk=4),
            _req("E", risk=5) | old,
            _req("G", "fail", risk=4),
            _req("H", risk=3),
            _req("L", risk=1) | old,
            _req("Q"),
            _req("D"),
        ],
        [
            _req("B", risk=8),
            _req("A", "fail", risk=2),
            _req("C", threshold=250, risk=4),
            _req("L", risk=1) | {"statement": "t"},
            _req("E", risk=5) | {"statement": "t"},
            _req("F", risk=9),
            _req("G", "no result", risk=4),
            _req("H", "untested", risk=3),
            _req("I", "untested", risk=6),
            _req("K", "untested", risk=7),
            _req("J", "untested", risk=7),
        ],
    )
    assert "6 open gaps, 5 requirements changed or removed" in md
    rows = [line for line in md.splitlines() if line.startswith("|")][2:]
    assert rows == [
        "| Worse | H | pass | untested | H is untested |",
        "| Worse | A | pass | fail | A is fail |",
        "| Statement changed | E | s | t |  |",
        "| Criterion changed | C | latency_ms <= 100 | latency_ms <= 250 | loop period |",
        "| Statement changed | L | s | t |  |",
        "| Removed | Q |  |  |  |",
        "| Removed | D |  |  |  |",
        "| Changed | G | fail | no result | G is no result |",
        "| New | K |  | untested | K is untested |",
        "| New | J |  | untested | J is untested |",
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
    new = [_req(f"N{i}") for i in range(COMMENT_ROWS + 7)]
    md = _comment([_req("A")], [_req("A")] + new)
    assert md.count("\n| New | ") == 30 and md.endswith(" |\n\n7 more in the full report.\n")
    md = _comment([_req("A")], [_req("A")] + new[:COMMENT_ROWS])
    assert md.count("\n| New | ") == 30 and "more" not in md


def test_long_names_notes_and_lists_are_cut(tmp_path):
    """GitHub limits a summary, too. The HTML report has all of it."""
    reqs, junit = tmp_path / "r.csv", tmp_path / "j.xml"
    reqs.write_text("id,impact,likelihood,change\nREQ-1,1,1,1\n", encoding="utf-8")
    names = [f"{i}-" + "n" * 250 for i in range(10, 42)]
    noted = f'<testcase classname="t" name="REQ-1 {"n" * 250}" status="{"s" * 250}"/>'

    def reports(failed):
        cases = "".join(f'<testcase classname="t" name="{name}"><failure/></testcase>' for name in failed)
        junit.write_text(f"<testsuite>{noted}{cases}</testsuite>", encoding="utf-8")
        main(["check", "--requirements", str(reqs), "--junit", str(junit), "--report-dir", str(tmp_path)])
        return [(tmp_path / f"evidence-unversioned.{x}").read_text(encoding="utf-8") for x in ("md", "html")]

    md, html = reports(names)
    assert re.findall("^- (.*)$", md, re.M) == [
        *(f"`t::{name[:197]}`" for name in names[:30]),
        "2 more in the JSON and HTML reports",
        f"REQ-1: `t::REQ-1 {'n' * 191}` (not run): the result file says '{'s' * 178}",
    ]
    assert all(f"<li>t::{name}</li>" in html for name in names)
    assert " more in the JSON" not in reports(names[:30])[0]


def test_comment_fits_what_github_accepts():
    """GitHub refuses a comment of more than 65,536 characters."""
    same = "The control unit " + "keeps the state it had " * 50
    before = [
        _req(f"R-{i}") | {"statement": f"{same}and stops within {i} ms. {same}", "clauses": []} for i in range(30)
    ]
    after = [q | {"statement": q["statement"].replace("stops within", "may stop after")} for q in before]
    md = _comment(before, after)
    assert len(md) < 20_000
    rows = [line for line in md.splitlines() if line.startswith("| Statement changed")]
    assert len(rows) == 30
    assert rows[0] == (  # what changed still shows
        "| Statement changed | R-0"
        " | …state it had keeps the state it had and stops within 0 ms. The control unit keeps the state …"
        " | …state it had keeps the state it had and may stop after 0 ms. The control unit keeps the state … |  |"
    )
    hostile = [q | {"statement": "<a>&amp;" * 500 + q["id"], "clauses": ["*" * 5000]} for q in before]
    md = _comment(before, hostile)
    assert len(md) < 65_000 and re.search(r"\n\n\d+ more in the full report\.\n$", md)


def test_comment_cuts_only_what_is_long_and_the_same():
    def shown(old, new):
        md = _comment([_req("R-1") | {"statement": old}], [_req("R-1") | {"statement": new}])
        return md.split("| Statement changed | R-1 | ")[1].split(" |  |\n")[0]

    old = "The control unit keeps its state until the operator confirms the fault, and then it stops."
    new = old.replace("stops", "starts")
    assert shown(old, new) == f"{old} | {new}"
    old = f"Stops within 5 ms. {old * 3} It logs this."
    before, after = shown(old, old.replace("5 ms", "9 ms").replace("logs this", "shows it")).split(" | ")
    assert before.startswith("Stops within 5 ms. The control") and before.endswith("then it stops. It logs this.")
    assert after.startswith("Stops within 9 ms. The control") and after.endswith("then it stops. It shows it.")
    assert len(before) == len(after) == 183 and " … " in before

    text = "Stop,wait," * 20
    assert shown(text[:179] + "a", text[:179] + "b") == f"{text[:179]}a | {text[:179]}b"  # 180 characters
    assert shown(text[:180] + "a", text[:180] + "b") == f"…{text[140:180]}a | …{text[140:180]}b"  # one more
    assert shown(text[:100] + "a", text[:100] + "b" * 90) == f"…{text[60:100]}a | …{text[60:100]}{'b' * 90}"
    both = "s" * 41 + "a" * 100 + "e" * 41
    assert shown(both, "new") == f"{both[:90]} … {both[-90:]} | new"
    cut = f"…{'s' * 40}{'a' * 49} … {'a' * 49}{'e' * 40}…"
    assert shown(both, both.replace("a", "b")) == f"{cut} | {cut.replace('a', 'b')}"
    long = f"…{(text * 2)[160:249]} … {text[-90:]}"  # what was added looks like the start and like the end
    assert shown(text, text * 2) == f"…{text[-40:]} | {long}"
    assert shown(text * 2, text) == f"{long} | …{text[-40:]}"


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


def test_a_report_replaces_the_files_of_the_last_one_and_follows_no_link(tmp_path, monkeypatch, capsys):
    other, out = tmp_path / "other.txt", tmp_path / "out"
    other.write_text("not a report", encoding="utf-8")
    out.mkdir()
    os.link(other, out / "evidence-1.0.0.md")
    _, _, md = run(tmp_path, 84, "1.0.0")
    assert other.read_text(encoding="utf-8") == "not a report" and "# Evidence report: 1.0.0" in md

    (out / "evidence-1.0.0.cra.html").write_text("The last report had the CRA pack", encoding="utf-8")
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    write_text = Path.write_text

    def full_disk(path, *args, **kwargs):
        if path.suffix == ".html":
            raise OSError(errno.ENOSPC, "No space left on device")
        return write_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", full_disk)
    capsys.readouterr()
    assert main(BASE + ["--release", "1.0.0", "--report-dir", str(out)]) == 2
    assert capsys.readouterr().err == "invalid: No space left on device\n"
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before and len(before) == 4  # the last report, whole
    monkeypatch.undo()
    (out / "evidence-2.0.0.md").mkdir()
    assert main(BASE + ["--release", "2.0.0", "--report-dir", str(out)]) == 2
    assert f"invalid: {out / 'evidence-2.0.0.md'}: " in capsys.readouterr().err  # not the name of a file that is gone


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no /dev/fd, and a link there needs extra rights")
def test_a_link_in_the_checkout_cannot_take_the_output_elsewhere(tmp_path, monkeypatch, capsys):
    repo, other, out = tmp_path / "repo", tmp_path / "other", tmp_path / "out"
    (repo / ".git").mkdir(parents=True)
    (repo / "sub").mkdir()
    other.mkdir()
    (repo / "link").symlink_to(other)
    (repo / "sub/link").symlink_to(other)
    (repo / "c.md").symlink_to(other / "c.md")
    (tmp_path / "mine").symlink_to(other)
    (tmp_path / "to-link").symlink_to(repo / "link")
    (tmp_path / "to-repo").symlink_to(repo)
    (tmp_path / "loop").symlink_to("loop")

    def code(report_dir, *comment):
        return main([*BASE, "--report-dir", str(report_dir), *(a for c in comment for a in ("--pr-comment", str(c)))])

    for paths, link, real in (
        ([repo / "link"], repo / "link", other),
        ([repo / "link/new"], repo / "link", other / "new"),
        ([repo / "sub/link"], repo / "sub/link", other),
        ([out, repo / "c.md"], repo / "c.md", other / "c.md"),
        ([out, repo / "link/c.md"], repo / "link", other / "c.md"),
        ([tmp_path / "to-link"], repo / "link", other),
        ([tmp_path / "to-repo/link"], repo / "link", other),
    ):
        assert code(*paths) == 2
        assert capsys.readouterr().err == (
            f"invalid: {paths[-1]}: {link} is a link, and someone else's branch can bring one.\n"
            f"If it is yours, use {real} instead\n"
        )
    monkeypatch.chdir(repo / "sub")
    assert code("../link/../new") == 2  # for the system, that is next to `other`
    assert not out.exists() and not [*other.iterdir()] and not (tmp_path / "new").exists()
    assert code("../../mine") == 1  # not in the checkout, so nobody's branch brought it
    assert report.link_in_checkout(str(tmp_path / "loop/x")) is None  # ends, and the system refuses to write there
    (repo / ".git").rmdir()
    assert code(repo / "link") == 1
    monkeypatch.chdir(repo)
    assert code("link") == 2  # a checkout can come without `.git`, as in a container
    with (tmp_path / "opened.md").open("w") as f:  # on Linux, /dev/fd/3 is a link, as /dev/stdout is
        assert code(out, f"/dev/fd/{f.fileno()}") == 1
        monkeypatch.chdir("/")
        assert code(out, f"/dev/fd/{f.fileno()}") == 1
    assert (tmp_path / "opened.md").read_text(encoding="utf-8").startswith("### Snoutfox: ")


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


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("- a", r"\- a"),
        ("+ a", r"\+ a"),
        ("> a", r"\> a"),
        ("###### a", r"\###### a"),
        ("123456789. a", r"123456789\. a"),
        ("__init__", r"\_\_init\_\_"),
        ("<B>a</B> <!-- b <?c", "&lt;B>a&lt;/B> &lt;!-- b &lt;?c"),
        *((ordinary, ordinary) for ordinary in ("a - b + c", "1 > 0 # a", "-5", "a < 5", "R&D, Q&A", "wwwa")),
    ],
)
def test_only_markup_is_escaped(text, shown):
    md = _comment([_req("A") | {"statement": "old"}], [_req("A") | {"statement": text}])
    assert f"\n| Statement changed | A | old | {shown} |  |\n" in md


def test_an_id_does_not_become_a_heading_or_a_list(tmp_path):
    row = "{},s,1,1,1,,,,why,\n"
    _guard(tmp_path, row.format("A-1"), "".join(row.format(i) for i in ("## 5", "1. a", "22) b", "1.2 c", "#7")))
    md = (tmp_path / "new/evidence-unversioned.md").read_text(encoding="utf-8")
    changes = md.split("## Changes since")[1].split("\n## ")[0]
    assert re.findall("^- (.+): new requirement$", changes, re.M) == [r"\## 5", r"1\. a", r"22\) b", "1.2 c", "#7"]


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
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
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
    head = "id,statement,impact,likelihood,change,metric,comparator,threshold,rationale,clauses,component\n"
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


def test_strict_sees_a_dropped_component_and_scores_that_changed_places(tmp_path):
    before = "R-1,Boots signed code,3,1,2,,,,why,,bootloader;app\n"
    code, comment = _guard(tmp_path, before, "R-1,Boots signed code,1,3,2,,,,why,,app\n", STRICT)
    assert code == 1
    assert "| Component changed | R-1 | bootloader; app | app |  |" in comment
    assert "| Impact changed | R-1 | 3 | 1 |  |" in comment and "| Likelihood changed | R-1 | 1 | 3 |  |" in comment
    assert "Risk changed" not in comment and "Change score" not in comment
    code, comment = _guard(tmp_path, before, before.replace("3,1,2", "3,1,1"), STRICT)
    assert code == 1
    assert "| Risk changed | R-1 | 6 | 3 |  |" in comment and "Change score" not in comment  # one row says it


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


def test_the_source_of_a_value_shows_in_every_report(tmp_path):
    reqs, res = tmp_path / "r.csv", tmp_path / "res.json"
    head = "id,statement,impact,likelihood,change,metric,comparator,threshold,rationale\n"
    reqs.write_text(head + "".join(f"{i},s,1,1,1,mae,<=,5,why\n" for i in "ABCD"), encoding="utf-8")
    sources = {"A": "eval.py: vehicles [7, 12] <b>", "B": None, "C": ["é.py", 3]}  # its type was never fixed
    values = [{"requirement": i, "metric": "mae", "value": 4, "source": source} for i, source in sources.items()]
    meta = {"schema": "evidence-results/1", "release": "r", "generated_at": "t", "results": values}
    res.write_text(json.dumps(meta), encoding="utf-8")
    main(["check", "--requirements", str(reqs), "--results", str(res), "--report-dir", str(tmp_path)])
    rep, md, html = ((tmp_path / f"evidence-r.{x}").read_text(encoding="utf-8") for x in ("json", "md", "html"))
    assert [q["value_source"] for q in json.loads(rep)["requirements"]] == [sources["A"], None, '["é.py", 3]', None]
    assert r"| why | 4 (eval.py: vehicles \[7, 12] &lt;b>) | 0/0/0 |" in md and "| why | 4 | 0/0/0 |" in md
    assert "<small>Value from eval.py: vehicles [7, 12] &lt;b&gt;</small>" in html and html.count("Value from") == 2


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
    for other in ('[project]\nname = "gateway"\nversion = "9.9.9"\n', "[tool.ruff]\n"):
        (tmp_path / "pyproject.toml").write_text(other, encoding="utf-8")
        assert report._tool_version() == "installed"


def test_the_version_is_unknown_for_a_copy_that_was_not_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(report, "__file__", str(tmp_path / "src/snoutfox/report.py"))
    monkeypatch.setattr(sys, "path", [])
    assert report._tool_version() == "unknown"
