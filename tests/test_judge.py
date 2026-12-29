import json
import os
import re
import subprocess
import sys
import tracemalloc
from pathlib import Path

import pytest

from snoutfox.cli import main
from snoutfox.formats import FormatError, load_mapping, load_requirements, load_results
from snoutfox.judge import FAIL, NO_RESULT, PASS, UNTESTED, judge, ranked_gaps
from snoutfox.junit import _name_patterns, find_junit, load_junit

ROOT = Path(__file__).resolve().parents[1]
RM = ROOT / "examples/rm-export"
HEADER = "id,statement,metric,comparator,threshold,rationale,impact,likelihood,change,clauses\n"


def write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return p


def results(tmp_path, items):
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
        '<testcase classname="x" name="latest_wm_sec_03_in_a_longer_word"/>',
    )
    cases = load_junit(path, {"WM-SEC-03"})
    assert [c.requirements for c in cases] == [("WM-SEC-03",), (), ()]


def linked_by_name(tmp_path, name, *ids):
    (case,) = load_junit(junit(tmp_path, f'<testcase classname="suite" name="{name}"/>'), set(ids))
    return list(case.requirements)


@pytest.mark.parametrize(
    "name",
    [
        "TestLogin/REQ-1_rejects_a_replay",  # Go: t.Run("REQ-1 rejects a replay")
        "TestREQ_1_Rejects",
        "test_req_1_rejects_a_replay",
        "REQ_1_Rejects",  # GoogleTest
        "REQ-1.parser",
        "REQ-1. Rejects a replay",
        "REQ-1: rejects a replay",
        "REQ-1 3 replays",
    ],
)
def test_natural_test_names_link(tmp_path, name):
    assert linked_by_name(tmp_path, name, "REQ-1", "REQ-10") == ["REQ-1"]


@pytest.mark.parametrize(
    "name",
    [
        "REQ-1.1 child",
        "REQ-1-2 other",
        "REQ_1_2",
        "REQ_1_25",
        "REQ-10 other",
        "REQ-1a other",
        "REQ-1-B other",
        "REQ-1-SEC other",
        "REQ_1_B_other",
        "XREQ-1 other",
        "SUB-REQ-1 other",
        "AREQ_1_rejects",
        "NOTDISABLED_REQ_1_rejects",
    ],
)
def test_names_of_other_requirements_do_not_link(tmp_path, name):
    assert linked_by_name(tmp_path, name, "REQ-1") == []


def test_the_longer_known_id_wins(tmp_path):
    ids = ("REQ-1", "REQ-1-SEC", "SRS-1", "SRS-1.1")
    assert linked_by_name(tmp_path, "REQ-1-SEC works", *ids) == ["REQ-1-SEC"]
    assert linked_by_name(tmp_path, "test_req_1_sec_works", *ids) == []  # doubtful, and surely not REQ-1
    assert linked_by_name(tmp_path, "SRS-1.1 works", *ids) == ["SRS-1.1"]


def test_a_pass_does_not_link_to_ids_that_its_name_cannot_tell_apart(tmp_path, capsys):
    """One passed test made REQ-1, REQ_1 and req-1 pass, although it can only be about one of them."""
    ids = ("REQ-1", "REQ_1", "req-1", "REQ-2")

    def links(case):
        (c,) = load_junit(junit(tmp_path, case), set(ids))
        return c.requirements

    assert links('<testcase name="test_req_1_rejects"/>') == ()
    assert links('<testcase name="REQ-1 rejects"/>') == ()
    assert links('<testcase name="test_req_2_works"/>') == ("REQ-2",)
    assert links('<testcase name="REQ-1"><failure/></testcase>') == ("REQ-1", "REQ_1", "req-1")  # no failure is lost
    prop = '<properties><property name="{}" value="REQ_1"/></properties>'
    for name in ("req", "cmake_labels"):  # these are exact
        assert links(f'<testcase name="a">{prop.format(name)}</testcase>') == ("REQ_1",)

    rows = "REQ-1,Rejects,,,,,3,3,3,\nREQ_1,Shows,,,,,1,1,1,\nREQ-2,Works,,,,,1,1,1,\n"
    xml = junit(tmp_path, '<testcase classname="t" name="test_req_1"/><testcase classname="t" name="test_req_2"/>')
    assert check(tmp_path, "--junit", xml, reqs=rows) == 1
    out = capsys.readouterr().out
    assert "1 pass, 0 fail, 0 no result, 2 untested" in out
    assert out.endswith(
        "\n\nA test's name can't tell these IDs apart, because capital letters, '-' and '_' make no difference there.\n"
        "So a passed test doesn't count for any of them. Use @pytest.mark.req or a links file (--links):\n"
        "  REQ-1, REQ_1\n"
    )
    listed = write(tmp_path, "links.toml", '[links]\nREQ-1 = ["t::test_req_1"]\nREQ_1 = ["t::test_req_2"]')
    assert check(tmp_path, "--junit", xml, "--links", listed, reqs=rows + "REQ-3,Stops,,,,,1,1,1,\n") == 1
    out = capsys.readouterr().out  # they have their tests, REQ-2 still has the one it had, and only REQ-3 has none
    assert "3 pass, 0 fail, 0 no result, 1 untested" in out and "can't tell" not in out
    assert check(tmp_path, reqs=rows) == 1
    assert "can't tell" not in capsys.readouterr().out  # and here it is not about names


def test_an_id_without_letters_links_by_property_only(tmp_path):
    assert linked_by_name(tmp_path, "retries 3 times in 1.5 s on 4_2", "3", "1.5", "1", "4_2") == []
    assert linked_by_name(tmp_path, "login works", "LOGIN") == []  # nor does a plain word
    assert linked_by_name(tmp_path, "test_sec_login", "SEC_LOGIN") == ["SEC_LOGIN"]
    prop = '<testcase name="a"><properties><property name="req" value="3"/></properties></testcase>'
    (case,) = load_junit(junit(tmp_path, prop), {"3"})
    assert case.requirements == ("3",)


def test_an_id_of_one_letter_and_a_number_links_by_property_only(tmp_path):
    ids = ("V1", "V2", "S3", "F1", "V12")
    names = ("tests.api.v1.test_users", "test_v2_status_page", "test_s3_upload", "test_f1_score", "V1 works", "v12.api")
    for name in names:
        assert linked_by_name(tmp_path, name, *ids) == []
    prop = '<testcase name="a"><properties><property name="req" value="V1"/></properties></testcase>'
    (case,) = load_junit(junit(tmp_path, prop), {"V1"})
    assert case.requirements == ("V1",)
    assert linked_by_name(tmp_path, "test_sr12_works", "SR12") == ["SR12"]
    assert linked_by_name(tmp_path, "test_v_1_works", "V-1") == ["V-1"]
    assert linked_by_name(tmp_path, "test_v1_2_works", "V1-2") == ["V1-2"]
    assert linked_by_name(tmp_path, "test_2fa_1_works", "2FA-1") == ["2FA-1"]


def test_suite_names_and_cmake_labels_link(tmp_path):
    path = junit(
        tmp_path,
        '<testsuite name="REQ-1 login"><testcase classname="test" name="wrong password"/>'
        '<testsuite name="nested"><testcase classname="test" name="locked"><failure/></testcase></testsuite>'
        "</testsuite>"
        '<testcase classname="c" name="crypto"><properties>'
        '<property name="cmake_labels" value="slow;REQ-2"/></properties></testcase>'
        '<testcase classname="c" name="other"/>',
    )
    cases = load_junit(path, {"REQ-1", "REQ-2"})
    assert [(c.requirements, c.outcome) for c in cases] == [
        (("REQ-1",), "passed"),
        (("REQ-1",), "failed"),
        (("REQ-2",), "passed"),
        ((), "passed"),
    ]


def test_a_test_that_did_not_run_is_not_a_pass(tmp_path, capsys):
    reqs = write(tmp_path, "r.csv", HEADER + "R-1,s,,,,,1,1,1,\n")
    # GoogleTest writes DISABLED_ tests like this, without <skipped>
    for names in ('classname="R_1" name="DISABLED_Works"', 'classname="Login" name="DISABLED_R_1_Works"'):
        xml = junit(tmp_path, f'<testcase {names} status="notrun" result="suppressed"/>')
        assert main(["check", "--requirements", str(reqs), "--junit", str(xml)]) == 1
        assert "R-1: no metric, and its 1 linked test(s) count as not run" in capsys.readouterr().out


TAP = "TAP version 13\n1..3\nok 1 /a\nok 2 /b # SKIP needs root\nok 3 /c # skip\n"


def test_skips_inside_a_test_program_are_seen(tmp_path):
    def case(output, extra=""):
        (c,) = load_junit(
            junit(tmp_path, f'<testcase name="R-1">{extra}<system-out>{output}</system-out></testcase>'), {"R-1"}
        )
        return c.outcome, c.note

    assert case(TAP) == ("passed", "2 of 3 checks inside it were skipped")
    assert case("ok 1 /a # SKIP x\nok 2 - b # SKIP y") == ("skipped", "all 2 checks inside it were skipped")
    assert case("1..0 # SKIP no hardware") == ("skipped", "the whole program was skipped")
    assert case("ok 1 /a # SKIP x", "<failure/>")[0] == "failed"
    # other formats: named, but not judged
    assert case("3 tests, 3 skipped") == ("passed", "its output says '3 skipped'")
    assert (
        case("[  PASSED  ] 1 test.\n[  SKIPPED ] 12 tests, listed below:")[1]
        == "its output says '[  SKIPPED ] 12 tests'"
    )
    assert (
        case("[  PASSED  ] 9 tests.\n[  SKIPPED ] 1 test, listed below:")[1] == "its output says '[  SKIPPED ] 1 test'"
    )
    assert case("4 skipped\n12 tests, 12 skipped")[1] == "its output says '12 skipped'"  # the last one sums up
    assert case("9 passed, 0 skipped") == ("passed", "")
    assert case("ok 1 /a\nok then # skip\nlooks ok 1 # SKIP") == ("passed", "")


def test_a_check_that_says_not_ok_fails_the_program(tmp_path):
    """CTest goes by the exit code, so a program that prints `not ok` and exits with 0 is written as a pass."""

    def case(output):
        xml = junit(tmp_path, f'<testcase name="R-1" status="run"><system-out>{output}</system-out></testcase>')
        (c,) = load_junit(xml, {"R-1"})
        return c.outcome, c.note

    assert case("1..3\nok 1 - a\nnot ok 2 - b\nok 3 - c") == ("failed", "1 of 3 checks inside it failed (not ok)")
    assert case("1..2\nok 1 a # skip\nnot ok 2 b") == ("failed", "1 of 2 checks inside it failed (not ok)")
    assert case("ok 11 a\nnot ok 12 b") == ("failed", "1 of 2 checks inside it failed (not ok)")
    assert case("1..2\nok 1 a\nnot ok 2 b # TODO later")[0] == "passed"
    # TAP allows checks without a number. It asks for a plan, and only that shows that such a line is a check
    assert case("1..3\nok\nok - a\nnot ok - b") == ("failed", "1 of 3 checks inside it failed (not ok)")
    assert case("not ok\nok - b\n1..2") == ("failed", "1 of 2 checks inside it failed (not ok)")
    assert case("1..2\nok - a # SKIP no board\nok # SKIP no board")[0] == "skipped"
    assert case("ok - connected\nnot ok - trying again\nok 1 a") == ("passed", "")
    # in a subtest the indented lines are summed up by the line of their parent
    assert case("    not ok 1 - inner\n    1..1\nnot ok 1 - outer # TODO later\nok 2 - b")[0] == "passed"
    assert case("looks not ok 1\nnot ok, but no check")[0] == "passed"


CUT = "...\n[This part of the test output was removed since it exceeds the threshold of 1024 bytes.]\n"


@pytest.mark.parametrize(
    ("output", "outcome", "note"),
    [
        ("1..3\nok 1\nok 2", "failed", "its output shows 2 of 3 planned checks"),
        ("ok 1\nok 2\n1..3  # the plan can come last", "failed", "its output shows 2 of 3 planned checks"),
        ("1..3", "failed", "its output shows 0 of 3 planned checks"),
        ("1..3\nok 1\nBail out! no database", "failed", "its output says 'Bail out!'"),
        ("1..1\nok 1\nbail out!", "failed", "its output says 'bail out!'"),
        ("1..2\nok 1\nok 2\n1..2\nok 1", "failed", "its output shows 3 of 4 planned checks"),  # two programs
        ("1..2\nok 1\nok 2\n1..1\nok 1", "passed", ""),
        ("1..1\nok 1\nok 2", "passed", ""),  # more than planned: nothing is missing
        ("1..3 is a range\nok 1", "passed", ""),
        ("10.5\n1.25\n1..\nstep 1..3\nnot ok - trying again", "passed", ""),  # no plan, so no check
        ("10.0\n1.10", "passed", ""),
        ("1..%s\nok 1" % ("9" * 5000), "passed", ""),  # Python refuses to read such a number
        ("1..2\nok 1\nokay, done", "failed", "its output shows 1 of 2 planned checks"),
        ("1..2\nok 1 #skip no board\nokay\nok 2", "passed", "1 of 2 checks inside it were skipped"),
        # Only a word right after `#` marks a check, not one in its name
        ("1..1\nnot ok 1 - todo list is empty", "failed", "1 of 1 checks inside it failed (not ok)"),
        ("1..1\nok 1 - skips blank lines", "passed", ""),
        # The line of its parent sums a subtest up, but doesn't replace a line at the outer level
        ("1..1\n    1..2\n    ok 1\n    Bail out! expected\nok 1 - parent", "passed", ""),
        ("1..2\n    1..1\n    ok 1\nok 1 - parent", "failed", "its output shows 1 of 2 planned checks"),
        ("1..1\n\tok 1 # SKIP\nok 1 - parent", "passed", "1 of 2 checks inside it were skipped"),
        ("1..0", "skipped", "the whole program was skipped"),
        ("TAP version 13\n1..0 # nothing to test here", "skipped", "the whole program was skipped"),
        ("1..0\n1..1\nok 1", "passed", ""),
        # Two programs, the first one was skipped: that doesn't hide what happened to the second
        ("1..0 # SKIP no network\n1..2\nok 1\nnot ok 2", "failed", "1 of 2 checks inside it failed (not ok)"),
        ("1..0 # SKIP no network\n1..2\nok 1", "failed", "its output shows 1 of 2 planned checks"),
        ("TAP version 13\n1..0 # SKIP no network\n1..1\nok 1", "skipped", "the whole program was skipped"),
        ("1..2\nok 1 # SKIP\nok 2 # SKIP\nok - done", "skipped", "all 2 checks inside it were skipped"),
        ("1..2\nnot ok 1 # TODO\nok 2 # SKIP\nok - done", "skipped", "all 2 checks inside it were skipped"),
        ("1..1\nok 1 # SKIP\nok - done", "skipped", "all 1 checks inside it were skipped"),
        ("1..2\n    ok 1 # SKIP\n    ok 2 # SKIP\nok 1\nok 2", "passed", "2 of 4 checks inside it were skipped"),
        # CTest keeps the first 1,024 bytes of what a passed test printed
        ("1..60\nok 1\nok 2 - a" + CUT, "passed", "CTest cut its output, so a failed check in it may not show"),
        (
            "ok 1\nok 2 # SKIP\nok 3" + CUT.replace("[This part", "The rest"),
            "passed",
            "1 of 3 checks inside it were skipped; CTest cut its output, so a failed check in it may not show",
        ),
        ("1..60\n# a long comment" + CUT, "passed", "CTest cut its output, so a failed check in it may not show"),
        ("1..2\nok 1\nok 2\n# a long comment" + CUT, "passed", ""),
        ("1..60\nok 1\nBail out! no database\n" + CUT, "failed", "its output says 'Bail out!'"),
        ("a long log of a program that has no TAP" + CUT, "passed", ""),
    ],
)
def test_a_tap_program_that_broke_off_is_not_a_pass(tmp_path, output, outcome, note):
    """TAP says how many checks there are, so that a program can't stop early unseen. CTest goes by the exit code."""
    xml = junit(tmp_path, f'<testcase name="R-1" status="run"><system-out>{output}</system-out></testcase>')
    assert [(c.outcome, c.note) for c in load_junit(xml, {"R-1"})] == [(outcome, note)]


@pytest.mark.parametrize(
    ("output", "ran"),
    [
        ("[==========] 2 tests ran.\n[  PASSED  ] 0 tests.\n[  SKIPPED ] 2 tests, listed below:", False),
        ("[  PASSED  ] 1 test.\n[  SKIPPED ] 2 tests, listed below:", True),
        ("[==========] 0 tests from 0 test suites ran.\n[  PASSED  ] 0 tests.", False),
        ("test result: ok. 0 passed; 0 failed; 2 ignored; 0 measured; 0 filtered out; finished in 0.00s", False),
        ("test result: ok. 0 passed; 0 failed; 2 ignored; 0 measured; 0 filtered out", False),  # before Rust 1.50
        ("test result: ok. 0 passed; 0 failed;\n\ntest result: ok. 4 passed; 0 failed; 0 ignored;", True),
        ("sss\n-----\nRan 3 tests in 0.001s\n\nOK (skipped=3)", False),
        ("Ran 3 tests in 0.001s\n\nOK (skipped=2)", True),
        ("Ran 1 test in 0.000s\n\nOK (skipped=1)", False),
        ("Ran 12 tests in 0.001s\n\nOK (skipped=12)", False),
        ("Ran 3 tests in 0.001s\n\nOK", True),
        ("Ran 0 tests in 0.000s\n\nOK", False),
        ("============ 3 skipped in 0.01s ============", False),
        ("======= 1 passed, 3 skipped in 0.01s =======", True),
        ("1 passed, 3 skipped in 0.01s", True),
        ("??2 passed??, 1 skipped in 0.01s", True),
        ("[NON-XML-CHAR-0x1B][32m[NON-XML-CHAR-0x1B][1m2 passed[NON-XML-CHAR-0x1B][0m, 1 skipped in 0.01s", True),
        ("3 skipped in 0.01s\n2 passed in 0.02s", True),
        ("1 failed, 3 skipped in 0.01s", True),
        ("3 skipped, 1 xfailed in 0.01s", True),
        ("3 skipped, 1 xpassed in 0.01s", True),
        ("3 skipped, 1 error in 0.01s", True),
        ("3 deselected in 0.01s", False),
        ("[NON-XML-CHAR-0x1B][33m== [NON-XML-CHAR-0x1B][33m3 skipped[NON-XML-CHAR-0x1B][0m in 0.01s ==", False),
        ("\\x1b[33m== \\x1b[33m\\x1b[1m3 skipped\\x1b[0m\\x1b[33m in 0.01s\\x1b[0m", False),
        ("[  PASSED  ] 0 test(s).\n[  SKIPPED ] 2 test(s), listed below:", False),
        ("[  PASSED  ] 1 test(s).\n[  SKIPPED ] 2 test(s), listed below:", True),
        ("[33m====== [33m[1m3 skipped[0m[33m in 0.01s[0m[33m ======[0m", False),
        ("[32m====== [32m[1m1 passed[0m, [33m3 skipped[0m[32m in 0.01s[0m", True),
        ("3 skipped, 1 warning in 0.01s", False),
        ("Tests run: 3, Failures: 0, Errors: 0, Skipped: 3", False),
        ("Tests run: 12, Failures: 0, Errors: 0, Skipped: 12", False),
        ("Tests run: 3, Failures: 0, Errors: 0, Skipped: 1, Time elapsed: 0.1 s", True),
        ("[doctest] test cases:  0 |  0 passed | 0 failed | 5 skipped", False),
        ("test cases: 2 | 2 skipped\nassertions: - none -", False),
        ("test cases: 12 | 12 skipped\nassertions: - none -", False),
        ("test cases:  3 |  1 passed | 2 skipped\nassertions: 10 | 10 passed", True),  # Catch2 lines them up
        ("test cases: 14 | 12 passed | 2 skipped", True),
        ("No tests ran", False),
        ("ok 1 - a # TODO not written\nok 2 - b # SKIP", False),
        ("not ok 1 - a # TODO not written\nok 2 - b", True),
        ("ok 1 - a\nRan 0 tests in 0.000s\n\nOK", True),  # the check ran
        ("3 tests, 3 skipped", True),  # no known summary: quoted, not judged
    ],
)
def test_a_program_that_ran_nothing_is_not_a_pass(tmp_path, output, ran):
    for tag in ("system-out", "system-err"):
        (case,) = load_junit(junit(tmp_path, f"<testcase name='R-1'><{tag}>{output}</{tag}></testcase>"), {"R-1"})
        assert case.outcome == ("passed" if ran else "skipped")


@pytest.mark.parametrize("escape", ["[NON-XML-CHAR-0x1B]", "\\x1b", "?", ""])  # CTest, Meson, Bazel, others
def test_a_check_in_colour_is_read(tmp_path, escape):
    output = f"1..1\n{escape}[1;31mnot ok 1 - a{escape}[0m"
    (case,) = load_junit(junit(tmp_path, f"<testcase><system-out>{output}</system-out></testcase>"), set())
    assert (case.outcome, case.note) == ("failed", "1 of 1 checks inside it failed (not ok)")


@pytest.mark.parametrize(
    "output",
    [
        "running 1 test\ntest result: FAILED. 0 passed; 1 failed; 0 ignored; 0 measured; finished in 0.03s",  # Rust
        "[  PASSED  ] 0 tests.\n[  FAILED  ] 1 test, listed below:",  # GoogleTest
    ],
)
def test_a_failed_test_is_not_said_to_have_run_nothing(tmp_path, output):
    failed = f"<testcase name='a'><failure/><system-out>{output}</system-out></testcase>"
    assert [(c.outcome, c.note) for c in load_junit(junit(tmp_path, failed), set())] == [("failed", "")]


def outcomes(tmp_path, xml, *ids):
    return [(c.outcome, c.requirements) for c in load_junit(write(tmp_path, "j.xml", xml), set(ids))]


def test_jest_todo_is_not_a_pass(tmp_path, capsys):
    # as jest-junit 17 writes it: four tests listed, three counted
    xml = """<testsuites name="jest tests" tests="3"><testsuite name="login" skipped="1" tests="3">
      <testcase name="REQ-1 rejects" time="0.002"></testcase>
      <testcase name="REQ-2 to do" time="0">
      </testcase>
      <testcase name="REQ-3 hardware" time="0"><skipped/></testcase>
      <testcase name="REQ-4 fast" time="0.001"></testcase></testsuite></testsuites>"""
    assert [o for o, _ in outcomes(tmp_path, xml, "REQ-1")] == ["passed", "skipped", "skipped", "passed"]
    other_tool = xml.replace("jest tests", "all")  # doctest and Catch2 count assertions in `tests`
    assert outcomes(tmp_path, other_tool, "REQ-2")[1] == ("passed", ("REQ-2",))
    counted = xml.replace('tests="3">\n', 'tests="4"><properties/>\n')
    assert outcomes(tmp_path, counted, "REQ-2")[1] == ("passed", ("REQ-2",))
    assert check(tmp_path, "--junit", write(tmp_path, "j.xml", xml), reqs="REQ-2,s,,,,,1,1,1,\n") == 1
    assert "not run: ::REQ-2 to do: its suite lists tests it doesn't count" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("status", "outcome"),
    [("run", "passed"), ("PASSED", "passed"), ("failed", "failed"), ("Error", "failed"), ("not_run", "skipped")]
    + [(s, "passed") for s in ("", "pass", "ok", "Success", "completed", "true")]  # `true`: Gatling
    + [(s, "passed") for s in ("successful", "succeeded")]
    + [(s, "failed") for s in ("fail", "Failure", "broken")]
    + [(s, "skipped") for s in ("skipped", "Ignored", "pending", "undefined", "Inconclusive")]
    + [(s, "skipped") for s in ("untested", "blocked", "a word of a new tool")],
)
def test_status_attribute_counts_without_a_child_element(tmp_path, status, outcome):
    assert outcomes(tmp_path, f'<testsuite><testcase name="R-1" status="{status}"/></testsuite>') == [(outcome, ())]
    assert outcomes(tmp_path, f'<testsuite><testcase name="R-1" result="{status}"/></testsuite>') == [(outcome, ())]


def test_a_word_that_does_not_mean_passed_is_quoted(tmp_path, capsys):
    assert check(tmp_path, "--junit", junit(tmp_path, '<testcase name="R-1" status="Untested"/>')) == 1  # Behave
    assert "not run: ::R-1: the result file says 'Untested'" in capsys.readouterr().out


def test_a_googletest_that_skipped_itself_is_not_a_pass(tmp_path):
    xml = """<testsuite><testcase name="REQ_1_a" status="run" result="skipped" classname="Replay"/>
      <testcase name="REQ_1_b" status="run" result="completed" classname="Replay"/>
      <testcase name="DISABLED_c" status="notrun" result="suppressed" classname="Replay"/></testsuite>"""  # 1.10
    assert [o for o, _ in outcomes(tmp_path, xml, "REQ-1")] == ["skipped", "passed", "skipped"]


# as Qt Test 5.15 writes it: a skipped test has no `result`, and `errors` counts messages of any kind
QT5 = """<testsuite errors="4" failures="0" tests="5" name="Replay">
  <properties><property value="5.15.13" name="QTestVersion"/></properties>
  <testcase result="pass" name="initTestCase"/>
  <testcase name="req_1_rejects_old_counter"><!-- message="needs the secure element" type="skip" --></testcase>
  <testcase result="pass" name="req_2_accepts_new_counter"><!-- message="key set" type="qdebug" --></testcase>
  <testcase result="xfail" name="req_3_after_reboot"><!-- message="known bug" type="info" --></testcase>
  <testcase result="pass" name="cleanupTestCase"/></testsuite>"""


def test_qt_5_skips_and_known_failures_are_not_a_pass(tmp_path):
    cases = load_junit(write(tmp_path, "j.xml", QT5), {"REQ-1", "REQ-3"})
    found = {c.requirements[0]: (c.outcome, c.note) for c in cases if c.requirements and c.name.startswith("::req")}
    assert found == {
        "REQ-1": ("skipped", "the result file gives no result for it"),
        "REQ-3": ("failed", "it is marked as known to fail"),
    }


def test_qt_5_messages_are_not_failures(tmp_path):
    xml = QT5.replace(' result="xfail"', ' result="pass"')
    assert [o for o, _ in outcomes(tmp_path, xml, "REQ-2")] == ["passed", "skipped", "passed", "passed", "passed"]
    lost = xml.replace('failures="0"', 'failures="1"')
    assert outcomes(tmp_path, lost, "REQ-2")[-1] == ("failed", ("REQ-2",))
    failed = xml.replace('<!-- message="needs the secure element" type="skip" -->', "<failure/>")
    assert outcomes(tmp_path, failed, "REQ-1")[1] == ("failed", ("REQ-1",))


def test_a_failure_that_only_the_suite_reports_is_not_lost(tmp_path, capsys):
    ok = '<testcase name="R-2 works" time="1"/><testcase name="R-1 works" time="1"/>'
    for suite in (
        f'<testsuite name="s" tests="2" failures="0" errors="1">{ok}</testsuite>',
        f'<testsuite name="s" tests="2" failures="1" errors="0">{ok}</testsuite>',
        f'<testsuite name="s"><error message="set-up failed"/>{ok}</testsuite>',
        f'<testsuite name="s"><failure message="tear-down failed"/>{ok}</testsuite>',
    ):
        passed = [("passed", ("R-2",)), ("passed", ("R-1",))]
        assert outcomes(tmp_path, suite, "R-1", "R-2") == [*passed, ("failed", ("R-1", "R-2"))]
    assert check(tmp_path, "--junit", tmp_path / "j.xml") == 1
    assert "failed test: s::(suite): the suite reports a failure" in capsys.readouterr().out
    both = '<testsuite name="s"><error message="tear-down"/><testcase name="R-1"><failure/></testcase></testsuite>'
    assert outcomes(tmp_path, both, "R-1") == [("failed", ("R-1",)), ("failed", ("R-1",))]
    shown = '<testsuite failures="3"><testcase name="R-1"><failure/></testcase></testsuite>'
    assert outcomes(tmp_path, f"<testsuites failures='3'>{shown}</testsuites>", "R-1") == [("failed", ("R-1",))]


@pytest.mark.parametrize(
    ("printed", "note"),
    [
        ("<system-out>1..3\nok 1 - REQ-1 starts</system-out>", "its output shows 1 of 3 planned checks"),
        ("<system-out>ok 1 - REQ-1 starts\nBail out! no board</system-out>", "its output says 'Bail out!'"),
        (
            "<system-out>ok 1 - REQ-1 starts</system-out>"
            "<system-err>\n(test program exited with status code -11)</system-err>",
            "its output says '(test program exited with status code -11)'",
        ),
        (
            "<system-out>ok 1 - REQ-1 starts</system-out>"
            "<system-err>\n(test program exited with status code 3)</system-err>",
            "its output says '(test program exited with status code 3)'",
        ),
        ("<system-out>1..1\nok 1 - REQ-1 starts</system-out><system-err/>", None),
        ("<system-out>1..1\nok: REQ-1 starts</system-out>", None),  # Meson takes that for a check, too
    ],
)
def test_a_tap_program_that_broke_off_in_meson_is_not_a_pass(tmp_path, printed, note):
    """Meson says ERROR on the command line, but its file has one passed test for each check that ran."""
    case = '<testcase name="1 - REQ-1 starts" classname="t.t:tap"/>'
    xml = f'<testsuites><testsuite name="t.t:tap" tests="1" errors="0">{case}{printed}</testsuite></testsuites>'
    found = load_junit(write(tmp_path, "j.xml", xml), {"REQ-1"})
    assert [(c.outcome, c.note) for c in found] == [("passed", "")] + ([("failed", note)] if note else [])
    assert {c.requirements for c in found} == {("REQ-1",)}
    # A failed check explains the exit code, and it is in the file
    failed = xml.replace("</testsuite>", '<testcase name="2" classname="t.t:tap"><failure/></testcase></testsuite>')
    assert outcomes(tmp_path, failed, "REQ-1") == [("passed", ("REQ-1",)), ("failed", ())]


@pytest.mark.parametrize(
    ("plan", "note"),
    [
        ("1..2", None),
        ("1..02", None),
        ("# no plan\n10.5\n1.25\n1..", None),
        ("1..2\n    1..1", None),  # a subtest has its own
        ("1..1\nopening the port looks ok", "its plan 1..1 doesn't fit the 2 checks that ran"),
        ("1..1\n1..1", "its output has 2 plans"),
        ("1..0 # SKIP no board\n1..2", "its output has 2 plans"),
        ("1..%s" % ("9" * 5000), "its plan 1..999999999 doesn't fit the 2 checks that ran"),
    ],
)
def test_a_plan_that_does_not_fit_is_an_error_in_meson(tmp_path, plan, note):
    """Meson says ERROR on the command line. If the program then crashes, the file has no trace of that at all."""
    cases = "".join(f'<testcase name="{n} - REQ-1" classname="t.t:tap"/>' for n in (1, 2))
    # A known failure (# TODO) has no <failure/> in Meson's file
    printed = f"<system-out>{plan}\nok 1 - REQ-1\nnot ok 2 - REQ-1 # TODO</system-out>"
    xml = f'<testsuite name="t.t:tap" tests="2" errors="0">{cases}{printed}</testsuite>'
    found = load_junit(write(tmp_path, "j.xml", xml), {"REQ-1"})
    assert [(c.outcome, c.note) for c in found if c.outcome != "passed"] == ([("failed", note)] if note else [])
    # Meson looks for checks and plans only in there, not in what the program writes to stderr
    logged = xml.replace("</testsuite>", "<system-err>1..3 items read\nok then</system-err></testsuite>")
    assert load_junit(write(tmp_path, "j.xml", logged), {"REQ-1"}) == found
    # Only Meson writes tests like that: a number, the suite's name, no time. Elsewhere, a test can start programs
    for meson, other in (
        ('name="2 -', 'name="two'),
        ('classname="t.t:tap"', 'classname="C"'),
        ('tap"/>', 'tap" time="0"/>'),
    ):
        for count in (1, -1):  # one test, or all of them
            assert {o for o, _ in outcomes(tmp_path, xml.replace(meson, other, count))} == {"passed"}
    assert outcomes(tmp_path, xml.replace(cases, "").replace(plan, "1..9 are free").replace("ok ", "# ")) == []


@pytest.mark.parametrize(
    ("numbers", "note"),
    [
        ((1, 2), None),
        ((2, 1), None),
        (range(1, 11), None),
        ((1, 3), "its checks are numbered up to 3, but 2 ran"),
        ((2,), "its checks are numbered up to 2, but 1 ran"),
        ((1, 1), "its checks are numbered up to 1, but 2 ran"),
        ((1, "9" * 5000), "its checks are numbered up to 999999999, but 2 ran"),  # Python refuses to read such a number
    ],
)
def test_a_missing_check_number_is_an_error_in_meson(tmp_path, numbers, note):
    cases = "".join(f'<testcase name="{n} - REQ-1" classname="t.t:tap"/>' for n in numbers)
    printed = "\n".join(f"ok {n} - REQ-1" for n in numbers)
    xml = f'<testsuite name="t.t:tap" tests="2">{cases}<system-out>{printed}</system-out></testsuite>'
    found = load_junit(write(tmp_path, "j.xml", xml), {"REQ-1"})
    assert [(c.outcome, c.note) for c in found if c.outcome != "passed"] == ([("failed", note)] if note else [])
    # Without a line `ok` for each test, a number is just the start of a name: "3 retries are enough"
    assert {o for o, _ in outcomes(tmp_path, xml.replace("ok ", "OK ", 1))} == {"passed"}


# as Bazel's generate-xml.sh writes a program that writes no XML file itself
BAZEL = """<testsuites>
  <testsuite name="x/req_1_test" tests="1" failures="0" errors="0">
    <testcase name="x/req_1_test" status="run" duration="1" time="1"></testcase>
      <system-out>
Generated test.log (if the file is not UTF-8, then this may be unreadable):
<![CDATA[Executing tests from //x:req_1_test
-----------------------------------------------------------------------------
{}]]>
      </system-out>
    </testsuite>
</testsuites>"""


@pytest.mark.parametrize(
    ("output", "outcome", "note"),
    [
        ("1..3\nok 1\nok 2\nok 3", "passed", ""),
        ("1..2\n?[32mok 1?[0m\n?[32mok 2?[0m", "passed", ""),  # Bazel writes `?` for a character that XML can't hold
        ("1..3\nok 1\nok 2", "failed", "its output shows 2 of 3 planned checks"),
        ("1..2\nok 1\nnot ok 2", "failed", "1 of 2 checks inside it failed (not ok)"),
        ("1..0 # SKIP no device", "skipped", "the whole program was skipped"),
        ("Ran 0 tests in 0.000s\n\nOK", "skipped", "its output says that no test ran"),
    ],
)
def test_bazel_writes_the_output_of_a_program_next_to_its_test(tmp_path, output, outcome, note):
    found = load_junit(write(tmp_path, "j.xml", BAZEL.format(output)), {"REQ-1"})
    assert [(c.outcome, c.requirements, c.note) for c in found] == [(outcome, ("REQ-1",), note)]


def test_a_program_that_a_test_starts_can_have_more_checks_than_the_suite_has_tests(tmp_path):
    """Gradle writes everything that the tests of a class printed next to them."""
    both = '<testcase name="a" classname="C"/><testcase name="b" classname="C"/>'
    xml = f'<testsuite name="C" tests="2">{both}<system-out>1..3\nok 1\nok 2\nok 3{{}}</system-out></testsuite>'
    assert [o for o, _ in outcomes(tmp_path, xml.format(""))] == ["passed", "passed"]
    assert [o for o, _ in outcomes(tmp_path, xml.format("\n1..1"))] == ["passed", "passed", "failed"]


def test_a_parent_whose_subtests_were_all_skipped_is_not_a_pass(tmp_path):
    def go(*children, parent=""):
        cases = "".join(f'<testcase classname="p" name="TestREQ_1/{n}">{x}</testcase>' for n, x in children)
        return f'<testsuite><testcase classname="p" name="TestREQ_1">{parent}</testcase>{cases}</testsuite>'

    skip = ("a", "<skipped/>")
    assert outcomes(tmp_path, go(skip, ("b", "<skipped/>")), "REQ-1")[0] == ("skipped", ("REQ-1",))
    assert load_junit(tmp_path / "j.xml", {"REQ-1"})[0].note == "all its subtests were skipped"
    assert outcomes(tmp_path, go(skip, parent="<failure/>"), "REQ-1")[0] == ("failed", ("REQ-1",))
    assert outcomes(tmp_path, go(skip).replace("TestREQ_1/a", "TestREQ_10/a"), "REQ-1")[0] == ("passed", ("REQ-1",))
    assert outcomes(tmp_path, go(skip, ("b", "")), "REQ-1")[0] == ("passed", ("REQ-1",))
    assert outcomes(tmp_path, go(), "REQ-1")[0] == ("passed", ("REQ-1",))
    partly = write(tmp_path, "j.xml", go(skip, ("b", "")))
    assert load_junit(partly, {"REQ-1"})[0].note == "1 of its 2 subtests were skipped"
    deep = go(("group", ""), ("group/x", "<skipped/>"))
    assert [o for o, _ in outcomes(tmp_path, deep, "REQ-1")] == ["skipped"] * 3


def test_each_reason_to_doubt_a_result_is_named(tmp_path):
    printed = "<system-out>9 passed, 3 skipped</system-out>"
    xml = junit(
        tmp_path,
        f'<testcase name="a" status="notrun" result="suppressed">{printed}</testcase>'
        f'<testcase name="b"><flakyFailure/><flakyError/>{printed}</testcase>'
        f'<testcase name="c" assertions="0">{printed}</testcase>',
    )
    assert [(c.outcome, c.note) for c in load_junit(xml, set())] == [
        ("skipped", "the result file says 'notrun'; its output says '3 skipped'"),
        ("passed", "it passed only after 2 failed run(s); its output says '3 skipped'"),
        ("passed", "it checked nothing that the test tool counted; its output says '3 skipped'"),
    ]


def test_missing_and_odd_attributes_do_not_crash(tmp_path):
    case = '<testcase><properties><property name="cmake_labels"/></properties></testcase>'
    suites = f'<testsuite tests="?" errors="?"><error/>{case}</testsuite><testsuite/>'
    suites += '<testsuite tests="0" failures="?"><testcase/></testsuite>'
    xml = write(tmp_path, "j.xml", f'<testsuites name="jest tests">{suites}</testsuites>')
    passed = ("::", "passed", ())
    found = [(c.name, c.outcome, c.requirements) for c in load_junit(str(xml), {"R-1"})]
    assert found == [passed, passed, ("::(suite)", "failed", ())]


def test_a_known_failure_is_a_failure(tmp_path):
    pytest_xfail = '<testcase name="R-1 b"><skipped type="pytest.xfail" message="known bug"/></testcase>'
    playwright = '<testcase name="R-1 b"><properties><property name="fail" value=""/></properties></testcase>'
    for case in (pytest_xfail, playwright):
        xml = f'<testsuite><testcase name="R-1 a"/>{case}</testsuite>'
        assert outcomes(tmp_path, xml, "R-1") == [("passed", ("R-1",)), ("failed", ("R-1",))]


def test_many_files_build_the_name_patterns_once(tmp_path):
    ids = {f"REQ-{i}" for i in range(20)}
    _name_patterns.cache_clear()
    for name in ("a.xml", "b.xml"):
        load_junit(write(tmp_path, name, '<testsuite><testcase name="REQ-1"/></testsuite>'), set(ids))
    assert _name_patterns.cache_info().misses == 1


@pytest.mark.parametrize(
    "xml",
    [
        '<testsuite name="s"><testcase classname="t" name="%s"/></testsuite>' % ("/" * 20_000),
        '<testsuite name="%s"><testcase classname="t" name="n"/></testsuite>' % ("$" * 20_000),
    ],
    ids=["slashes", "dollars"],
)
def test_a_long_name_does_not_fill_the_memory(tmp_path, xml):
    path = write(tmp_path, "j.xml", xml)
    tracemalloc.start()
    load_junit(path, {"R-1"})
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 5_000_000  # it was 200 MB: every start of the name was kept


def test_a_test_without_assertions_is_not_a_pass_where_the_tool_counts_them(tmp_path):
    empty = '<testcase name="R-1 b" assertions="0"/>'
    counted = f'<testsuite><testcase name="R-1 a" assertions="2"/>{empty}</testsuite>'  # PHPUnit, Boost.Test
    assert [o for o, _ in outcomes(tmp_path, counted)] == ["passed", "skipped"]
    assert [o for o, _ in outcomes(tmp_path, f"<testsuites>{counted}</testsuites>")] == ["passed", "skipped"]
    stopped = counted.replace(empty, empty.replace("/>", "><error/></testcase>"))  # before its first assertion
    assert [o for o, _ in outcomes(tmp_path, stopped)] == ["passed", "failed"]
    # all 0: the checks may come from a library that the tool doesn't count, so it is only noted
    (case,) = load_junit(junit(tmp_path, empty), {"R-1"})
    assert case.outcome == "passed" and "checked nothing" in case.note


def test_a_nested_class_name_does_not_link_the_outer_class(tmp_path):
    xml = """<testsuite name="PumpTest$REQ_2_Pressure"><testcase name="startsUp" classname="PumpTest"/>
      <testcase name="closes" classname="PumpTest$REQ_2_Pressure"><skipped/></testcase></testsuite>"""  # Surefire
    assert outcomes(tmp_path, xml, "REQ-2") == [("passed", ()), ("skipped", ("REQ-2",))]
    outer = '<testcase name="startsUp" classname="PumpTest"/>'
    assert outcomes(tmp_path, f'<testsuite name="PumpTest$REQ_2_Pressure">{outer}</testsuite>', "REQ-2") == [
        ("passed", ())
    ]
    two_levels = xml.replace("PumpTest$REQ_2_Pressure", "PumpTest$A$REQ_2_P").replace("PumpTest$A", "REQ-2 p", 1)
    assert outcomes(tmp_path, two_levels, "REQ-2")[0] == ("passed", ())
    display_name = xml.replace('name="PumpTest$REQ_2_Pressure"', 'name="REQ-2 pressure"', 1)
    assert outcomes(tmp_path, display_name, "REQ-2") == [("passed", ()), ("skipped", ("REQ-2",))]
    nested = '<testcase name="closes" classname="PumpTest$Pressure"/>'  # no test of the outer class
    nested += nested.replace("Pressure", "PressureHigh")  # and this one is not inside the first
    assert outcomes(tmp_path, f'<testsuite name="REQ-2">{nested}</testsuite>', "REQ-2") == [("passed", ("REQ-2",))] * 2
    other_class = xml.replace("PumpTest$REQ_2_Pressure", "REQ_2_Pressure")
    assert outcomes(tmp_path, other_class, "REQ-2") == [("passed", ()), ("skipped", ("REQ-2",))]


def test_a_suite_that_failed_before_its_tests_fails_the_requirement_it_names(tmp_path):
    xml = '<testsuites><testsuite name="REQ-5 group" tests="0" errors="1"/></testsuites>'
    assert outcomes(tmp_path, xml, "REQ-5") == [("failed", ("REQ-5",))]


def test_a_flaky_pass_and_tests_that_did_not_run_are_named(tmp_path, capsys):
    xml = junit(
        tmp_path,
        '<testcase name="R-1 a"><flakyFailure>not ok 1</flakyFailure></testcase>'
        '<testcase name="R-1 b"><skipped/></testcase>',
    )
    assert check(tmp_path, "--junit", xml, "--report-dir", tmp_path / "o") == 0
    out = capsys.readouterr().out
    assert "::R-1 a: it passed only after 1 failed run(s)" in out and "R-1: 1 linked test(s) count as not run" in out
    (req,) = json.loads((tmp_path / "o/evidence-unversioned.json").read_text(encoding="utf-8"))["requirements"]
    assert (req["tests_passed"], req["tests_failed"], req["tests_not_run"]) == (1, 0, 1)
    assert "1 of them with a note; 1 linked test(s) count as not run" in req["reason"]


def test_output_works_on_a_console_that_lacks_characters(tmp_path):
    reqs = write(tmp_path, "r.csv", HEADER + "R-ż,s,,,,,1,1,1,\n")
    done = subprocess.run(
        [sys.executable, "-m", "snoutfox.cli", "check", "--requirements", str(reqs)],
        env={**os.environ, "PYTHONIOENCODING": "ascii", "PYTHONUTF8": "0"},
        capture_output=True,
    )
    assert done.returncode == 1 and b"R-\\u017c" in done.stdout and not done.stderr


def test_a_pass_says_when_checks_were_skipped_inside(tmp_path):
    reqs = load_requirements(write(tmp_path, "r.csv", HEADER + "R-1,s,,,,,1,1,1,\n"))
    xml = junit(tmp_path, f'<testcase name="R-1"><system-out>{TAP}</system-out></testcase><testcase name="r_1::x"/>')
    (v,) = judge(reqs, None, load_junit(xml, {"R-1"}))
    assert v.status == PASS
    assert v.reason == "2 linked test(s) passed, 1 of them with a note; no acceptance criterion"


def test_junit_rejects_other_xml(tmp_path):
    with pytest.raises(FormatError, match="not JUnit XML .root element is <html>."):
        load_junit(write(tmp_path, "x.xml", "<html/>"), set())
    with pytest.raises(FormatError, match="not valid XML: no element found: line 1, column 0"):
        load_junit(write(tmp_path, "x.xml", ""), set())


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
            '<testcase name="M-TESTFAIL check"><error/></testcase>'
            '<testcase name="M-PASS on the board"><skipped/></testcase>',
        ),
        {r.id for r in reqs},
    )
    said = {v.requirement.id: (v.status, v.reason) for v in judge(reqs, res, tests)}
    assert said == {
        "M-PASS": (PASS, "0.95 >= 0.9; 1 linked test(s) count as not run"),
        "M-FAIL": (FAIL, "0.5 is not >= 0.9"),
        "M-NONE": (NO_RESULT, "no measured value in this run"),
        "T-PASS": (PASS, "1 linked test(s) passed; no acceptance criterion"),
        "T-FAIL": (FAIL, "1 of 2 linked test(s) failed"),
        "T-NONE": (UNTESTED, "no metric and no linked test"),
        "M-TESTFAIL": (FAIL, "value within threshold, but 1 linked test(s) failed"),
    }
    order = [v.requirement.id for v in ranked_gaps(judge(reqs, res, tests))]
    assert order == ["M-FAIL", "T-NONE", "M-NONE", "T-FAIL", "M-TESTFAIL"]


def test_gaps_with_the_same_risk_come_worst_first_and_then_by_id(tmp_path):
    measured = "".join(f"{i},s,acc,>=,0.9,why,2,2,2,\n" for i in "EDC")
    reqs = load_requirements(write(tmp_path, "r.csv", HEADER + "A,s,,,,,2,2,2,\n" + measured))
    res = results(tmp_path, [{"requirement": i, "metric": "acc", "value": 0} for i in "ED"])
    order = [(v.requirement.id, v.status) for v in ranked_gaps(judge(reqs, res, []))]
    assert order == [("D", FAIL), ("E", FAIL), ("C", NO_RESULT), ("A", UNTESTED)]


@pytest.mark.parametrize(
    ("comparator", "below", "at", "above"),
    [
        ("<", PASS, FAIL, FAIL),
        ("<=", PASS, PASS, FAIL),
        ("==", FAIL, PASS, FAIL),
        (">=", FAIL, PASS, PASS),
        (">", FAIL, FAIL, PASS),
    ],
)
def test_values_just_below_at_and_just_above_the_limit(tmp_path, comparator, below, at, above):
    reqs = load_requirements(write(tmp_path, "r.csv", HEADER + f"R-1,s,acc,{comparator},0.5,why,1,1,1,\n"))
    for value, status in ((0.4999, below), (0.5, at), (0.5001, above)):
        measured = results(tmp_path, [{"requirement": "R-1", "metric": "acc", "value": value}])
        assert judge(reqs, measured, [])[0].status == status, value


def test_a_failed_test_is_a_failure_also_without_a_measured_value(tmp_path):
    reqs = load_requirements(write(tmp_path, "r.csv", HEADER + "R-1,s,acc,>=,0.9,why,1,1,1,\n"))
    (v,) = judge(reqs, None, load_junit(junit(tmp_path, '<testcase name="R-1"><failure/></testcase>'), {"R-1"}))
    assert (v.status, v.reason) == (FAIL, "no measured value in this run, and 1 linked test(s) failed")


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
    """`--strict-markers` refuses a marker that no plugin declares."""
    pytester.makepyfile("""
        import pytest
        @pytest.mark.req("REQ-9")
        def test_x():
            pass
    """)
    pytester.runpytest("--strict-markers", "--junitxml=out.xml")  # plugin auto-loads via its pytest11 entry point
    (case,) = load_junit(pytester.path / "out.xml", {"REQ-9"})
    assert case.requirements == ("REQ-9",) and case.outcome == "passed"


def test_a_pytest_test_that_did_not_run_keeps_its_requirement(pytester):
    """pytest stops a skipped test before the plain set-up hooks run, and so can a conftest."""
    pytester.makeconftest("""
        import pytest
        @pytest.hookimpl(tryfirst=True)
        def pytest_runtest_setup(item):
            if item.name == "test_board":
                pytest.skip("no board")
    """)
    pytester.makepyfile("""
        import pytest
        pytestmark = pytest.mark.req("REQ-9")
        def test_runs(): pass
        @pytest.mark.skip
        def test_skip(): pass
        @pytest.mark.skipif(True, reason="no hardware")
        def test_skipif(): pass
        @pytest.mark.xfail(run=False)
        def test_known(): assert False
        def test_board(): pass
    """)
    pytester.runpytest("--junitxml=out.xml")
    cases = load_junit(pytester.path / "out.xml", {"REQ-9"})
    assert [c.outcome for c in cases] == ["passed", "skipped", "skipped", "failed", "skipped"]
    assert {c.requirements for c in cases} == {("REQ-9",)}


def test_failed_linked_tests_are_named(tmp_path, capsys):
    reqs = write(tmp_path, "r.csv", HEADER + "R-1,Safe,,,,,1,1,1,\n")
    cases = '<testcase classname="m" name="r-1 bad"><failure/></testcase><testcase classname="m" name="r-1 good"/>'
    xml = junit(tmp_path, cases)
    (v,) = judge(load_requirements(reqs), None, load_junit(xml, {"R-1"}))
    assert v.failed_tests == ("m::r-1 bad",)
    main(["check", "--requirements", str(reqs), "--junit", str(xml), "--report-dir", str(tmp_path)])
    assert "failed test: m::r-1 bad" in capsys.readouterr().out
    assert '"m::r-1 bad"' in (tmp_path / "evidence-unversioned.json").read_text(encoding="utf-8")


def test_clauses_lists_the_ids_a_requirement_can_name(tmp_path, capsys):
    assert main(["clauses", "example-ai-act"]) == 0
    assert "aia:art15  Article 15: " in capsys.readouterr().out
    assert main(["clauses", "cra"]) == 0  # this pack quotes the wording, too
    assert "\n    (a) be made available on the market without known exploitable" in capsys.readouterr().out
    assert main(["clauses", "nope"]) == 2
    reqs = write(tmp_path, "r.csv", HEADER + "R-1,Safe,,,,,1,1,1,aia:art99\n")
    assert main(["validate", "--requirements", str(reqs), "--pack", "example-ai-act"]) == 2
    assert "snoutfox clauses" in capsys.readouterr().err


def check(tmp_path, *args, reqs="R-1,s,,,,,1,1,1,\n"):
    return main(["check", "--requirements", str(write(tmp_path, "r.csv", HEADER + reqs)), *map(str, args)])


def test_failed_tests_without_a_requirement_are_named_in_every_output(tmp_path, capsys):
    # Go writes a package that doesn't compile like this, so the test that names the requirement is not in the file
    xml = junit(
        tmp_path,
        '<testcase classname="a" name="R-1 works"/><testcase classname="## b" name="[build &lt;failed&gt;]"><failure/>'
        '</testcase><testcase classname="c" name="other"/>'
        '<testcase classname="c" name="later"><skipped type="pytest.xfail"/></testcase>',
    )
    out, comment = tmp_path / "o", tmp_path / "c.md"
    args = ("--junit", xml, "--report-dir", out, "--pr-comment", comment)
    assert check(tmp_path, *args) == 0  # the test step itself is red already
    said = "1 failed test(s) are linked to no requirement, so they change no verdict"
    assert f"{said}:\n  ## b::[build <failed>]\n" in capsys.readouterr().out
    report = json.loads((out / "evidence-unversioned.json").read_text(encoding="utf-8"))
    assert report["unlinked_failed_tests"] == ["## b::[build <failed>]"]  # not the known failure
    for path in (out / "evidence-unversioned.md", comment):
        assert f"{said}:\n\n- `## b::[build <failed>]`\n" in path.read_text(encoding="utf-8")  # no heading, no HTML
    html = (out / "evidence-unversioned.html").read_text(encoding="utf-8")
    assert said in html and "<li>## b::[build &lt;failed&gt;]</li>" in html
    assert check(tmp_path, "--junit", junit(tmp_path, '<testcase name="R-1"/>'), *args[2:]) == 0
    for text in (capsys.readouterr().out, comment.read_text(encoding="utf-8")):
        assert "linked to no requirement" not in text


def test_a_parent_that_failed_because_of_a_subtest_is_not_listed(tmp_path, capsys):
    """Go reports the parent of a failed subtest as failed too, and only the subtest names the requirement."""
    names = ("TestA/R-1_rejects", "TestA", "TestB/other", "TestB", "TestC", "TestCase")
    cases = "".join(f'<testcase classname="pkg" name="{name}"><failure/></testcase>' for name in names)
    cases += '<testcase classname="pkg" name="TestC/passed"/>'
    assert check(tmp_path, "--junit", junit(tmp_path, cases)) == 1
    said = "3 failed test(s) are linked to no requirement, so they change no verdict:"
    assert f"{said}\n  pkg::TestB/other\n  pkg::TestC\n  pkg::TestCase\n" in capsys.readouterr().out


@pytest.mark.parametrize(("noted", "more"), [(30, []), (40, ["- 10 more in the JSON and HTML reports"])])
def test_a_long_list_of_notes_is_cut_for_github(tmp_path, noted, more):
    cases = "".join(f'<testcase name="R-1 {i}{"x" * 3000}"><flakyFailure/></testcase>' for i in range(noted))
    cases += '<testcase name="R-1 has no note"/>'
    assert check(tmp_path, "--junit", junit(tmp_path, cases), "--report-dir", tmp_path / "o") == 0
    text = (tmp_path / "o/evidence-unversioned.md").read_text(encoding="utf-8")
    assert re.findall("^- [0-9]+ more .*$", text, re.M) == more and len(text) < 12_000


def test_a_long_list_of_unlinked_failures_is_cut_for_github(tmp_path):
    cases = "".join(f'<testcase name="n{i}{"x" * 3000}"><failure/></testcase>' for i in range(40))
    comment = tmp_path / "c.md"
    args = ("--junit", junit(tmp_path, cases), "--report-dir", tmp_path / "o", "--pr-comment", comment)
    assert check(tmp_path, *args) == 1
    text = comment.read_text(encoding="utf-8")
    assert "40 failed test(s)" in text and "- 10 more in the JSON and HTML reports" in text and len(text) < 10_000


def test_links_file_links_tests_without_editing_them(tmp_path, capsys):
    xml = junit(
        tmp_path,
        '<testcase classname="t.auth" name="ok[a-1]"/><testcase classname="t.auth" name="ok[b&#10;2]"/>'
        '<testcase classname="t.auth" name="ok[c-3] later"/>'  # the pattern is for the whole name
        '<testcase classname="t.time" name="ok"><failure/></testcase>',
    )
    links = write(tmp_path, "links.toml", '[links]\nR-1 = ["t.auth::ok[*]"]\n"2" = ["t.time::ok", "t.auth::ok[a-1]"]\n')
    reqs = "R-1,s,,,,,1,1,1,\n2,s,,,,,1,1,1,\n"
    args = ("--junit", xml, "--links", links, "--report-dir", tmp_path / "o")
    assert check(tmp_path, *args, reqs=reqs) == 1
    out = capsys.readouterr().out
    assert "1 pass, 1 fail" in out and "2: 1 of 2 linked test(s) failed" in out
    report = json.loads((tmp_path / "o/evidence-unversioned.json").read_text(encoding="utf-8"))
    assert [i["role"] for i in report["inputs"]] == ["requirements", "links", "junit"]
    linked = [[t["name"] for t in q["tests"]] for q in report["requirements"]]
    assert linked == [["t.auth::ok[a-1]", "t.auth::ok[b\n2]"], ["t.auth::ok[a-1]", "t.time::ok"]]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('[links]\nR-1 = ["t::gone"]', "links file, R-1: no test is named 't::gone'"),
        ('[links]\nR-9 = ["t::gone"]', "links file: unknown requirement R-9"),
        ('[links]\nR-1 = ["a"]', "links file, R-1: no test is named 'a', did you mean 't::a'?"),
        ('[links]\nR-1.1 = ["t::a"]', "R-1: must be a list of test names (an ID with a dot needs quotes)"),
        ('[links]\nR-1 = "t::a"', "R-1: must be a list of test names (an ID with a dot needs quotes)"),
        ("[links]\nR-1 = []", "R-1: must be a list of test names (an ID with a dot needs quotes)"),
        ('[links]\nR-1 = ["t::a", 1]', "R-1: must be a list of test names (an ID with a dot needs quotes)"),
        ('R-1 = ["t::a"]', "the [links] table is missing"),
    ],
)
def test_links_file_problems_are_invalid_input(tmp_path, capsys, text, problem):
    xml = junit(tmp_path, '<testcase classname="t" name="a"/>')
    assert check(tmp_path, "--junit", xml, "--links", write(tmp_path, "links.toml", text)) == 2
    assert capsys.readouterr().err.splitlines()[1:] == [f"  - {problem}"]


def test_links_file_needs_test_results(tmp_path, capsys):
    assert check(tmp_path, "--links", write(tmp_path, "links.toml", '[links]\nR-1 = ["a"]')) == 2
    assert "--links needs --junit" in capsys.readouterr().err


def test_nothing_linked_says_what_to_do(tmp_path, capsys):
    xml = junit(tmp_path, '<testcase classname="t" name="a"/><testcase classname="t" name="b"/>')
    assert check(tmp_path, "--junit", xml) == 1
    assert capsys.readouterr().out.endswith(
        "\n\nNone of the 2 tests read is linked to a requirement. The first one is 't::a'.\n"
        "Put the requirement ID in the test's name, use @pytest.mark.req (needs snoutfox where the tests run),\n"
        "or list the test names in a links file (--links). An ID that is only a number, a plain word, or one\n"
        "letter and a number needs one of the last two.\n"
    )
    some = junit(tmp_path, '<testcase name="R-1"/><testcase name="a"/>')
    assert check(tmp_path, "--junit", some, reqs="R-1,s,,,,,1,1,1,\nR-2,s,,,,,1,1,1,\n") == 1
    assert "None of" not in capsys.readouterr().out
    measured = "R-1,s,acc,>=,0.9,why,1,1,1,\n"
    assert check(tmp_path, "--junit", junit(tmp_path, '<testcase name="a"/>'), reqs=measured) == 1
    assert "None of" not in capsys.readouterr().out  # no requirement waits for a test


def test_junit_takes_several_files_folders_and_patterns_once_each(tmp_path, capsys):
    (tmp_path / "x/sub").mkdir(parents=True)
    one, two = tmp_path / "x/1.xml", tmp_path / "x/sub/2.xml"
    for p in (one, two):
        p.write_text('<testsuite><testcase name="R-1"/></testsuite>', encoding="utf-8")
    folder, pattern = tmp_path / "x", tmp_path / "x/*.xml"
    for given, count in (
        (["--junit", one, two], 2),
        (["--junit", one, "--junit", two], 2),
        (["--junit", folder], 2),
        (["--junit", pattern], 1),
        (["--junit", one, folder, pattern], 2),
    ):
        assert check(tmp_path, *given, "--report-dir", tmp_path / "o") == 0
        report = json.loads((tmp_path / "o/evidence-unversioned.json").read_text(encoding="utf-8"))
        assert report["requirements"][0]["tests_passed"] == count, given
        assert len([i for i in report["inputs"] if i["role"] == "junit"]) == count
    (tmp_path / "empty").mkdir()
    for given in (tmp_path / "empty", tmp_path / "x/*.json", tmp_path / "gone.xml"):
        capsys.readouterr()
        assert check(tmp_path, "--junit", given) == 2
        assert str(given) in capsys.readouterr().err


def test_junit_files_come_in_order_and_once(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    Path("x/deep/er").mkdir(parents=True)
    files = [Path("x", name) for name in ("a.xml", "b.xml", "c[1].xml", "deep/er/d.xml")]
    for path in reversed(files):
        path.write_text("<testsuite/>", encoding="utf-8")
    for given in (["x"], ["x/**/*.xml"], ["x/a.xml", str(tmp_path / "x/a.xml"), "x"], [str(f) for f in files]):
        assert find_junit(given) == files


def test_an_empty_junit_argument_is_not_the_current_folder(tmp_path, monkeypatch, capsys):
    """`--junit "$FILES"` with a variable that isn't set read every XML file below the working folder."""
    monkeypatch.chdir(tmp_path)
    junit(tmp_path, '<testcase name="R-1"/>')
    assert check(tmp_path, "--junit", "") == 2
    assert capsys.readouterr().err.splitlines() == [
        "invalid: --junit",
        "  - an empty name (a variable that isn't set?)",
    ]
    assert check(tmp_path, "--junit", ".") == 0


def test_one_wrong_id_is_one_message(tmp_path, capsys):
    prop = '<properties><property name="req" value="{}"/></properties>'
    cases = "".join(f'<testcase classname="t" name="n{i}">{prop.format("R-9")}</testcase>' for i in range(300))
    xml = junit(tmp_path, cases + f'<testcase classname="t" name="z">{prop.format("R-7")}</testcase>')
    assert check(tmp_path, "--junit", xml) == 2
    assert capsys.readouterr().err.splitlines() == [
        "invalid: files do not agree",
        "  - 1 test(s) name unknown requirement R-7, first: t::z",
        "  - 300 test(s) name unknown requirement R-9, first: t::n0",
    ]


def test_release_and_commit_from_the_command_line(tmp_path, capsys):
    out = tmp_path / "o"
    xml = junit(tmp_path, '<testcase name="R-1"/>')
    assert check(tmp_path, "--junit", xml, "--release", "v2", "--commit", "abc", "--report-dir", out) == 0
    report = json.loads((out / "evidence-v2.json").read_text(encoding="utf-8"))
    assert (report["release"], report["commit"]) == ("v2", "abc")
    res = write(
        tmp_path,
        "res.json",
        '{"schema": "evidence-results/0", "release": "v1", "generated_at": "t", "results": []}',
    )
    args = ("--junit", xml, "--results", res, "--report-dir", out)
    assert check(tmp_path, *args, "--release", "v1", "--commit", "abc") == 0
    assert json.loads((out / "evidence-v1.json").read_text(encoding="utf-8"))["commit"] == "abc"
    assert check(tmp_path, *args, "--release", "v2") == 2
    assert "--release says v2, the results file says v1" in capsys.readouterr().err


def test_report_names_the_linked_tests(tmp_path):
    xml = junit(
        tmp_path,
        '<testcase classname="t" name="R-1 &lt;b&gt;"/><testcase classname="t" name="R-1 x"><skipped/></testcase>',
    )
    assert check(tmp_path, "--junit", xml, "--report-dir", tmp_path / "o") == 0
    (req,) = json.loads((tmp_path / "o/evidence-unversioned.json").read_text(encoding="utf-8"))["requirements"]
    assert req["tests"] == [
        {"name": "t::R-1 <b>", "outcome": "passed", "note": ""},
        {"name": "t::R-1 x", "outcome": "skipped", "note": ""},
    ]
    html = (tmp_path / "o/evidence-unversioned.html").read_text(encoding="utf-8")
    assert "<summary>2 linked tests</summary>" in html and "t::R-1 &lt;b&gt;" in html


def test_skips_inside_a_passing_test_show_in_every_output(tmp_path, capsys):
    xml = junit(tmp_path, f'<testcase classname="t" name="R-1"><system-out>{TAP}</system-out></testcase>')
    assert check(tmp_path, "--junit", xml, "--report-dir", tmp_path / "o") == 0
    out = capsys.readouterr().out
    assert "Passed, with a note" in out
    assert "  R-1: t::R-1: 2 of 3 checks inside it were skipped" in out
    md = (tmp_path / "o/evidence-unversioned.md").read_text(encoding="utf-8")
    assert "| 1/0/0 (with a note) |" in md
    assert "\n\nNotes on linked tests:\n\n- R-1: `t::R-1` (passed): 2 of 3 checks inside it were skipped\n\n" in md
    html = (tmp_path / "o/evidence-unversioned.html").read_text(encoding="utf-8")
    assert "<summary>1 linked test (with a note)</summary>" in html
