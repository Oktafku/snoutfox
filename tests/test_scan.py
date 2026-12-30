"""`snoutfox scan`: test results in, the tests that only look like a pass out. No requirements file."""

from pathlib import Path

import pytest

from snoutfox.cli import main


@pytest.fixture(autouse=True)
def folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)


def scan(capsys, xml: str, *args: str) -> tuple[int, list[str]]:
    """The exit code and what `scan` prints for one result file, without empty lines."""
    Path("r.xml").write_text(xml, encoding="utf-8")
    code = main(["scan", *(args or ["r.xml"])])
    return code, [line for line in capsys.readouterr().out.splitlines() if line]


def test_a_test_that_only_looks_like_a_pass_is_listed(capsys):
    xml = """<testsuite><testcase classname="lock" name="TestAll"/>
      <testcase classname="lock" name="TestAll/a"><skipped/></testcase>
      <testcase classname="lock" name="TestOpens"/></testsuite>"""
    code, said = scan(capsys, xml)
    assert code == 1
    assert said[:3] == [
        "3 test(s) in 1 file(s): 1 passed, 0 failed, 2 not run",
        "Look fine in the results, but are not a pass:",
        "  r.xml: not run: lock::TestAll: all its subtests were skipped",
    ]


LIMIT = (
    "Some such tests can't be told from a real pass in a result file. The cases we know: "
    "https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#passed-failed-not-run"
)


def test_the_example_in_the_docs_gives_the_output_it_shows(capsys):
    """Three programs with checks of their own inside, as CTest writes them."""
    printed = {"parser": "1..3\nok 1\nnot ok 2\nok 3", "radio": "1..0 # SKIP no radio", "store": "1..1\nok 1"}
    cases = "".join(
        f'<testcase name="{name}" classname="{name}" status="run"><system-out>{text}</system-out></testcase>'
        for name, text in printed.items()
    )
    xml = f'<testsuite name="Linux-c++" tests="3" failures="0" disabled="0" skipped="0">{cases}</testsuite>'
    Path("reports").mkdir()
    Path("reports/ctest.xml").write_text(xml, encoding="utf-8")
    assert main(["scan", "reports"]) == 1
    docs = (Path(__file__).parents[1] / "docs/formats.md").read_text(encoding="utf-8")
    said = capsys.readouterr().out.replace("\\", "/")
    assert f"```text\n{said}```" in docs


def test_what_the_file_already_shows_is_only_counted(capsys):
    xml = """<testsuite failures="1" errors="1"><testcase name="a"><failure/></testcase>
      <testcase name="b"><error/></testcase><testcase name="c"><skipped/></testcase>
      <testcase name="d"><failure/><system-out>1..2\nok 1\nnot ok 2</system-out></testcase>
      <testcase name="e"><skipped/><system-out>1..0 # SKIP no board</system-out></testcase>
      <testcase name="f"/></testsuite>"""
    assert scan(capsys, xml) == (
        0,
        [
            "6 test(s) in 1 file(s): 1 passed, 3 failed, 2 not run",
            "Found no test that only looks like a pass.",
            LIMIT,
        ],
    )


def test_the_limit_is_said_with_every_list(capsys):
    assert scan(capsys, '<testsuite><testcase name="a" status="notrun"/></testsuite>') == (
        1,
        [
            "1 test(s) in 1 file(s): 0 passed, 0 failed, 1 not run",
            "Look fine in the results, but are not a pass:",
            "  r.xml: not run: ::a: the result file says 'notrun'",
            LIMIT,
        ],
    )


def test_a_pass_with_a_note_is_listed_and_changes_no_exit_code(capsys):
    xml = """<testsuite><testcase name="retried"><flakyFailure/></testcase><testcase name="plain"/>
      <testcase name="partly"><system-out>9 passed, 3 skipped</system-out></testcase></testsuite>"""
    code, said = scan(capsys, xml)
    assert code == 0
    assert said[1:-1] == [
        "Found no test that only looks like a pass.",
        "Passed, with a note, for a person to look at:",
        "  r.xml: ::retried: it passed only after 1 failed run(s)",
        "  r.xml: ::partly: its output says '3 skipped'",
    ]


def test_a_known_failure_is_listed_whichever_tool_wrote_it(capsys):
    xml = """<testsuite><testcase name="pytest"><skipped type="pytest.xfail" message="known bug"/></testcase>
      <testcase name="playwright"><properties><property name="fail" value=""/></properties></testcase>
      <testcase name="qt" result="xfail"/></testsuite>"""
    code, said = scan(capsys, xml)
    assert code == 1
    assert said[1:-1] == [
        "Look fine in the results, but are not a pass:",
        "  r.xml: failed test: ::pytest: it is marked as known to fail",
        "  r.xml: failed test: ::playwright: it is marked as known to fail",
        "  r.xml: failed test: ::qt: it is marked as known to fail",
    ]


def test_a_failure_that_no_test_shows_is_listed(capsys):
    xml = '<testsuite name="door" tests="1" errors="1"><testcase name="opens"/></testsuite>'
    code, said = scan(capsys, xml)
    assert code == 1
    assert said[2] == "  r.xml: failed test: door::(suite): the suite reports a failure that none of its tests shows"


def test_a_word_for_failed_without_a_failure_is_listed(capsys):
    xml = '<testsuite><testcase name="a" status="Broken"/><testcase name="b" result="fail"><failure/></testcase>'
    code, said = scan(capsys, xml + "</testsuite>")
    assert code == 1
    assert said[2:-1] == ["  r.xml: failed test: ::a: the result file says 'Broken'"]


@pytest.mark.parametrize("xml", ["<testsuites/>", '<testsuites tests="0"><testsuite name="s" tests="0"/></testsuites>'])
def test_a_file_without_a_test_is_listed(capsys, xml):
    code, said = scan(capsys, xml)
    assert code == 1
    assert said[:-1] == [
        "0 test(s) in 1 file(s): 0 passed, 0 failed, 0 not run",
        "Look fine in the results, but are not a pass:",
        "  r.xml: no test in this file",
    ]


def test_other_xml_files_are_left_out_and_named(capsys):
    Path("coverage.xml").write_text("<coverage/>", encoding="utf-8")
    Path("sub").mkdir()
    Path("sub/pom.xml").write_text("<project/>", encoding="utf-8")
    code, said = scan(capsys, '<testsuite><testcase name="a"/></testsuite>', ".")
    assert code == 0
    assert said[:2] == [
        "1 test(s) in 1 file(s): 1 passed, 0 failed, 0 not run",
        "2 other file(s) left out, first: coverage.xml: not JUnit XML (root element is <coverage>)",
    ]


@pytest.mark.parametrize(
    ("xml", "said"),
    [
        ("<coverage/>", "invalid: r.xml: not JUnit XML (root element is <coverage>)"),
        ("<testsuite>", "invalid: r.xml: not valid XML: no element found: line 1, column 11"),
    ],
)
def test_nothing_to_scan_and_broken_xml_are_invalid_input(capsys, xml, said):
    Path("r.xml").write_text(xml, encoding="utf-8")
    Path("z.xml").write_text("<project/>", encoding="utf-8")  # only the first problem is named
    assert main(["scan", "."]) == 2
    assert capsys.readouterr() == ("", said + "\n")


def test_files_folders_and_patterns_can_be_given_together(capsys):
    Path("a/b").mkdir(parents=True)
    for name in ("a/1.xml", "a/b/2.xml", "3.xml"):
        Path(name).write_text('<testsuite><testcase name="x" status="notrun"/></testsuite>', encoding="utf-8")
    assert main(["scan", "a", "3*.xml", "a/1.xml"]) == 1
    said = capsys.readouterr().out.splitlines()
    assert said[0] == "3 test(s) in 3 file(s): 0 passed, 0 failed, 3 not run"
    named = [line.split(":")[0].strip() for line in said if "notrun" in line]
    assert [Path(n) for n in named] == [Path("a/1.xml"), Path("a/b/2.xml"), Path("3.xml")]


def test_an_empty_name_and_a_missing_file_are_invalid_input(capsys):
    assert main(["scan", ""]) == 2
    assert capsys.readouterr().err == "invalid: path: an empty name (a variable that isn't set?)\n"
    assert main(["scan", "gone.xml"]) == 2
    assert capsys.readouterr().err == "invalid: gone.xml: No such file or directory\n"


def test_a_known_failure_that_the_file_shows_as_failed_is_only_counted(capsys):
    """Playwright writes a failure for a `test.fail()` that passed."""
    known = '<properties><property name="fail" value=""/></properties>'
    code, said = scan(capsys, f'<testsuite><testcase name="a">{known}<failure/></testcase></testsuite>')
    assert (code, said[0]) == (0, "1 test(s) in 1 file(s): 0 passed, 1 failed, 0 not run")
