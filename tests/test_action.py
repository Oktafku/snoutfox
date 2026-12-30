"""The shell steps of action.yml, with a stand-in for GitHub's command line tool."""

import json
import os
import re
import shutil
import sys
from pathlib import Path
from subprocess import CalledProcessError, run

import pytest

ROOT = Path(__file__).resolve().parents[1]
GH = """#!/bin/bash
# `gh api` lists the runs with their commits and compares a commit with a branch. `gh run download` puts the artifact
# into the folder that is its last argument. The comments are in a file, and the call that would change one is noted
if [ -n "$GH_ERROR" ]; then echo "gh: $GH_ERROR" >&2; exit 1; fi
case "$*" in
  "api repos/o/r/compare/c0ffee...refs/heads/${BRANCH:-main} --jq .status")
    if [ "$COMPARED" = 403 ]; then exit 1; fi
    echo "${COMPARED:-identical}" ;;
  "api -X GET repos/o/r/actions/workflows/ci.yml/runs "*) echo 77:c0ffee ;;
  "run download 77 "*) cp "$RUNNER_TEMP"/artifact/* "${!#}" ;;
  "api repos/o/r/issues/1/comments?per_page=100 --paginate --jq "*) jq -r "${!#}" "$RUNNER_TEMP/comments.json" ;;
  "api "*" -F body=@$RUNNER_TEMP/snoutfox-comment.md --silent")
    if [ -n "$READ_ONLY" ]; then echo "gh: Resource not accessible by integration (HTTP 403)" >&2; exit 1; fi
    echo "$*" >> "$RUNNER_TEMP/sent" ;;
  *) echo "unexpected: gh $*" >&2; exit 1 ;;
esac
"""
pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the bash that Windows finds may be another system")


def _step(name: str, tmp: Path, **env: str) -> tuple[str, str]:
    """(what the step printed, what it handed to the next steps)"""
    step = (ROOT / "action.yml").read_text(encoding="utf-8").split(f"    - name: {name}\n")[1].split("    - name: ")[0]
    script = "\n".join(line[8:] for line in step.split("      run: |\n")[1].splitlines())
    (tmp / "bin").mkdir(exist_ok=True)
    (tmp / "bin/gh").write_text(GH, encoding="utf-8")
    (tmp / "bin/gh").chmod(0o755)
    env |= {
        "PATH": f"{tmp}/bin:{Path(sys.executable).parent}:{os.environ['PATH']}",
        "ACTION_PATH": str(ROOT),
        "RUNNER_TEMP": str(tmp),
        "GITHUB_OUTPUT": f"{tmp}/output",
        "GITHUB_STEP_SUMMARY": f"{tmp}/summary",
        "GITHUB_SHA": "1234567",
        "GH_REPO": "o/r",
        "WORKFLOW_REF": "o/r/.github/workflows/ci.yml@refs/pull/1/merge",
    }
    bash = ["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", script]
    done = run(bash, cwd=tmp, env=env, capture_output=True, text=True, check=True)
    return done.stdout, (tmp / "output").read_text(encoding="utf-8") if (tmp / "output").exists() else ""


def _check(tmp: Path, **env: str) -> str:
    (tmp / "r.csv").write_text("id,impact,likelihood,change\nREQ-1,1,1,1\n", encoding="utf-8")
    (tmp / "j.xml").write_text('<testsuite><testcase name="REQ-1 works"/></testsuite>', encoding="utf-8")
    inputs = {"IN_REQUIREMENTS": "r.csv", "IN_JUNIT": "j.xml", "IN_REPORT_DIR": "out"}
    return _step("Check evidence", tmp, **(inputs | env))[1]


@pytest.mark.parametrize(("version", "new_enough"), [("3, 10, 14", False), ("3, 11, 0", True)])
def test_a_python_that_is_too_old_is_named(tmp_path, version, new_enough):
    (tmp_path / "bin").mkdir()
    python = tmp_path / "bin/python3"
    pretend = f"import sys; sys.version_info = ({version}); exec(sys.argv[1])"
    python.write_text(f"#!/bin/bash\nexec '{sys.executable}' -c '{pretend}' \"$2\"\n", encoding="utf-8")
    python.chmod(0o755)
    if new_enough:
        assert _step("Check the Python version", tmp_path) == ("", "")
        return
    with pytest.raises(CalledProcessError) as e:
        _step("Check the Python version", tmp_path)
    assert e.value.returncode == 2 and e.value.stdout.startswith("::error::Snoutfox needs Python 3.11 or newer")


def test_every_input_reaches_the_report(tmp_path):
    results = {"schema": "evidence-results/1", "release": "2.0", "generated_at": "now", "commit": "abc", "results": []}
    old = {"schema": "evidence-report/1", "release": "1.0", "requirements": [{"id": "A", "status": "pass", "value": 1}]}
    files = {
        "export.csv": "Key,impact,likelihood,change\nREQ-1,1,1,1\nREQ-2,1,1,1\n",
        "map.toml": '[columns]\nid = "Key"\n',
        "res.json": json.dumps(results),
        "links.toml": '[links]\nREQ-2 = ["t::other"]\n',
        "k.xml": '<testsuite><testcase classname="t" name="other"/></testsuite>',
        "old.json": json.dumps(old),
    }
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    output = _check(
        tmp_path,
        IN_REQUIREMENTS="export.csv",
        IN_MAPPING="map.toml",
        IN_RESULTS="res.json",
        IN_JUNIT="j.xml\nk.xml\n",
        IN_LINKS="links.toml",
        IN_PACK="cra\nai-act",
        IN_PREVIOUS="old.json",
        COMMENT="true",
        GITHUB_REF_TYPE="tag",
        GITHUB_REF_NAME="v9",
    )
    assert output == "exit-code=0\nreport=out/evidence-2.0\n"
    report = json.loads((tmp_path / "out/evidence-2.0.json").read_text(encoding="utf-8"))
    assert [(i["role"], i["path"]) for i in report["inputs"]] == [
        ("requirements", "export.csv"),
        ("mapping", "map.toml"),
        ("results", "res.json"),
        ("links", "links.toml"),
        ("junit", "j.xml"),
        ("junit", "k.xml"),
        ("pack", "bundled:cra"),
        ("pack", "bundled:ai-act"),
    ]
    assert report["commit"] == "abc" and report["diff"]["previous_release"] == "1.0"
    comment = (tmp_path / "snoutfox-comment.md").read_text(encoding="utf-8")
    assert comment.startswith("### Snoutfox: no open gaps, 1 requirement changed or removed\n")


@pytest.mark.parametrize(
    ("env", "release", "commit"),
    [
        ({"GITHUB_REF_TYPE": "branch", "GITHUB_REF_NAME": "main"}, "unversioned", "1234567"),
        ({"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.2"}, "v1.2", "1234567"),
        ({"GITHUB_REF_TYPE": "tag", "GITHUB_REF_NAME": "v1.2", "IN_RELEASE": "2", "IN_COMMIT": "c"}, "2", "c"),
    ],
)
def test_release_and_commit_are_those_of_the_run_unless_given(tmp_path, env, release, commit):
    assert _check(tmp_path, **env) == f"exit-code=0\nreport=out/evidence-{release}\n"
    report = json.loads((tmp_path / f"out/evidence-{release}.json").read_text(encoding="utf-8"))
    assert (report["release"], report["commit"]) == (release, commit)


def test_a_branch_can_not_replace_a_module_or_give_commands_through_the_log(tmp_path):
    for module in ("json", "secrets", "snoutfox"):
        (tmp_path / f"{module}.py").write_text("raise SystemExit('not this one')", encoding="utf-8")
    (tmp_path / "r.csv").write_text("id,impact,likelihood,change\nREQ-1,1,1,1\n", encoding="utf-8")
    words = set()
    for _ in range(2):
        printed, output = _step("Check evidence", tmp_path, IN_REQUIREMENTS="r.csv", IN_REPORT_DIR="out")
        assert output.startswith("exit-code=1\nreport=out/evidence-unversioned\n")
        # GitHub reads no commands until the same word comes again, so it has to be another one each time
        words.add(re.fullmatch(r"::stop-commands::([0-9a-f]{32})\nwrote out/.*\n::\1::\n", printed, re.DOTALL)[1])
    assert len(words) == 2


def test_the_base_report_is_used_when_it_is_the_only_one(tmp_path):
    (tmp_path / "artifact").mkdir()
    (tmp_path / "artifact/evidence-1.0.json").write_text("{}", encoding="utf-8")
    printed, output = _step("Find the base branch's last report", tmp_path, BASE_REF="main", ARTIFACT="evidence")
    assert "comparing with main, run 77" in printed
    assert output.startswith("report=") and output.endswith("/evidence-1.0.json\n")


@pytest.mark.parametrize(
    ("compared", "why_not"),
    [
        ("identical", ""),
        ("ahead", ""),
        ("behind", "(behind)"),
        ("diverged", "(diverged)"),
        ("403", "(no answer: this needs 'contents: read')"),
    ],
)
def test_a_base_report_comes_from_a_commit_of_the_base_branch(tmp_path, compared, why_not):
    """GitHub lists the runs of a tag with the same name too, and those can be at a commit that nobody merged."""
    (tmp_path / "artifact").mkdir()
    (tmp_path / "artifact/evidence-1.0.json").write_text("{}", encoding="utf-8")
    env = {"BASE_REF": "50%#1", "BRANCH": "50%25%231", "ARTIFACT": "evidence", "COMPARED": compared}
    printed, output = _step("Find the base branch's last report", tmp_path, **env)
    if why_not:
        assert f"GitHub doesn't show its commit on 50%#1 {why_not}\n" in printed and output == ""
    else:
        assert "comparing with 50%#1, run 77" in printed and output.startswith("report=")


def test_two_base_reports_are_not_compared_and_the_guard_fails(tmp_path):
    """The first by name may be an old release with a looser limit."""
    (tmp_path / "artifact").mkdir()
    for release in ("1.0", "2.0"):
        (tmp_path / f"artifact/evidence-{release}.json").write_text("{}", encoding="utf-8")
    printed, output = _step("Find the base branch's last report", tmp_path, BASE_REF="main", ARTIFACT="evidence")
    assert "::warning::" in printed and "2 reports" in printed
    assert output == ""
    assert _check(tmp_path, STRICT="true").startswith("exit-code=1\n")


def test_without_a_base_report_nothing_is_handed_on(tmp_path):
    env = {"BASE_REF": "main", "ARTIFACT": "evidence"}
    printed, output = _step("Find the base branch's last report", tmp_path, **env)  # the run has no such artifact
    assert (printed, output) == ("no 'evidence' report from the last runs on main\n", "")
    printed, output = _step("Find the base branch's last report", tmp_path, **env, GH_ERROR="Forbidden (HTTP 403)")
    assert printed.startswith("::notice::Snoutfox can't list runs of main (needs 'actions: read')") and output == ""


BOT = "github-actions[bot]"
MARKER = "<!-- snoutfox a -->"
PULL_REQUEST = {"PR": "1", "ARTIFACT": "a", "RUN_URL": "https://x/7"}


@pytest.mark.skipif(not shutil.which("jq"), reason="gh has a jq inside, its stand-in needs this one")
@pytest.mark.parametrize(
    ("comments", "call"),
    [
        ([("someone", MARKER), (BOT, f"> {MARKER}"), (BOT, "<!-- snoutfox b -->")], "api repos/o/r/issues/1/comments"),
        ([("someone", MARKER), (BOT, MARKER), (BOT, MARKER)], "api -X PATCH repos/o/r/issues/comments/1"),
    ],
)
def test_one_comment_is_kept_and_it_is_the_bots_own(tmp_path, comments, call):
    """Anyone can write a comment that starts with the marker, and another artifact has its own comment."""
    listed = [{"id": i, "user": {"login": who}, "body": f"{text}\n"} for i, (who, text) in enumerate(comments)]
    (tmp_path / "comments.json").write_text(json.dumps(listed), encoding="utf-8")
    body = tmp_path / "snoutfox-comment.md"
    body.write_text("### Snoutfox: no open gaps\n", encoding="utf-8")
    assert _step("Comment on the pull request", tmp_path, **PULL_REQUEST) == ("", "")
    assert (tmp_path / "sent").read_text(encoding="utf-8") == f"{call} -F body=@{body} --silent\n"
    whole = f"{MARKER}\n### Snoutfox: no open gaps\n\n[Full report](https://x/7)\n"
    assert body.read_text(encoding="utf-8") == whole
    # A pull request from a fork may read the comments, but not write one
    printed, _ = _step("Comment on the pull request", tmp_path, **PULL_REQUEST, READ_ONLY="true")
    assert (
        printed.startswith("::notice::Snoutfox can't comment") and "by integration (HTTP 403). A 403 means" in printed
    )


def test_the_comment_says_that_the_input_is_invalid(tmp_path):
    body = tmp_path / "snoutfox-comment.md"
    body.write_text("### Snoutfox: no open gaps\n", encoding="utf-8")  # from an earlier check in the same job
    assert _check(tmp_path, IN_PACK="no-such-pack", COMMENT="true") == "exit-code=2\n"
    _step("Comment on the pull request", tmp_path, **PULL_REQUEST, GH_ERROR="offline")
    said = "### Snoutfox: invalid input, no report for this commit"
    assert body.read_text(encoding="utf-8") == f"{MARKER}\n{said}\n\n[Full report](https://x/7)\n"


def test_a_refused_comment_shows_what_github_says(tmp_path):
    printed, _ = _step("Comment on the pull request", tmp_path, PR="1", GH_ERROR="Body is too long (HTTP 422)")
    assert "::notice::" in printed and "Body is too long (HTTP 422)" in printed


def test_the_action_installs_nothing_and_shows_only_the_new_report(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out/evidence-0.9.md").write_text("an old report", encoding="utf-8")
    assert _check(tmp_path).startswith("exit-code=0\n")
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    assert "| REQ-1 |" in summary and "an old report" not in summary


def test_the_action_uploads_only_the_report_it_wrote(tmp_path):
    """The upload follows links, and a pull request can bring one."""
    (tmp_path / "out").mkdir()
    (tmp_path / "out/evidence-0.9.md").write_text("an old report", encoding="utf-8")
    (tmp_path / "out/evidence-zzz.md").symlink_to("evidence-unversioned.md")
    assert _check(tmp_path) == "exit-code=0\nreport=out/evidence-unversioned\n"
    upload = (ROOT / "action.yml").read_text(encoding="utf-8").split("- name: Upload report\n")[1].split("- name: ")[0]
    paths = [line.strip() for line in upload.split("path: |\n")[1].strip().splitlines()]
    assert paths == [f"${{{{ steps.check.outputs.report }}}}.{ext}" for ext in ("json", "md", "html", "cra.html")]
    assert "&& steps.check.outputs.report != ''" in upload  # else it would look for `.json`


@pytest.mark.parametrize("folder", [".", "my dir"])
def test_the_report_is_found_in_any_folder(tmp_path, folder):
    assert _check(tmp_path, IN_REPORT_DIR=folder) == f"exit-code=0\nreport={folder}/evidence-unversioned\n"
    assert (tmp_path / "summary").read_text(encoding="utf-8").startswith("# Evidence report")


def test_nothing_is_uploaded_if_the_input_is_invalid(tmp_path):
    assert _check(tmp_path, IN_PACK="no-such-pack") == "exit-code=2\n"


@pytest.mark.parametrize(("page", "pack"), [("html", ""), ("cra.html", "cra"), ("cra.html", "")])
def test_nothing_is_uploaded_if_only_a_part_of_the_report_was_written(tmp_path, page, pack):
    """A folder stands in place of a page, so Snoutfox stops halfway."""
    (tmp_path / "out" / f"evidence-unversioned.{page}").mkdir(parents=True)
    assert _check(tmp_path, IN_PACK=pack) == "exit-code=2\n"
    assert not (tmp_path / "summary").exists()


def test_a_file_that_a_branch_brought_is_never_taken_for_the_report(tmp_path):
    """However many there are."""
    (tmp_path / "out").mkdir()
    for n in range(9000):
        (tmp_path / "out" / f"evidence-{n:0240}.md").write_text("not a report", encoding="utf-8")
    assert _check(tmp_path) == "exit-code=0\nreport=out/evidence-unversioned\n"
    assert "not a report" not in (tmp_path / "summary").read_text(encoding="utf-8")
