"""The shell steps of action.yml, with a stand-in for GitHub's command line tool."""

import os
import sys
from pathlib import Path
from subprocess import run

import pytest

ROOT = Path(__file__).resolve().parents[1]
GH = """#!/bin/bash
# `gh api` lists the runs, `gh run download` puts the artifact into the folder that is its last argument
if [ "$1" = api ]; then echo 77; else cp "$RUNNER_TEMP"/artifact/* "${!#}"; fi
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


def test_two_base_reports_are_not_compared_and_the_guard_fails(tmp_path):
    """The first by name may be an old release with a looser limit."""
    (tmp_path / "artifact").mkdir()
    for release in ("1.0", "2.0"):
        (tmp_path / f"artifact/evidence-{release}.json").write_text("{}", encoding="utf-8")
    printed, output = _step("Find the base branch's last report", tmp_path, BASE_REF="main", ARTIFACT="evidence")
    assert "::warning::" in printed and "2 reports" in printed
    assert output == ""
    assert _check(tmp_path, STRICT="true") == "exit-code=1\n"


def test_the_action_installs_nothing_and_shows_only_the_new_report(tmp_path):
    (tmp_path / "out").mkdir()
    (tmp_path / "out/evidence-0.9.md").write_text("an old report", encoding="utf-8")
    assert _check(tmp_path) == "exit-code=0\n"
    summary = (tmp_path / "summary").read_text(encoding="utf-8")
    assert "| REQ-1 |" in summary and "an old report" not in summary
