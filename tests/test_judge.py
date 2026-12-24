from pathlib import Path

import pytest

from snoutfox.cli import main
from snoutfox.formats import FormatError, load_mapping, load_requirements, load_results
from snoutfox.judge import FAIL, NO_RESULT, PASS, UNTESTED, judge, ranked_gaps
from snoutfox.junit import load_junit

ROOT = Path(__file__).resolve().parents[1]
RM = ROOT / "examples/rm-export"
HEADER = "id,statement,metric,comparator,threshold,rationale,impact,likelihood,change,clauses\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def results(tmp_path, items):
    import json

    return load_results(
        write(
            tmp_path,
            "res.json",
            json.dumps({"schema": "evidence-results/0", "release": "r", "generated_at": "t", "results": items}),
        )
    )


def junit(tmp_path, body):
    return write(tmp_path, "j.xml", f"<testsuite>{body}</testsuite>")


def test_mapping_reads_a_tool_export():
    reqs = load_requirements(RM / "requirements-export.csv", load_mapping(RM / "mapping.toml"))
    assert [r.id for r in reqs] == ["SRS-101", "SRS-102", "SRS-103"]
    assert reqs[0].measured and reqs[0].threshold == 100
    assert not reqs[1].measured and reqs[1].clauses == ("aia:art15",)


def test_mapping_defaults_and_jira_style_columns(tmp_path):
    csv_path = write(tmp_path, "jira.csv", "Issue key,Summary\nPROJ-1,Login works\n")
    mapping = load_mapping(
        write(
            tmp_path,
            "m.toml",
            '[columns]\nid = "Issue key"\nstatement = "Summary"\n[defaults]\nimpact = 2\nlikelihood = 2\nchange = 1\n',
        )
    )
    (req,) = load_requirements(csv_path, mapping)
    assert (req.id, req.statement, req.risk, req.measured) == ("PROJ-1", "Login works", 4, False)


def test_mapping_rejects_unknown_fields(tmp_path):
    with pytest.raises(FormatError, match="unknown field 'owner'"):
        load_mapping(write(tmp_path, "m.toml", '[columns]\nowner = "Assignee"\n'))


def test_partial_criterion_is_an_error(tmp_path):
    with pytest.raises(FormatError, match="all or none"):
        load_requirements(write(tmp_path, "r.csv", HEADER + "R-1,s,acc,>=,,why,1,1,1,\n"))


def test_junit_links_by_property_and_by_name(tmp_path):
    path = junit(
        tmp_path,
        '<testcase classname="a" name="t1"><properties>'
        '<property name="req" value="R-1"/></properties></testcase>'
        '<testcase classname="a" name="R-2 works"><failure/></testcase>'
        '<testcase classname="a" name="R-20 is not R-2x"><skipped/></testcase>',
    )
    cases = load_junit(path, {"R-1", "R-2"})
    assert [(c.outcome, c.requirements) for c in cases] == [("passed", ("R-1",)), ("failed", ("R-2",)), ("skipped", ())]


def test_junit_links_snake_case_test_names(tmp_path):
    # cargo-nextest style: classname is the binary, name is the test path; Rust names can't hold '-'
    path = junit(
        tmp_path,
        '<testcase classname="wm-gateway" name="core::wm_sec_03::replayed_counter_is_rejected"/>'
        '<testcase classname="wm-gateway" name="core::wm_sec_030::other"/>'
        '<testcase classname="x" name="test_wm_sec_03_in_a_longer_word"/>',
    )
    cases = load_junit(path, {"WM-SEC-03"})
    assert [c.requirements for c in cases] == [("WM-SEC-03",), (), ()]


def test_junit_rejects_other_xml(tmp_path):
    with pytest.raises(FormatError, match="not JUnit XML"):
        load_junit(write(tmp_path, "x.xml", "<html/>"), set())


def test_judge_statuses_and_ranking(tmp_path):
    reqs = load_requirements(
        write(
            tmp_path,
            "r.csv",
            HEADER
            + "M-PASS,s,acc,>=,0.9,why,1,1,1,\n"
            + "M-FAIL,s,acc,>=,0.9,why,3,3,3,\n"
            + "M-NONE,s,acc,>=,0.9,why,2,2,2,\n"
            + "T-PASS,s,,,,,1,1,1,\n"
            + "T-FAIL,s,,,,,2,1,1,\n"
            + "T-NONE,s,,,,,3,3,3,\n"
            + "M-TESTFAIL,s,acc,>=,0.9,why,1,1,1,\n",
        )
    )
    res = results(
        tmp_path,
        [
            {"requirement": "M-PASS", "metric": "acc", "value": 0.95},
            {"requirement": "M-FAIL", "metric": "acc", "value": 0.5},
            {"requirement": "M-TESTFAIL", "metric": "acc", "value": 0.99},
        ],
    )
    tests = load_junit(
        junit(
            tmp_path,
            '<testcase name="T-PASS ok"/><testcase name="T-FAIL a"/>'
            '<testcase name="T-FAIL b"><failure/></testcase>'
            '<testcase name="M-TESTFAIL check"><error/></testcase>',
        ),
        {r.id for r in reqs},
    )
    status = {v.requirement.id: v.status for v in judge(reqs, res, tests)}
    assert status == {
        "M-PASS": PASS,
        "M-FAIL": FAIL,
        "M-NONE": NO_RESULT,
        "T-PASS": PASS,
        "T-FAIL": FAIL,
        "T-NONE": UNTESTED,
        "M-TESTFAIL": FAIL,
    }
    order = [v.requirement.id for v in ranked_gaps(judge(reqs, res, tests))]
    assert order == ["M-FAIL", "T-NONE", "M-NONE", "T-FAIL", "M-TESTFAIL"]


def test_check_exit_codes(capsys, tmp_path):
    args = [
        "check",
        "--requirements",
        str(RM / "requirements-export.csv"),
        "--mapping",
        str(RM / "mapping.toml"),
        "--results",
        str(RM / "results.json"),
        "--junit",
        str(RM / "junit.xml"),
    ]
    assert main(args) == 1
    out = capsys.readouterr().out
    assert "1 pass, 1 fail, 0 no result, 1 untested" in out
    assert out.index("SRS-102") < out.index("SRS-103")
    ok = write(tmp_path, "r.csv", HEADER + "R-1,s,,,,,1,1,1,\n")
    tests = junit(tmp_path, '<testcase name="R-1 ok"/>')
    assert main(["check", "--requirements", str(ok), "--junit", str(tests)]) == 0


def test_result_for_unmeasured_requirement_is_rejected(capsys, tmp_path):
    reqs = write(tmp_path, "r.csv", HEADER + "R-1,s,,,,,1,1,1,\n")
    res = write(
        tmp_path,
        "res.json",
        '{"schema": "evidence-results/0", "release": "r", '
        '"generated_at": "t", "results": [{"requirement": "R-1", "metric": "m", "value": 1}]}',
    )
    assert main(["validate", "--requirements", str(reqs), "--results", str(res)]) == 2
    assert "no metric in the requirements" in capsys.readouterr().err


def test_pytest_plugin_writes_req_property(pytester):
    pytester.makepyfile("""
        import pytest
        @pytest.mark.req("REQ-9")
        def test_x():
            pass
    """)
    pytester.runpytest("--junitxml=out.xml")  # plugin auto-loads via its pytest11 entry point
    (case,) = load_junit(pytester.path / "out.xml", {"REQ-9"})
    assert case.requirements == ("REQ-9",) and case.outcome == "passed"


def test_failed_linked_tests_are_named(tmp_path, capsys):
    reqs = write(tmp_path, "r.csv", HEADER + "R-1,Safe,,,,,1,1,1,\n")
    cases = '<testcase classname="m" name="r-1 bad"><failure/></testcase><testcase classname="m" name="r-1 good"/>'
    xml = junit(tmp_path, cases)
    (v,) = judge(load_requirements(reqs), None, load_junit(xml, {"R-1"}))
    assert v.failed_tests == ("m::r-1 bad",)
    main(["check", "--requirements", str(reqs), "--junit", str(xml), "--report-dir", str(tmp_path)])
    assert "failed test: m::r-1 bad" in capsys.readouterr().out
    assert '"m::r-1 bad"' in (tmp_path / "evidence-unversioned.json").read_text()


def test_clauses_lists_the_ids_a_requirement_can_name(tmp_path, capsys):
    assert main(["clauses", "example-ai-act"]) == 0
    assert "aia:art15  Article 15: " in capsys.readouterr().out
    assert main(["clauses", "nope"]) == 2
    reqs = write(tmp_path, "r.csv", HEADER + "R-1,Safe,,,,,1,1,1,aia:art99\n")
    assert main(["validate", "--requirements", str(reqs), "--pack", "example-ai-act"]) == 2
    assert "snoutfox clauses" in capsys.readouterr().err
