"""`snoutfox recheck`: an old report and the files it was made from in, whether they still fit out."""

import hashlib
import json
from pathlib import Path

import pytest

from snoutfox.cli import main
from snoutfox.report import tool_version

OPENS = '<testcase classname="t" name="R-1 opens"/>'
FILES = {
    "in/export.csv": "Key,Text,impact,likelihood,change,clauses\n"
    "R-1,Opens,1,1,1,cra:annex1.p1.1\nR-2,Locks,3,2,1,law:1\nR-3,Warns,1,2,1,\n",
    "in/map.toml": '[columns]\nid = "Key"\nstatement = "Text"\n[defaults]\nmetric = ""\n',
    "in/links.toml": '[links]\nR-2 = ["t::locks"]\n',
    "in/law.toml": """schema = "evidence-pack/1"
id = "law"
title = "Law"
status = "draft"
source = "https://example.com"
clauses = [{ id = "1", ref = "Article 1", title = "Locks" }]
""",
    "in/linux/j.xml": f'<testsuite>{OPENS}<testcase classname="t" name="locks"/></testsuite>',
    "in/mac/j.xml": f'<testsuite>{OPENS}<testcase name="x"><failure/></testcase></testsuite>',
}
CHECK = "--requirements in/export.csv --mapping in/map.toml --links in/links.toml --junit in --pack cra "
CHECK += "--pack in/law.toml"


@pytest.fixture(autouse=True)
def report(tmp_path, monkeypatch, capsys):
    """A report on three requirements, one of them a gap, next to the files it was made from."""
    monkeypatch.chdir(tmp_path)
    for name, text in FILES.items():
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        Path(name).write_text(text, encoding="utf-8")
    assert main(["check", *CHECK.split(), "--release", "1.4", "--commit", "abc", "--report-dir", "out"]) == 1
    capsys.readouterr()


def recheck(capsys, *args: str) -> tuple[int, list[str]]:
    code = main(["recheck", *(args or ["out/evidence-1.4.json"])])
    return code, capsys.readouterr().out.splitlines()


def test_the_same_files_confirm_the_report(capsys):
    code, said = recheck(capsys)
    assert code == 0
    assert said == [
        "same files: 7 of 7, by SHA-256",
        "same requirements and verdicts: 2 pass, 0 fail, 0 no result, 1 untested",
        "same pages: evidence-1.4.md, evidence-1.4.html, evidence-1.4.cra.html",
        "not checked, because the files don't say it: date, release, commit",
    ]
    docs = (Path(__file__).parents[1] / "docs/formats.md").read_text(encoding="utf-8")
    assert "\n".join(["```text", *said, "```"]) in docs  # the example there


def test_a_report_from_last_year_is_confirmed(capsys):
    """The files don't say when it was written, so another date is no difference."""
    written = json.loads(Path("out/evidence-1.4.json").read_text(encoding="utf-8"))["generated_at"]
    for p in Path("out").iterdir():
        text = p.read_text(encoding="utf-8")
        assert written in text
        p.write_text(text.replace(written, "2025-12-29T10:00:00Z"), encoding="utf-8")
    assert recheck(capsys)[0] == 0


def test_a_report_with_gaps_is_confirmed_but_not_better(capsys):
    """The exit code is about the report being true. `check` is the one that fails on a gap."""
    assert json.loads(Path("out/evidence-1.4.json").read_text(encoding="utf-8"))["gaps"] == ["R-3"]
    assert recheck(capsys)[0] == 0


def test_files_that_changed_or_are_gone_are_named(capsys):
    Path("in/export.csv").write_text(FILES["in/export.csv"].replace("Locks", "Locks "), encoding="utf-8")
    Path("in/mac/j.xml").unlink()
    Path("in/links.toml").unlink()
    code, said = recheck(capsys)
    assert code == 1
    assert [line.replace("\\", "/") for line in said] == [
        "not the same files:",
        "  in/export.csv: found, but with other content",
        "  in/links.toml: not found",
        "  in/mac/j.xml: not found",
    ]


def test_files_are_found_by_name_and_content_in_any_folder(capsys, tmp_path, monkeypatch):
    Path("in").rename("archive")
    Path("archive/linux").rename("archive/1")
    Path("archive/2/3").mkdir(parents=True)
    Path("archive/mac/j.xml").rename("archive/2/3/j.xml")
    Path("archive/1/map.toml").mkdir()  # a folder with the name of a file
    text = Path("out/evidence-1.4.json").read_text(encoding="utf-8")
    Path("archive/evidence-1.4.json").write_text(text.replace("in/linux/", r"C:\\in\\linux\\"), encoding="utf-8")
    Path("elsewhere").mkdir()
    monkeypatch.chdir("elsewhere")
    assert recheck(capsys, "../archive/evidence-1.4.json", "../archive") == (
        0,
        [
            "same files: 7 of 7, by SHA-256",
            "same requirements and verdicts: 2 pass, 0 fail, 0 no result, 1 untested",
            "not checked, because the files don't say it: date, release, commit",
        ],
    )
    assert recheck(capsys, "../archive/evidence-1.4.json")[0] == 1  # without a folder, it looks in the current one


def edit(change) -> None:
    """Change the report file as `change` says."""
    path = Path("out/evidence-1.4.json")
    report = json.loads(path.read_text(encoding="utf-8"))
    change(report)
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


def test_the_paths_in_the_report_are_never_opened(capsys, tmp_path, monkeypatch):
    """A report from someone else can name any file of this computer."""
    edit(lambda r: r["inputs"][0].update(path=str(tmp_path / "in/export.csv")))
    Path("empty").mkdir()
    code, said = recheck(capsys, "out/evidence-1.4.json", "empty")
    assert code == 1 and said[1].endswith("export.csv: not found")


def test_two_files_with_the_same_content_are_both_needed(capsys):
    for name in ("in/linux/j.xml", "in/mac/j.xml"):
        Path(name).write_text(FILES["in/linux/j.xml"], encoding="utf-8")
    assert main(["check", *CHECK.split(), "--release", "1.4", "--report-dir", "out"]) == 1
    capsys.readouterr()
    assert recheck(capsys)[0] == 0
    Path("in/mac/j.xml").unlink()
    code, said = recheck(capsys)
    assert code == 1
    assert [line.replace("\\", "/") for line in said] == ["not the same files:", "  in/mac/j.xml: not found"]


def test_what_was_changed_in_the_report_is_named(capsys):
    def pass_it(r):
        r["requirements"][2].update(status="pass", reason="1 linked test(s) passed")
        r["requirements"][1]["statement"] = "Locks at once"
        r["summary"].update({"pass": 3, "untested": 0})

    edit(pass_it)
    assert recheck(capsys) == (
        1,
        [
            "same files: 7 of 7, by SHA-256",
            "not the same requirements and verdicts:",
            "  R-2: statement",
            "  R-3: reason, status (report: pass, files: untested)",
            "  summary",
        ],
    )


def test_a_requirement_that_is_missing_or_was_added_is_named(capsys):
    edit(lambda r: r["requirements"][2].update(id="R-4"))
    code, said = recheck(capsys)
    assert code == 1
    assert said[2:] == ["  R-3: not in the report", "  R-4: only in the report"]


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (lambda r: r["requirements"].reverse(), "requirements"),  # nothing else shows another order
        (lambda r: r.pop("unlinked_failed_tests"), "unlinked_failed_tests"),
        (lambda r: r.update(approved_by="me"), "approved_by"),
        (lambda r: r["clauses"][0].update(title="Safe"), "clauses"),
    ],
)
def test_any_other_change_in_the_report_is_named(capsys, change, named):
    edit(change)
    code, said = recheck(capsys)
    assert (code, said[2:]) == (1, [f"  {named}"])


@pytest.mark.parametrize("damage", ["a word", "a byte that is not UTF-8"])
@pytest.mark.parametrize("name", ["evidence-1.4.md", "evidence-1.4.html", "evidence-1.4.cra.html"])
def test_a_page_that_was_changed_is_named(capsys, name, damage):
    """People read the pages, not the JSON."""
    page = Path("out", name)
    text = page.read_bytes()
    assert b"R-1" in text
    page.write_bytes(text.replace(b"R-1", b"R-9") if damage == "a word" else text + b"\xff")
    code, said = recheck(capsys)
    assert code == 1
    assert said[2:] == ["not the same pages:", f"  {name}"]


def test_a_page_that_snoutfox_did_not_write_for_the_report_is_named(capsys):
    """Without a requirement that names the CRA pack, a CRA page next to the report comes from somewhere else."""
    Path("in/export.csv").write_text(FILES["in/export.csv"].replace("cra:annex1.p1.1", ""), encoding="utf-8")
    page = Path("out/evidence-1.4.cra.html")
    text = page.read_text(encoding="utf-8")
    args = CHECK.replace(" --pack cra", "").split()
    assert main(["check", *args, "--release", "1.4", "--report-dir", "out"]) == 1
    page.write_text(text, encoding="utf-8")
    capsys.readouterr()
    code, said = recheck(capsys)
    assert code == 1
    assert said[2:] == ["not the same pages:", "  evidence-1.4.cra.html"]


def test_line_ends_of_another_system_change_no_page(capsys):
    for page in ("out/evidence-1.4.html", "out/evidence-1.4.md"):
        text = Path(page).read_bytes().replace(b"\r\n", b"\n")
        Path(page).write_bytes(text.replace(b"\n", b"\r\n"))
    assert recheck(capsys)[0] == 0


def test_the_comparison_with_an_earlier_report_is_not_confirmed(capsys):
    Path("out/evidence-1.4.json").rename("old.json")
    args = [*CHECK.split(), "--release", "1.5", "--report-dir", "out", "--previous", "old.json"]
    assert main(["check", *args]) == 1
    capsys.readouterr()
    code, said = recheck(capsys, "out/evidence-1.5.json")
    assert code == 0
    assert said[2:] == [
        "same pages: evidence-1.5.md, evidence-1.5.html, evidence-1.5.cra.html",
        "not checked, because the files don't say it: date, release, comparison with an earlier report",
    ]


OTHER = "Snoutfox 0.9.9 wrote this report and this is "


def test_a_report_of_another_version_is_judged_again_but_not_read_word_for_word(capsys):
    def other(r):
        r["tool"]["version"] = "0.9.9"
        r["requirements"][2].update(reason="nothing links to it", tests=None)
        r["clauses"][0]["title"] = "An older label"
        del r["requirements"][0]["impact"], r["unlinked_failed_tests"]  # fields that came later
        r["requirements"][0]["owner"] = "me"  # a field that is gone by now
        r["schema"] = "evidence-report/0"

    edit(other)
    code, said = recheck(capsys)
    assert code == 0
    assert said == [
        f"{OTHER}{tool_version()}, so its reasons, test lists, clause list, bundled packs and pages are not compared.",
        "same files: 6 of 6, by SHA-256",
        "same requirements and verdicts: 2 pass, 0 fail, 0 no result, 1 untested",
        "not checked, because the files don't say it: date, release, commit",
    ]


def test_a_wrong_verdict_in_a_report_of_another_version_is_named(capsys):
    def other(r):
        r["tool"]["version"] = "0.9.9"
        r["requirements"][2]["status"] = "pass"

    edit(other)
    code, said = recheck(capsys)
    assert code == 1
    assert said[0].startswith(OTHER)
    assert said[2:] == ["not the same requirements and verdicts:", "  R-3: status (report: pass, files: untested)"]


def test_a_changed_file_is_named_whatever_version_wrote_the_report(capsys):
    """Also one that only has the name of a bundled pack."""

    def other(r):
        r["tool"]["version"] = "0.9.9"
        other_pack(r)["path"] = "in/bundled:cra"

    edit(other)
    Path("in/law.toml").write_text(FILES["in/law.toml"].replace("Locks", "Opens"), encoding="utf-8")
    code, said = recheck(capsys)
    assert code == 1
    assert [line.replace("\\", "/") for line in said[1:]] == [
        "not the same files:",
        "  in/bundled:cra: found, but with other content",
        "  in/law.toml: found, but with other content",
    ]


def other_pack(r):
    (pack,) = (i for i in r["inputs"] if i["path"] == "bundled:cra")
    pack["sha256"] = "0" * 64
    return pack


def test_a_bundled_pack_that_another_version_changed_is_no_difference(capsys):
    """It is a part of Snoutfox, not a file that someone could keep, and it changes no verdict."""
    edit(lambda r: (other_pack(r), r["tool"].update(version="0.9.9")))
    assert recheck(capsys)[0] == 0


def test_a_bundled_pack_that_this_version_has_with_another_content_is_named(capsys):
    edit(other_pack)
    assert recheck(capsys) == (1, ["not the same files:", "  bundled:cra: found, but with other content"])


def said_invalid(capsys, *args: str) -> str:
    assert main(["recheck", *(args or ["out/evidence-1.4.json"])]) == 2
    return capsys.readouterr().err


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r.pop("inputs"),
        lambda r: r.update(inputs={}),
        lambda r: r["inputs"].append("in/export.csv"),
        lambda r: r["inputs"][0].pop("path"),
        lambda r: r["inputs"][0].update(sha256=None),
        lambda r: r["inputs"][-1].update(role=[]),
        lambda r: r["inputs"].pop(0),  # the requirements
        lambda r: r["inputs"].append(r["inputs"][0]),
        lambda r: r["inputs"].append(r["inputs"][0] | {"role": "audit"}),  # no file that Snoutfox judges
        lambda r: r.pop("tool"),
        lambda r: r.update(tool="snoutfox"),
        lambda r: r["tool"].pop("version"),
    ],
)
def test_a_report_that_does_not_name_its_files_is_invalid_input(capsys, change):
    edit(change)
    assert said_invalid(capsys).endswith("evidence-1.4.json: inputs or tool are not as Snoutfox writes them\n")


def test_what_is_not_a_report_or_a_folder_is_invalid_input(capsys):
    assert "evidence-1.4.html: not valid JSON" in said_invalid(capsys, "out/evidence-1.4.html")
    Path("other.json").write_text("{}", encoding="utf-8")
    assert said_invalid(capsys, "other.json") == "invalid: other.json: not an 'evidence-report/1' report\n"
    assert said_invalid(capsys, "gone.json").startswith("invalid: gone.json: ")
    for folder in ("gone", "other.json"):
        assert said_invalid(capsys, "out/evidence-1.4.json", folder) == f"invalid: {folder}: no such folder\n"


def test_a_comparison_that_snoutfox_does_not_write_is_invalid_input(capsys):
    """The pages show it, so it has to be complete."""
    for diff in ({"changed": []}, ["x"], "x"):
        edit(lambda r: r.update(diff=diff))
        assert said_invalid(capsys).endswith("evidence-1.4.json: diff is not as Snoutfox writes it\n")


def test_a_file_that_this_version_refuses_is_invalid_input(capsys):
    """Its content is the same, but a later version can find a mistake in it."""
    Path("in/export.csv").write_text(FILES["in/export.csv"].replace("R-3,Warns,1", "R-3,Warns,9"), encoding="utf-8")
    sha256 = hashlib.sha256(Path("in/export.csv").read_bytes()).hexdigest()
    edit(lambda r: r["inputs"][0].update(sha256=sha256))
    assert said_invalid(capsys).splitlines() == [
        f"invalid: {Path('in/export.csv')}",
        "  - line 4 (R-3): impact must be 1, 2 or 3, got '9'",
    ]


def test_release_commit_and_values_come_from_the_results_file(capsys):
    results = {"schema": "evidence-results/1", "release": "2.0", "generated_at": "today", "commit": "abc"}
    results["results"] = [{"requirement": "R-1", "metric": "ms", "value": 90}]
    Path("in/res.json").write_text(json.dumps(results), encoding="utf-8")
    header = "id,metric,comparator,threshold,rationale,impact,likelihood,change"
    Path("in/r.csv").write_text(f"{header}\nR-1,ms,<=,100,Loop,1,1,1\n", encoding="utf-8")
    args = "--requirements in/r.csv --results in/res.json --report-dir out".split()
    assert main(["check", *args]) == 0
    capsys.readouterr()
    assert recheck(capsys, "out/evidence-2.0.json")[0] == 0
    path = Path("out/evidence-2.0.json")
    text = path.read_text(encoding="utf-8").replace('"2.0"', '"2.1"').replace('"abc"', '"abd"').replace("90.0", "9.0")
    path.write_text(text, encoding="utf-8")
    code, said = recheck(capsys, "out/evidence-2.0.json")
    assert code == 1
    assert said[2:] == ["  R-1: value (report: 9.0, files: 90.0)", "  commit", "  release"]


def test_the_date_is_never_checked_and_the_commit_only_if_the_results_file_has_it(capsys):
    results = {
        "schema": "evidence-results/1",
        "release": "2.0",
        "generated_at": "today",
        "commit": "abc",
        "results": [],
    }
    for commit, unsaid in (("abc", "date"), (None, "date, commit")):
        Path("in/res.json").write_text(json.dumps(results | {"commit": commit}), encoding="utf-8")
        args = [*CHECK.split(), "--results", "in/res.json", "--commit", "abc", "--report-dir", "out"]
        assert main(["check", *args]) == 1
        capsys.readouterr()
        code, said = recheck(capsys, "out/evidence-2.0.json")
        assert (code, said[-1]) == (0, f"not checked, because the files don't say it: {unsaid}")


def test_another_tool_name_leaves_nothing_out(capsys):
    """Only another version words things differently, and then the output says what is not compared."""

    def other(r):
        r["tool"]["name"] = "other"
        r["requirements"][2]["reason"] = "tested by hand"

    edit(other)
    code, said = recheck(capsys)
    assert code == 1
    assert said[1:4] == ["not the same requirements and verdicts:", "  R-3: reason", "  tool"]


def test_a_bundled_pack_does_not_stand_in_for_a_file_with_its_name(capsys):
    Path("in/export.csv").write_text(FILES["in/export.csv"].replace("cra:annex1.p1.1", ""), encoding="utf-8")
    Path("in/law.toml").rename("in/cra.toml")
    args = CHECK.replace(" --pack cra", "").replace("in/law.toml", "in/cra.toml").split()
    assert main(["check", *args, "--release", "1.4", "--report-dir", "out"]) == 1
    Path("in/cra.toml").unlink()
    capsys.readouterr()
    assert recheck(capsys) == (1, ["not the same files:", f"  {Path('in/cra.toml')}: not found"])


@pytest.mark.parametrize("version", [None, "0.9.9"])
def test_a_second_verdict_on_the_same_requirement_is_named(capsys, version):
    """A reader could take the first one, and the files give only the last."""

    def twice(r):
        r["tool"]["version"] = version or r["tool"]["version"]
        r["requirements"].insert(2, r["requirements"][2] | {"status": "pass"})

    edit(twice)
    code, said = recheck(capsys)
    assert code == 1
    assert said[-2:] == ["not the same requirements and verdicts:", "  R-3: more than once in the report"]
