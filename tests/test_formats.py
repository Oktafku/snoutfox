import json
import os
import sys
from pathlib import Path

import pytest

from snoutfox.cli import _say, main
from snoutfox.formats import (
    FormatError,
    cross_check,
    load_mapping,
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
    assert load_pack(str(PACK)) == pack  # as text, too, as for the other files


def test_requirement_problems_are_all_reported(tmp_path):
    p = write(tmp_path, "r.csv", HEADER + "R-1,s,m,=>,abc,,4,1,1,\n" + "R-1,s,,<=,1,why,1,1,1,\n")
    with pytest.raises(FormatError) as e:
        load_requirements(p)
    assert e.value.problems == [
        "line 2 (R-1): comparator must be one of ['<', '<=', '==', '>', '>=']",
        "line 2 (R-1): threshold is not a number: 'abc' (use a decimal point)",
        "line 2 (R-1): rationale is empty (every threshold needs a reason)",
        "line 2 (R-1): impact must be 1, 2 or 3, got '4'",
        "line 3 (R-1): duplicate id",
        "line 3 (R-1): metric, comparator and threshold go together (all or none)",
    ]
    assert str(e.value) == f"{p}: {'; '.join(e.value.problems)}"


@pytest.mark.parametrize("threshold", ["inf", "-inf", "nan"])
def test_a_limit_that_nothing_or_everything_meets_is_an_error(tmp_path, threshold):
    with pytest.raises(FormatError, match="threshold is not a number"):
        load_requirements(write(tmp_path, "r.csv", HEADER + f"R-1,s,m,<=,{threshold},why,1,1,1,\n"))


def test_a_file_without_requirements_is_an_error(tmp_path):
    with pytest.raises(FormatError, match="no requirements"):
        load_requirements(write(tmp_path, "r.csv", HEADER))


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


def test_results_problems_are_all_reported(tmp_path):
    items = [7, {"requirement": "R-1", "metric": "", "value": 1}, {"metric": "m", "value": 1}, {"value": "1"}]
    doc = {"schema": "evidence-results/9", "release": 1.0, "generated_at": "", "results": items}
    with pytest.raises(FormatError) as e:
        load_results(write(tmp_path, "res.json", json.dumps(doc)))
    assert e.value.problems == [
        "schema must be 'evidence-results/1'",
        "release is missing",
        "generated_at is missing",
        "results[0]: must be an object",
        "results[1]: requirement and metric are required",
        "results[2]: requirement and metric are required",
        "results[3]: value must be a finite number",
    ]


def test_cross_check_finds_mismatches(tmp_path):
    rows = "R-1,s,acc,>=,0.9,why,1,1,1,aia:art99\nR-3,s,,,,,1,1,1,aia:art15\n"
    reqs = load_requirements(write(tmp_path, "r.csv", HEADER + rows))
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
                        {"requirement": "R-3", "metric": "acc", "value": 1},
                        {"requirement": "R-3", "metric": "acc", "value": 1},
                        {"requirement": "R-1", "metric": "mae", "value": 1},
                        {"requirement": "R-1", "metric": "acc", "value": 1},
                        {"requirement": "R-2", "metric": "acc", "value": 1},
                    ],
                }
            ),
        )
    )
    assert cross_check(reqs, res, [load_pack(PACK)]) == [
        "R-3: has a result but no metric in the requirements",
        "R-3: has a result but no metric in the requirements",
        "R-1: result metric 'mae' does not match requirement metric 'acc'",
        "result for unknown requirement R-2",
        "R-1: more than one result in the same run",
        "R-3: more than one result in the same run",
        "R-1: clause 'aia:art99' is not in the loaded packs (list: `snoutfox clauses PACK`)",
    ]


@pytest.mark.parametrize("clauses", ["", "clauses = []", "clauses = 1"])
def test_pack_needs_clauses(tmp_path, clauses):
    head = 'schema = "evidence-pack/0"\nid = "x"\ntitle = "t"\nstatus = "draft"\nsource = "s"\n'
    with pytest.raises(FormatError, match="no clauses"):
        load_pack(write(tmp_path, "p.toml", head + clauses))


def test_pack_problems_are_all_reported(tmp_path):
    clause = '[[clauses]]\nid = "1"\nref = "r"\ntitle = "t"\n'
    head = 'schema = "evidence-pack/9"\nid = 1\ntitle = ""\nstatus = "draft"\n'
    incomplete = clause.replace('"1"', "2") + clause.replace('ref = "r"\n', "") + clause.replace('"t"', '""')
    with pytest.raises(FormatError) as e:
        load_pack(write(tmp_path, "p.toml", head + clause + clause + incomplete))
    assert e.value.problems == [
        "schema must be 'evidence-pack/1'",
        "id is missing",
        "title is missing",
        "source is missing",
        "clauses[1]: duplicate id '1'",
        *(f"clauses[{i}]: id, ref and title are required" for i in (2, 3, 4)),
    ]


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


def test_pack_argument_is_a_file_or_a_bundled_name(tmp_path, monkeypatch, capsys):
    from snoutfox.formats import resolve_pack

    monkeypatch.chdir(tmp_path)
    Path("cra").mkdir()  # a folder is no pack
    assert resolve_pack(str(PACK)) == (PACK, False)
    assert resolve_pack("cra")[1] is True
    assert main(["validate", "--requirements", str(REQS), "--pack", "no-such-pack"]) == 2
    assert "not a bundled pack (ai-act, cra, example-ai-act)" in capsys.readouterr().err


@pytest.mark.parametrize("packs", [("ai-act", "cra", "ai-act", "cra"), ("ai-act", "example-ai-act")])
def test_a_pack_that_is_given_twice_is_read_once(capsys, packs):
    """Two packs with the same clauses are both read: they were valid in 0.4.1, so they have to stay valid."""
    assert main(["validate", "--requirements", str(REQS), *(a for p in packs for a in ("--pack", p))]) == 0
    assert "2 clause pack(s)" in capsys.readouterr().out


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
    err = capsys.readouterr().err
    assert err.startswith(f"invalid: {tmp_path / kind}")
    assert "can't decode byte 0xff in position 0" in err or kind == "junit"  # XML names its encoding itself


@pytest.mark.parametrize("kind", ["requirements", "mapping", "results", "junit", "pack", "previous"])
def test_a_byte_order_mark_is_no_error(tmp_path, kind):
    """Some editors and tools on Windows write one at the start of a UTF-8 file."""
    assert _broken("none", b"", tmp_path) == 1
    assert _broken(kind, b"\xef\xbb\xbf" + (tmp_path / kind).read_bytes(), tmp_path) == 1


def test_cells_that_would_shift_or_hide_a_value_are_errors(tmp_path):
    with pytest.raises(FormatError, match="line 2: more cells than columns"):
        load_requirements(write(tmp_path, "r.csv", "id,impact,likelihood,change,statement\nR-1,1,1,1,Safe, always\n"))
    with pytest.raises(FormatError, match="more than one column is named 'impact'"):
        load_requirements(write(tmp_path, "r.csv", "id,impact,impact,likelihood,change\nR-1,3,1,1,1\n"))
    jira = "id,impact,likelihood,change,Comment,Comment,\nR-1,1,1,1,a,b,\n"  # unused columns may repeat
    assert len(load_requirements(write(tmp_path, "r.csv", jira))) == 1


def test_a_requirement_without_an_id_is_an_error(tmp_path):
    with pytest.raises(FormatError, match=r"line 3 \(no id\): id is empty"):
        load_requirements(write(tmp_path, "r.csv", "id,impact,likelihood,change\nR-1,1,1,1\n ,1,1,1\n"))


def test_an_open_quote_is_an_error(tmp_path):
    """Without the closing quote, the lines below it would be read as part of the cell."""
    rows = 'id,impact,likelihood,change,statement\nR-1,1,1,1,a\nR-2,1,1,1,"never closed\nR-3,3,3,3,c\nR-4,3,3,3,d\n'
    with pytest.raises(FormatError, match=r"line 3: not valid CSV: unexpected end of data .is a quote not closed\?."):
        load_requirements(write(tmp_path, "r.csv", rows))
    with pytest.raises(FormatError, match="line 1: not valid CSV"):
        load_requirements(write(tmp_path, "r.csv", '"id,impact,likelihood,change\nR-1,1,1,1\n'))


def test_errors_name_the_line_in_the_file(tmp_path):
    """Not the number of the row: a cell can hold a line break, and a line can be blank."""
    rows = 'id,impact,likelihood,change,statement\nR-1,1,1,1,"two\nlines"\n\nR-2,9,1,1,s\nR-3,1,1,1,s,extra\n'
    with pytest.raises(FormatError) as e:
        load_requirements(write(tmp_path, "r.csv", rows))
    assert [p.split(":")[0] for p in e.value.problems] == ["line 6", "line 5 (R-2)"]


def test_a_mapped_column_that_is_missing_is_an_error(tmp_path):
    """Else columns that got a new name in the tool would turn a measured requirement into one without a limit."""
    mapping = '[columns]\nid = "Key"\nmetric = "Metric"\ncomparator = "Op"\nthreshold = "Limit"\nrationale = "Why"\n'
    mapping += "[defaults]\nimpact = 1\nlikelihood = 1\nchange = 1\n"

    def load(header, default=""):
        export = write(tmp_path, "r.csv", f"{header}\nR-1,mae,<=,5,loop\n")
        return load_requirements(export, load_mapping(write(tmp_path, "m.toml", mapping + default)))[0]

    assert load("Key,Metric,Op,Limit,Why").threshold == 5
    with pytest.raises(FormatError, match="missing columns: Metric, Op, Limit"):
        load("Key,Metrics,Operator,Limits,Why")
    assert load("Key,Metric,Op,Limits,Why", "threshold = 7\n").threshold == 7  # that is what a default is for
    with pytest.raises(FormatError, match="more than one column is named 'Key'"):
        load("Key,Metric,Op,Limit,Why,Key")


@pytest.mark.parametrize("name", ["Threshold", " threshold", "THRESHOLD "])
def test_a_header_that_is_almost_a_known_column_is_an_error(tmp_path, name):
    rows = f"id,impact,likelihood,change,{name},Owner\nR-1,1,1,1,5,me\n"
    with pytest.raises(FormatError, match=f"column '{name}' must be written 'threshold'"):
        load_requirements(write(tmp_path, "r.csv", rows))
    both = rows.replace("Owner", "threshold").replace(",me", ",")  # an extra column, next to the right one
    assert not load_requirements(write(tmp_path, "r.csv", both))[0].measured
    mapping = load_mapping(write(tmp_path, "m.toml", '[columns]\nstatement = "Owner"\n'))  # an export has its own names
    assert not load_requirements(write(tmp_path, "r.csv", rows), mapping)[0].measured


@pytest.mark.parametrize("end", [b"\n", b"\r\n", b"\r"])
def test_lines_can_end_as_on_any_system(tmp_path, end):
    p = tmp_path / "r.csv"
    p.write_bytes(end.join([b"id;impact;likelihood;change;statement", b"R-1;1;1;1;a, b, c, d, e, f", b"R-2;9;1;1;"]))
    with pytest.raises(FormatError) as e:
        load_requirements(p)
    assert e.value.problems == ["line 3 (R-2): impact must be 1, 2 or 3, got '9'"]


RESULTS_JSON = '{"schema": "evidence-results/0", "release": "r", "generated_at": "t", "results": [%s]}'
REPORT_JSON = '{"schema": "evidence-report/0", "requirements": %s}'
ONLY = '[{"id": "R-1", "status": "pass", "value": 1, "metric": "m", %s}]'
INCOMPLETE = "requirements are missing or incomplete"


@pytest.mark.parametrize(
    ("kind", "content", "said"),
    [
        ("requirements", "", "missing columns: id, impact, likelihood, change"),
        (
            "requirements",
            "id,impact,likelihood,change\n" + "x" * 200_000 + ",1,1,1\n",
            "line 2: not valid CSV: field larger than field limit (131072)\n",
        ),
        ("mapping", "columns = id", "not valid TOML: Invalid value (at line 1, column 11)"),
        ("mapping", "columns = " + "[" * 200_000, "not valid TOML: "),
        ("mapping", "columns = 'id'", "columns and defaults must be tables"),
        ("mapping", "defaults = 1", "columns and defaults must be tables"),
        ("mapping", "[columns]\nid = 1", "column name for 'id' must be text"),
        ("mapping", "[defaults]\nowner = 'me'", "unknown field 'owner'"),
        ("mapping", "clause_separator = ''", "clause_separator must be text"),
        ("mapping", "clause_separator = 1", "clause_separator must be text"),
        ("results", "", "not valid JSON: Expecting value: line 1 column 1 (char 0)"),
        ("results", "[" * 200_000, "not valid JSON: "),
        ("results", "[]", "top level must be an object"),
        ("results", RESULTS_JSON.replace(', "results": [%s]', ""), "results must be a list"),
        (
            "results",
            RESULTS_JSON % '{"requirement": ["R-1"], "metric": "m", "value": 1}',
            "results[0]: requirement and metric are required",
        ),
        (
            "results",
            RESULTS_JSON % f'{{"requirement": "R-1", "metric": "m", "value": 1{"0" * 400}}}',
            "results[0]: value must be a finite number",
        ),
        ("results", (RESULTS_JSON % "").replace('"r"', r'"\ud800"'), "not valid JSON: "),
        ("junit", '<?xml version="1.0" encoding="nope"?><testsuite/>', "not valid XML: "),
        ("junit", '<?xml version="1.0" encoding="utf-7"?><testsuite/>', "not valid XML: "),
        ("pack", 'schema = "evidence-pack/0"\nclauses = ["x"]', "clauses[0]: id, ref and title are required"),
        ("previous", "[]", "not an 'evidence-report/1' report"),
        ("previous", '{"schema": ["evidence-report/0"], "requirements": []}', "not an 'evidence-report/1' report"),
        ("previous", '{"schema": "evidence-report/0"}', INCOMPLETE),
        ("previous", REPORT_JSON % '["R-1"]', INCOMPLETE),
        ("previous", REPORT_JSON % '[{"status": "pass", "value": 1}]', INCOMPLETE),
        ("previous", REPORT_JSON % '[{"id": 1, "status": "pass", "value": 1}]', INCOMPLETE),
        ("previous", REPORT_JSON % '[{"id": "R-1", "value": 1}]', INCOMPLETE),
        ("previous", REPORT_JSON % '[{"id": "R-1", "status": "pass"}]', INCOMPLETE),
        ("previous", REPORT_JSON % ONLY % '"comparator": "<="', INCOMPLETE),
        ("previous", REPORT_JSON % ONLY % '"threshold": 1', INCOMPLETE),
    ],
)
def test_malformed_file_is_invalid_input(tmp_path, capsys, kind, content, said):
    assert _broken(kind, content.encode(), tmp_path) == 2
    err = capsys.readouterr().err
    assert err.startswith(f"invalid: {tmp_path / kind}") and said in err


def test_odd_clauses_in_the_previous_report_do_not_crash(tmp_path):
    old = '[{"id": "R-1", "status": "pass", "value": 1, "clauses": [1, {"a": 2}]}]'
    assert _broken("previous", (REPORT_JSON % old).encode(), tmp_path) == 1


def test_missing_previous_report_is_invalid_input(tmp_path, capsys):
    reqs = tmp_path / "r.csv"
    reqs.write_text("id,impact,likelihood,change\nR-1,1,1,1\n", encoding="utf-8")
    args = ["check", "--requirements", str(reqs), "--report-dir", str(tmp_path / "out")]
    assert main([*args, "--previous", str(tmp_path / "gone.json")]) == 2
    assert "gone.json" in capsys.readouterr().err


@pytest.mark.parametrize(("release", "stem"), [("9" * 500, "9" * 100), ("Release 1.4/RC-2 (é)", "Release_1.4_RC-2_")])
def test_any_release_name_gives_a_file_name(tmp_path, release, stem):
    assert _broken("results", (RESULTS_JSON % "").replace('"r"', f'"{release}"').encode(), tmp_path) == 1
    assert {p.name for p in (tmp_path / "out").iterdir()} == {f"evidence-{stem}.{x}" for x in ("json", "md", "html")}


def test_text_that_can_not_be_written_is_invalid_input(tmp_path, capsys):
    """Linux passes on a byte that is not UTF-8 as a lone surrogate. No half-written report stays behind."""
    args = ["check", "--requirements", str(REQS), "--report-dir", str(tmp_path / "o"), "--commit", "a\udcff"]
    assert main(args) == 2
    assert "invalid: a file name or argument is not UTF-8: 'a\\udcff'" in capsys.readouterr().err
    assert not list(tmp_path.glob("o/*"))


# `printf '<testsuite/>' | sha256sum`
TESTSUITE_SHA256 = "55a2c4dabbdd641e56e0ce28262e1d43b8fff7534ced8580f39ba573eca56f2c"


def test_the_report_holds_the_fingerprint_of_each_input(tmp_path):
    junit = write(tmp_path, "j.xml", "<testsuite/>")
    main(["check", "--requirements", str(REQS), "--junit", str(junit), "--report-dir", str(tmp_path / "o")])
    (path,) = tmp_path.glob("o/*.json")
    assert json.loads(path.read_text(encoding="utf-8"))["inputs"][1]["sha256"] == TESTSUITE_SHA256


@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no /dev/fd")
def test_the_fingerprint_is_of_what_was_read(tmp_path):
    """A pipe, as in `--junit <(cat results.xml)`, is empty when it is read a second time."""
    args = ["check", "--report-dir", str(tmp_path / "o")]
    contents = {"requirements": b"id,impact,likelihood,change\nR-1,1,1,1\n", "junit": b"<testsuite/>"}
    for name, content in contents.items():
        out, into = os.pipe()
        os.write(into, content)
        os.close(into)
        args += [f"--{name}", f"/dev/fd/{out}"]
    assert main(args) == 1
    (path,) = tmp_path.glob("o/*.json")
    assert json.loads(path.read_text(encoding="utf-8"))["inputs"][1]["sha256"] == TESTSUITE_SHA256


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


@pytest.mark.parametrize("command", ["##[error]x", "##vso[task.setvariable variable=A]x", "##teamcity[buildStop]"])
def test_message_never_holds_a_command(capsys, command):
    _say(f"REQ-1: {command}")
    assert capsys.readouterr().out == f"REQ-1: ## {command[2:]}\n"


def test_message_holds_no_control_characters(capsys):
    _say("REQ-1 \x1b[2Jgood\x07 \x9b1mbold\t| é ✓")
    assert capsys.readouterr().out == "REQ-1  [2Jgood   1mbold | é ✓\n"


def test_csv_with_semicolons_as_excel_writes_it(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text(
        "id;statement;metric;comparator;threshold;rationale;impact;likelihood;change;clauses;component\n"
        'R-1;Fast, and safe;ms;<=;0.5;why;1;1;1;"a:1 ; ; a:2;";"Pump; ;Valve ;"\n',
        encoding="utf-8",
    )
    (req,) = load_requirements(p)
    assert (req.statement, req.threshold) == ("Fast, and safe", 0.5)
    assert (req.clauses, req.components) == (("a:1", "a:2"), ("Pump", "Valve"))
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
        *("requirements", "gaps", "unlinked_failed_tests", "clauses", "diff"),
    }
    assert set(report["summary"]) == {"pass", "fail", "no result", "untested"}
    assert report["inputs"][0].keys() >= {"role", "path", "sha256"}
    assert report["requirements"][0].keys() >= {
        *("id", "statement", "status", "value", "metric", "comparator", "threshold", "rationale", "risk", "clauses"),
        *("components", "tests_passed", "tests_failed", "tests_not_run", "failed_tests", "tests", "reason"),
        *("impact", "likelihood", "change", "value_source"),
    }
    assert report["clauses"][0].keys() >= {"id", "ref", "title", "pack", "pack_status", "requirements"}
