"""The shell steps of action.yml, with a stand-in for GitHub's command line tool."""

import os
import sys
from pathlib import Path
from subprocess import run

import pytest

ROOT = Path(__file__).resolve().parents[1]
GH = """#!/bin/bash
# `gh api` lists the runs with their commits and compares a commit with a branch. `gh run download` puts the artifact
# into the folder that is its last argument
if [ -n "$GH_ERROR" ]; then echo "gh: $GH_ERROR" >&2; exit 1; fi
case "$*" in
  "api repos/o/r/compare/c0ffee...refs/heads/${BRANCH:-main} --jq .status")
    if [ "$COMPARED" = 403 ]; then exit 1; fi
    echo "${COMPARED:-identical}" ;;
  "api -X GET repos/o/r/actions/workflows/ci.yml/runs "*) echo 77:c0ffee ;;
  "run download 77 "*) cp "$RUNNER_TEMP"/artifact/* "${!#}" ;;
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
    return _step("Check evidence", tmp, **inputs, **env)[1]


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
    assert paths == [f"${{{{ steps.check.outputs.report }}}}.{ext}" for ext in ("json", "md", "html")]
    assert "&& steps.check.outputs.report != ''" in upload  # else it would look for `.json`


def test_nothing_is_uploaded_if_the_input_is_invalid(tmp_path):
    assert _check(tmp_path, IN_PACK="no-such-pack") == "exit-code=2\n"
