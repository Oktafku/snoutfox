"""Keep the docs in step with the code: every module in the design table, every command in the README."""

import re
from pathlib import Path

from evidence_engine.cli import main

ROOT = Path(__file__).resolve().parents[1]


def test_every_module_is_in_the_design_doc():
    design = (ROOT / "docs/design.md").read_text(encoding="utf-8")
    modules = {p.stem for p in (ROOT / "src/evidence_engine").glob("*.py") if p.stem != "__init__"}
    missing = sorted(m for m in modules if f"`{m}`" not in design)
    assert not missing, f"add to docs/design.md: {missing}"


def test_every_cli_command_is_in_the_readme(capsys):
    try:
        main(["--help"])
    except SystemExit:
        pass
    commands = set(re.findall(r"\{([a-z,]+)\}", capsys.readouterr().out)[0].split(","))
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    missing = sorted(c for c in commands if f"evidence {c}" not in readme)
    assert not missing, f"document in README.md: {missing}"


def test_readme_and_design_have_a_diagram():
    for doc in ("README.md", "docs/design.md"):
        assert "```mermaid" in (ROOT / doc).read_text(encoding="utf-8"), doc
