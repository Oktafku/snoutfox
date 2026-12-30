"""Keep the docs in step with the code: every module in the design table, every command in the README."""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from snoutfox.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_every_module_is_in_the_design_doc():
    design = (ROOT / "docs/design.md").read_text(encoding="utf-8")
    modules = {p.stem for p in (ROOT / "src/snoutfox").glob("*.py") if p.stem != "__init__"}
    missing = sorted(m for m in modules if f"`{m}`" not in design)
    assert not missing, f"add to docs/design.md: {missing}"


def test_every_cli_command_is_in_the_readme(capsys):
    try:
        main(["--help"])
    except SystemExit:
        pass
    commands = set(re.findall(r"\{([a-z,]+)\}", capsys.readouterr().out)[0].split(","))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = sorted(c for c in commands if f"snoutfox {c}" not in readme)
    assert not missing, f"document in README.md: {missing}"


def test_design_doc_has_its_two_diagrams():
    assert (ROOT / "docs/design.md").read_text(encoding="utf-8").count("```mermaid") == 2


@pytest.mark.skipif(not (ROOT / ".github").exists(), reason="the source package has only a part of the repo")
def test_readme_links_point_to_files_in_the_repo():
    """The README also shows on PyPI, so its links and pictures are full addresses on main."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    base = r"(?:raw\.githubusercontent\.com/Oktafku/snoutfox|github\.com/Oktafku/snoutfox/(?:blob|tree))/main/"
    paths = re.findall(base + r"([^\s\"#)]+)", readme)
    assert paths
    missing = sorted(p for p in paths if not (ROOT / p).exists())
    assert not missing, f"linked in README.md but not in the repo: {missing}"


@pytest.mark.skipif(not (ROOT / ".github").exists(), reason="the source package has only a part of the repo")
@pytest.mark.skipif(sys.platform == "win32", reason="the bash that Windows finds may be another system")
def test_a_release_moves_the_branch_that_the_docs_tell_people_to_use():
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    release = (ROOT / ".github/workflows/release.yml").read_text(encoding="utf-8")
    script = release.split("- name: move v1 to this release")[1].split("run: ")[1].splitlines()[0]
    env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_REF_NAME": f"v{version}", "GITHUB_SHA": "c0ffee"}
    said = subprocess.run(["bash", "-c", f'gh() {{ echo "$*"; }}; {script}'], env=env, capture_output=True, text=True)
    moved = re.fullmatch(r"api -X PATCH repos/o/r/git/refs/heads/(\S+) -f sha=c0ffee\n", said.stdout)[1]
    docs = [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]
    used = {ref for d in docs for ref in re.findall(r"uses: Oktafku/snoutfox@(\S+)", d.read_text(encoding="utf-8"))}
    assert used == {moved}


def test_readme_example_gives_the_output_it_shows(tmp_path, monkeypatch, capsys):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    csv, code, output = (re.search(rf"```{kind}\n(.+?)```", readme, re.S)[1] for kind in ("csv", "python", "text"))
    monkeypatch.chdir(tmp_path)
    Path("requirements.csv").write_text(csv, encoding="utf-8")
    Path("test_login.py").write_text(code, encoding="utf-8")
    subprocess.run([sys.executable, "-m", "pytest", "-q", "--junitxml=junit.xml"], check=True)
    assert main(["check", "--requirements", "requirements.csv", "--junit", "junit.xml"]) == 1
    assert output.strip() in capsys.readouterr().out


def test_agent_skill_has_valid_front_matter_and_a_working_example(tmp_path):
    """The format's own rules (agentskills specification) and the skill's starter file, run through the tool."""
    text = (ROOT / "skills/snoutfox/SKILL.md").read_text(encoding="utf-8")
    front = text.split("---\n")[1]
    assert "\nname: snoutfox\n" in f"\n{front}"
    assert 0 < len(re.search(r"^description: (.+)$", front, re.M)[1]) <= 1024
    reqs = tmp_path / "requirements.csv"
    reqs.write_text(re.search(r"```csv\n(.+?)```", text, re.S)[1], encoding="utf-8")
    assert main(["validate", "--requirements", str(reqs), "--pack", "cra"]) == 0
