import json
from pathlib import Path

import pytest

from snoutfox.cli import _say, main
from snoutfox.formats import (
    FormatError,
    cross_check,
    load_pack,
    load_requirements,
    load_results,
)

ROOT = Path(__file__).resolve().parents[1]
REQS = ROOT / "examples/telemetry/requirements.csv"
RESULTS = ROOT / "examples/telemetry/results.json"
PACK = ROOT / "src/snoutfox/packs/example-ai-act.toml"
HEADER = "id,statement,metric,comparator,threshold,rationale,impact,likelihood,change,clauses\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def test_examples_load_and_agree():
    reqs = load_requirements(REQS)
    results = load_results(RESULTS)
    pack = load_pack(PACK)
    assert len(reqs) == 11
    assert reqs[0].risk == reqs[0].impact * reqs[0].likelihood * reqs[0].change
    assert cross_check(reqs, results, [pack]) == []


def test_requirement_problems_are_all_reported(tmp_path):
    p = write(tmp_path, "r.csv", HEADER + "R-1,s,m,=>,abc,,4,1,1,\n" + "R-1,s,,<=,1,why,1,1,1,\n")
    with pytest.raises(FormatError) as e:
        load_requirements(p)
    text = " ".join(e.value.problems)
    for expected in (
        "comparator",
        "threshold is not a number",
        "rationale is empty",
        "impact must be",
        "duplicate id",
        "all or none",
    ):
        assert expected in text


def test_missing_columns(tmp_path):
    p = write(tmp_path, "r.csv", "id,metric\nR-1,m\n")
    with pytest.raises(FormatError, match="missing columns"):
        load_requirements(p)


@pytest.mark.parametrize("value", [None, "0.5", True, float("nan")])
def test_result_value_must_be_finite_number(tmp_path, value):
    doc = {
        "schema": "evidence-results/0",
        "release": "r",
        "generated_at": "t",
        "results": [{"requirement": "R-1", "metric": "m", "value": value}],
    }
    p = tmp_path / "res.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(FormatError, match="finite number"):
        load_results(p)


def test_wrong_schema_version(tmp_path):
    p = write(
        tmp_path, "res.json", '{"schema": "evidence-results/9", "release": "r", "generated_at": "t", "results": []}'
    )
    with pytest.raises(FormatError, match="schema must be"):
        load_results(p)


def test_cross_check_finds_mismatches(tmp_path):
    reqs = load_requirements(write(tmp_path, "r.csv", HEADER + "R-1,s,acc,>=,0.9,why,1,1,1,aia:art99\n"))
    res = load_results(
        write(
            tmp_path,
            "res.json",
            json.dumps(
                {
                    "schema": "evidence-results/0",
                    "release": "r",
                    "generated_at": "t",
                    "results": [
                        {"requirement": "R-1", "metric": "mae", "value": 1},
                        {"requirement": "R-2", "metric": "acc", "value": 1},
                    ],
                }
            ),
        )
    )
    problems = cross_check(reqs, res, [load_pack(PACK)])
    assert any("does not match" in p for p in problems)
    assert any("unknown requirement R-2" in p for p in problems)
    assert any("aia:art99" in p for p in problems)


def test_pack_needs_clauses(tmp_path):
    p = write(tmp_path, "p.toml", 'schema = "evidence-pack/0"\nid = "x"\ntitle = "t"\nstatus = "draft"\nsource = "s"\n')
    with pytest.raises(FormatError, match="no clauses"):
        load_pack(p)


def test_cli_validate(capsys, tmp_path):
    assert main(["validate", "--requirements", str(REQS), "--results", str(RESULTS), "--pack", str(PACK)]) == 0
    assert "ok: 11 requirements, 5 results, 0 tests, 1 clause pack(s)" in capsys.readouterr().out
    bad = write(tmp_path, "r.csv", HEADER + "R-1,s,m,<=,1,,1,1,1,\n")
    assert main(["validate", "--requirements", str(bad)]) == 2


def test_shipped_packs_load():
    from snoutfox.formats import load_pack, resolve_pack

    aia, cra = (load_pack(resolve_pack(name)[0]) for name in ("ai-act", "cra"))
    assert {"aia:art15", "aia:art15.4", "aia:art9.8", "aia:annex4.2"} <= aia.clause_ids()
    assert {"cra:annex1.p1.2a", "cra:annex1.p2.3", "cra:annex7.6"} <= cra.clause_ids()
    assert len(cra.clauses) == 31
    assert "aia:art10.5" not in aia.clause_ids()  # deleted by Regulation (EU) 2026/1744


def test_pack_argument_is_a_file_or_a_bundled_name(capsys):
    from snoutfox.formats import resolve_pack

    assert resolve_pack(str(PACK)) == (PACK, False)
    assert resolve_pack("cra")[1] is True
    assert main(["validate", "--requirements", str(REQS), "--pack", "no-such-pack"]) == 2
    assert "not a bundled pack (ai-act, cra, example-ai-act)" in capsys.readouterr().err


def test_missing_input_file_is_invalid_input(tmp_path, capsys):
    assert main(["check", "--requirements", str(tmp_path / "nope.csv")]) == 2
    assert main(["check", "--requirements", str(REQS), "--junit", str(tmp_path / "nope.xml")]) == 2
    assert "nope.xml: No such file or directory" in capsys.readouterr().err


def _broken(kind, content, tmp_path):
    """Run `check` with valid files except one, which holds `content`."""
    files = {
        "requirements": b"id,statement,impact,likelihood,change,metric,comparator,threshold,rationale\n"
        b"R-1,s,1,1,1,m,<=,1,why\n",
        "mapping": b"",
        "results": b'{"schema": "evidence-results/0", "release": "r", "generated_at": "t", "results": []}',
        "junit": b"<testsuite/>",
        "pack": b'schema = "evidence-pack/0"\nid = "p"\ntitle = "t"\nstatus = "s"\nsource = "s"\n'
        b'[[clauses]]\nid = "1"\nref = "r"\ntitle = "t"\n',
        "previous": b'{"schema": "evidence-report/0", "requirements": []}',
    }
    args = ["check", "--report-dir", str(tmp_path / "out")]
    for name, valid in files.items():
        path = tmp_path / name
        path.write_bytes(content if name == kind else valid)
        args += [f"--{name}", str(path)]
    return main(args)


@pytest.mark.parametrize("kind", ["requirements", "mapping", "results", "junit", "pack", "previous"])
def test_file_that_is_not_utf8_is_invalid_input(tmp_path, capsys, kind):
    assert _broken("none", b"", tmp_path) == 1  # the valid set is judged: one gap
    capsys.readouterr()
    assert _broken(kind, b"\xff\xfe\x00", tmp_path) == 2
    assert f"invalid: {tmp_path / kind}" in capsys.readouterr().err


def test_cells_that_would_shift_or_hide_a_value_are_errors(tmp_path):
    with pytest.raises(FormatError, match="line 2: more cells than columns"):
        load_requirements(write(tmp_path, "r.csv", "id,impact,likelihood,change,statement\nR-1,1,1,1,Safe, always\n"))
    with pytest.raises(FormatError, match="more than one column is named 'impact'"):
        load_requirements(write(tmp_path, "r.csv", "id,impact,impact,likelihood,change\nR-1,3,1,1,1\n"))
    jira = "id,impact,likelihood,change,Comment,Comment,\nR-1,1,1,1,a,b,\n"  # unused columns may repeat
    assert len(load_requirements(write(tmp_path, "r.csv", jira))) == 1


RESULTS_JSON = '{"schema": "evidence-results/0", "release": "r", "generated_at": "t", "results": [%s]}'
REPORT_JSON = '{"schema": "evidence-report/0", "requirements": %s}'


@pytest.mark.parametrize(
    ("kind", "content"),
    [
        ("requirements", "id,impact,likelihood,change\n" + "x" * 200_000 + ",1,1,1\n"),
        ("mapping", "columns = 'id'"),
        ("mapping", "[columns]\nid = 1"),
        ("mapping", "clause_separator = ''"),
        ("results", "[" * 200_000),
        ("results", RESULTS_JSON % '{"requirement": ["R-1"], "metric": "m", "value": 1}'),
        ("results", RESULTS_JSON % f'{{"requirement": "R-1", "metric": "m", "value": 1{"0" * 400}}}'),
        ("results", (RESULTS_JSON % "").replace('"r"', r'"\ud800"')),
        ("junit", '<?xml version="1.0" encoding="nope"?><testsuite/>'),
        ("pack", 'schema = "evidence-pack/0"\nclauses = ["x"]'),
        ("previous", '{"schema": "evidence-report/0"}'),
        ("previous", REPORT_JSON % '["R-1"]'),
        ("previous", REPORT_JSON % '[{"id": "R-1", "status": "pass"}]'),
        ("previous", REPORT_JSON % '[{"id": "R-1", "status": "pass", "value": 1, "metric": "m"}]'),
    ],
)
def test_malformed_file_is_invalid_input(tmp_path, capsys, kind, content):
    assert _broken(kind, content.encode(), tmp_path) == 2
    assert f"invalid: {tmp_path / kind}" in capsys.readouterr().err


def test_odd_clauses_in_the_previous_report_do_not_crash(tmp_path):
    old = '[{"id": "R-1", "status": "pass", "value": 1, "clauses": [1, {"a": 2}]}]'
    assert _broken("previous", (REPORT_JSON % old).encode(), tmp_path) == 1


def test_missing_previous_report_is_invalid_input(tmp_path, capsys):
    reqs = tmp_path / "r.csv"
    reqs.write_text("id,impact,likelihood,change\nR-1,1,1,1\n", encoding="utf-8")
    args = ["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "out")]
    assert main([*args, "--previous", str(tmp_path / "gone.json")]) == 2
    assert "gone.json" in capsys.readouterr().err


def test_very_long_release_name_still_gives_a_report(tmp_path):
    assert _broken("results", (RESULTS_JSON % "").replace('"r"', f'"{"9" * 500}"').encode(), tmp_path) == 1
    assert len(list((tmp_path / "out").iterdir())) == 3


def test_input_text_stays_on_its_own_output_line(tmp_path, capsys):
    """A CI service reads a line that starts with `::` as a command."""
    head = "id,statement,impact,likelihood,change\n"
    good, bad, junit = tmp_path / "good.csv", tmp_path / "bad.csv", tmp_path / "j.xml"
    good.write_text(head + 'REQ-1,s,1,1,1\n"R\n::a",s,1,1,1\n', encoding="utf-8")
    bad.write_text(head + '"R\n::b",s,x,1,1\n', encoding="utf-8")
    junit.write_text(
        '<testsuite><testcase name="REQ-1 a&#10;::c ##[d]"><failure/></testcase></testsuite>', encoding="utf-8"
    )
    assert main(["check", "--requirements", str(good), "--junit", str(junit)]) == 1
    assert main(["check", "--requirements", str(bad)]) == 2
    out = "\n".join(capsys.readouterr())
    assert all(x in out for x in ("::a", "::b", "::c", "[d]"))
    assert "##[" not in out
    assert not [line for line in out.splitlines() if line.lstrip().startswith("::")]


def test_message_never_starts_with_a_command(capsys):
    _say("  ::error::x")
    assert capsys.readouterr().out == "  : :error::x\n"


def test_csv_with_semicolons_as_excel_writes_it(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text(
        "id;statement;metric;comparator;threshold;rationale;impact;likelihood;change;clauses\n"
        'R-1;Fast, and safe;ms;<=;0.5;why;1;1;1;"a:1;a:2"\n',
        encoding="utf-8",
    )
    (req,) = load_requirements(p)
    assert (req.statement, req.threshold, req.clauses) == ("Fast, and safe", 0.5, ("a:1", "a:2"))
    p.write_text("\ufeff" + p.read_text(encoding="utf-8").replace("0.5", "0,5"), encoding="utf-8")
    with pytest.raises(FormatError, match="threshold is not a number: '0,5' .use a decimal point."):
        load_requirements(p)


def test_cra_clauses_have_their_own_titles():
    from snoutfox.formats import load_pack, resolve_pack

    titles = [c.title for c in load_pack(resolve_pack("cra")[0]).clauses]
    assert len(set(titles)) == len(titles) and max(map(len, titles)) <= 80


def test_files_and_reports_of_format_version_0_stay_readable(tmp_path, capsys):
    """Everything Snoutfox 0.x wrote or read keeps working in 1.x."""
    reqs = write(tmp_path, "r.csv", HEADER + "R-1,s,acc,>=,0.9,why,1,1,1,p:a\n")
    res = write(tmp_path, "res.json", RESULTS_JSON % '{"requirement": "R-1", "metric": "acc", "value": 1}')
    pack = write(
        tmp_path,
        "p.toml",
        'schema = "evidence-pack/0"\nid = "p"\ntitle = "t"\nstatus = "s"\nsource = "s"\n'
        '[[clauses]]\nid = "a"\nref = "r"\ntitle = "t"\n',
    )
    old = {"id": "R-1", "status": "fail", "value": 0.5, "metric": "acc", "comparator": ">=", "threshold": 0.9}
    prev = write(tmp_path, "prev.json", REPORT_JSON % json.dumps([old]))
    args = [
        "--requirements",
        reqs,
        "--results",
        res,
        "--pack",
        pack,
        "--previous",
        prev,
        "--report-dir",
        tmp_path / "o",
    ]
    assert '/0"' in res.read_text(encoding="utf-8") and '/0"' in prev.read_text(encoding="utf-8")
    assert main(["check", *map(str, args)]) == 0
    assert (
        json.loads((tmp_path / "o/evidence-r.json").read_text(encoding="utf-8"))["diff"]["changed"][0]["from"] == "fail"
    )


def test_report_format_version_1_keeps_its_fields(tmp_path):
    """Other tools read this file. A field may be added; removing or renaming one needs format version 2."""
    args = ["--requirements", REQS, "--results", RESULTS, "--pack", PACK, "--report-dir", tmp_path]
    main(["check", *map(str, args)])
    (path,) = tmp_path.glob("*.json")
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["schema"] == "evidence-report/1"
    assert report.keys() >= {
        *("schema", "tool", "generated_at", "release", "results_generated_at", "commit", "inputs", "summary"),
        *("requirements", "gaps", "clauses", "diff"),
    }
    assert set(report["summary"]) == {"pass", "fail", "no result", "untested"}
    assert report["inputs"][0].keys() >= {"role", "path", "sha256"}
    assert report["requirements"][0].keys() >= {
        *("id", "statement", "status", "value", "metric", "comparator", "threshold", "rationale", "risk", "clauses"),
        *("components", "tests_passed", "tests_failed", "tests_not_run", "failed_tests", "tests", "reason"),
    }
    assert report["clauses"][0].keys() >= {"id", "ref", "title", "pack", "pack_status", "requirements"}
