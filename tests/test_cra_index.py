"""The page that sorts the tests by the points of CRA Annex I, written next to the report with the clause pack `cra`."""

import json
import re
from hashlib import sha256
from pathlib import Path

import pytest
from test_outputs import Page

from snoutfox.cli import main

FILES = {
    "r.csv": """\
id,statement,metric,comparator,threshold,rationale,impact,likelihood,change,clauses
REQ-1,Locks after 5 tries,,,,,3,2,1,cra:annex1.p1.2d
REQ-2,Logs each try,,,,,1,1,1,cra:annex1.p1.2d;cra:annex1.p1.2l
REQ-3,Fixes in time,days,<=,30,Our policy,2,1,1,cra:annex1.p2.2
REQ-4,Has a logo,,,,,1,1,1,
""",
    "res.json": """{"schema": "evidence-results/1", "release": "2.0", "generated_at": "2026-12-28T10:00:00Z",
 "commit": "abc1234", "results": [{"requirement": "REQ-3", "metric": "days", "value": 12.5}]}
""",
    "j.xml": """<testsuite><testcase classname="t" name="REQ-1 five"/>
  <testcase classname="t" name="REQ-1 six"><flakyFailure/></testcase>
  <testcase classname="t" name="other"><failure/></testcase></testsuite>
""",
    "cra.toml": """
schema = "evidence-pack/1"
id = "cra"
title = "Cyber Resilience Act, Regulation (EU) 2024/2847: Annex I and Annex VII"
status = "draft"
source = "https://example.com"
clauses = [
  { id = "annex1.p1.2", ref = "Annex I, Part I, point (2), introductory wording", title = "Where applicable" },
  { id = "annex1.p1.2d", ref = "Annex I, Part I, point (2)(d)", title = "Access" },
  { id = "annex1.p1.2l", ref = "Annex I, Part I, point (2)(l)", title = "Logs" },
  { id = "annex1.p2.1", ref = "Annex I, Part II, point (1)", title = "Components" },
  { id = "annex1.p2.2", ref = "Annex I, Part II, point (2)", title = "Fixes" },
  { id = "annex7.6", ref = "Annex VII, point 6", title = "Test reports" },
]
""",
}
CHECK = "check --requirements r.csv --results res.json --junit j.xml --report-dir .".split()


@pytest.fixture(autouse=True)
def files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for name, text in FILES.items():
        Path(name).write_text(text, encoding="utf-8")


def test_the_tests_are_sorted_by_the_points_of_annex_i(capsys):
    assert main([*CHECK, "--pack", "cra.toml"]) == 1
    assert "wrote evidence-2.0.html\nwrote evidence-2.0.cra.html\n" in capsys.readouterr().out
    report = json.loads(Path("evidence-2.0.json").read_text(encoding="utf-8"))
    sha = {name: sha256(Path(name).read_bytes()).hexdigest() for name in FILES}
    expected = f"""
        Snoutfox CRA test index
        Release 2.0 {report["generated_at"]} · snoutfox {report["tool"]["version"]} · commit abc1234
        · results from 2026-12-28T10:00:00Z Auto Light Dark

        Tests by point of Annex I
        The tests for each point, their results and the gaps.
        Test status per point, in the order of the law
        0 fail A test failed or a value missed its limit.
        0 no result A measured value is missing.
        2 untested Nothing was tested or measured for a requirement.
        1 pass Every requirement that names the point passes.
        1 no requirement No requirement names the point.
        If the requirements that name a point differ, the worst status counts.

        What it is for
        Annex VII, point 6 of the Cyber Resilience Act asks for reports of the tests carried out to verify conformity
        with the applicable requirements of Annex I. This page helps to find them and doesn't replace them.
        What it does not say
        A pass is about the requirement and its tests, not about the point. Which points of Part I (2) apply is for the
        manufacturer's risk assessment to say (Article 13(3)). For a point that does not apply, the technical
        documentation needs a clear justification (Article 13(4)).
        Not on this page
        Requirements that name no point of Annex I: 1 of 4. The full report lists every requirement.
        Titles can be short labels from the clause pack instead of the wording of the law. Pack status: draft.
        Informative, not legal advice.

        All points A requirement that names several points is listed under each of them
        ID Requirement, reason and tests Criterion Value Status
        Annex I, Part I, point (2)(d) Access
        REQ-1 Locks after 5 tries 2 linked test(s) passed, 1 of them with a note; no acceptance criterion
        2 linked tests (with a note) t::REQ-1 five (passed)
        t::REQ-1 six (passed, it passed only after 1 failed run(s))
        linked tests pass (no acceptance criterion) pass
        REQ-2 Logs each try no metric and no linked test
        linked tests pass (no acceptance criterion) untested
        Annex I, Part I, point (2)(l) Logs
        REQ-2 Logs each try no metric and no linked test
        linked tests pass (no acceptance criterion) untested
        Annex I, Part II, point (1) Components
        No requirement names this point.
        Annex I, Part II, point (2) Fixes
        REQ-3 Fixes in time 12.5 <= 30 days <= 30 12.5 pass

        Failed tests without a requirement
        1 failed test(s) are linked to no requirement, so they change no verdict. t::other

        Provenance SHA-256 of every input
        Input File SHA-256
        requirements r.csv {sha["r.csv"]}
        results res.json {sha["res.json"]}
        junit j.xml {sha["j.xml"]}
        pack cra.toml {sha["cra.toml"]}

        Rendered from the report JSON, which is the evidence record. Clause mappings are informative, not legal advice.
        Snoutfox, powered by
    """
    text = Path("evidence-2.0.cra.html").read_text(encoding="utf-8")
    assert Page(text).words == expected.split()
    untested = "Nothing was tested or measured for a requirement."
    assert re.findall('<a class="(.+?)" href="#cra:annex1.(.+?)" title="(.+?)" aria-label="(.+?)"></a>', text) == [
        ("untested", "p1.2d", *[f"Annex I, Part I, point (2)(d): {untested}"] * 2),
        ("untested", "p1.2l", *[f"Annex I, Part I, point (2)(l): {untested}"] * 2),
        ("norequirement", "p2.1", *["Annex I, Part II, point (1): No requirement names the point."] * 2),
        ("pass", "p2.2", *["Annex I, Part II, point (2): Every requirement that names the point passes."] * 2),
    ]
    assert re.findall('<tr class="point" id="cra:annex1.(.+?)">', text) == ["p1.2d", "p1.2l", "p2.1", "p2.2"]
    assert '<td class="num mono">12.5</td><td class="s-pass">pass</td></tr>' in text
    # The tests are what this page is for, so here they are not folded
    folded = '<details class="tests mono"><summary>2 linked tests (with a note)'
    assert folded in Path("evidence-2.0.html").read_text(encoding="utf-8")
    assert folded.replace('mono"', 'mono" open') in text


def test_a_point_has_the_colour_of_its_worst_requirement():
    """A failed test must not look like a missing one. The bar, its legend and the table use the same colours."""
    r = FILES["r.csv"].replace("cra:annex1.p1.2d\n", "cra:annex1.p1.2d;cra:annex1.p2.1\n")  # REQ-1 fails
    r = r.replace("cra:annex1.p1.2l\n", "cra:annex1.p1.2l;cra:annex1.p2.2\n")  # REQ-2 is untested
    r = r.replace("cra:annex1.p2.2\nREQ-4", "cra:annex1.p2.1;cra:annex1.p2.2\nREQ-4")  # REQ-3 has no result
    Path("r.csv").write_text(r.replace("1,1,1,\n", "1,1,1,cra:annex1.p1.2l\n"), encoding="utf-8")  # REQ-4 passes
    j = FILES["j.xml"].replace("<flakyFailure/>", "<failure/>").replace('name="other"><failure/>', 'name="REQ-4 has">')
    Path("j.xml").write_text(j, encoding="utf-8")
    Path("res.json").write_text(re.sub(r"\[.*\]", "[]", FILES["res.json"], flags=re.S), encoding="utf-8")
    assert main([*CHECK, "--pack", "cra.toml"]) == 1
    text = Path("evidence-2.0.cra.html").read_text(encoding="utf-8")
    assert re.findall('<a class="(.+?)" href="#cra:annex1.(.+?)"', text) == [
        ("fail", "p1.2d"),  # one failed, one untested
        ("untested", "p1.2l"),  # one untested, one passed
        ("fail", "p2.1"),  # one failed, one without a result
        ("noresult", "p2.2"),  # one without a result, one untested
    ]
    counts = [("fail", "2"), ("noresult", "1"), ("untested", "1"), ("pass", "0"), ("norequirement", "0")]
    assert re.findall(r'<div class="k (.+?)"><dt><i></i><b>(\d)', text) == counts
    for kind in ("fail", "noresult", "untested"):
        assert f".sbar .{kind},.k.{kind} i{{" in text and f'<td class="s-{kind}">' in text and f".s-{kind}{{" in text
    assert ".sbar .norequirement,.k.norequirement i{" in text


def test_the_bundled_pack_gives_every_point_in_the_order_of_the_law():
    """Its introductory wording to the points (2)(a) to (m) is no point to test, unless a requirement names it."""
    parts = [f"Annex I, Part I, point (2)({letter})" for letter in "abcdefghijklm"]
    parts = ["Annex I, Part I, point (1)", *parts, *(f"Annex I, Part II, point ({n})" for n in range(1, 9))]
    assert main([*CHECK, "--pack", "cra"]) == 1
    text = Path("evidence-2.0.cra.html").read_text(encoding="utf-8")
    assert re.findall(r'<tr class="point" [^>]*><th [^>]*>([^<]+)<', text) == parts
    named = FILES["r.csv"].replace("1,1,1,\n", "1,1,1,cra:annex1.p1.2\n")
    Path("r.csv").write_text(named, encoding="utf-8")
    assert main([*CHECK, "--pack", "cra"]) == 1
    text = Path("evidence-2.0.cra.html").read_text(encoding="utf-8")
    assert len(re.findall('<tr class="point"', text)) == len(parts) + 1


@pytest.mark.parametrize("packs", [[], ["--pack", "ai-act"]])
def test_without_points_of_annex_i_there_is_no_page(packs, capsys):
    """And none is left from an earlier report on the same release, because it would not fit this one."""
    assert main([*CHECK, "--pack", "cra"]) == 1
    Path("r.csv").write_text(re.sub("cra:.*", "", FILES["r.csv"]), encoding="utf-8")
    capsys.readouterr()
    assert main([*CHECK, *packs]) == 1
    assert ".cra" not in capsys.readouterr().out
    assert sorted(p.name for p in Path().glob("evidence-*")) == [
        f"evidence-2.0.{end}" for end in ("html", "json", "md")
    ]


def test_text_from_the_files_is_shown_as_text():
    """An input file must not be able to add markup to the page."""
    bad = "<b>&\"'"
    r = FILES["r.csv"].replace("Locks after 5 tries", f'"{bad.replace(chr(34), chr(34) * 2)}"')
    Path("r.csv").write_text(r, encoding="utf-8")
    Path("j.xml").write_text(FILES["j.xml"].replace("REQ-1 five", "REQ-1 &lt;b&gt;&amp;&quot;'"), encoding="utf-8")
    pack = FILES["cra.toml"].replace("point (2)(d)", "(d)<b>").replace("Access", "A<b>").replace('"draft"', '"example"')
    Path("cra.toml").write_text(pack, encoding="utf-8")
    assert main([*CHECK, "--pack", "cra.toml"]) == 1
    text = Path("evidence-2.0.cra.html").read_text(encoding="utf-8")
    body = text.split("<h1>")[1].split("<h2>Provenance")[0]
    assert "<b>" not in re.sub(r"<b>\d+</b>", "", body)
    words = " ".join(Page(text).words)
    for shown in (f"REQ-1 {bad} 2 linked", f"t::REQ-1 {bad} (passed)", "(d)<b> A<b>", "Pack status: example."):
        assert shown in words
