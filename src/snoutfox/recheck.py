"""Check an earlier report: are the files it was made from still the same, and do they still give what it says?"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .formats import BUNDLED_PACKS, SHA256, FormatError, read_input
from .report import load_previous, pages, tool_version

SINGLE = ("requirements", "mapping", "results", "links")  # inputs that there is one of; the others: junit, pack
NOT_IN_THE_FILES = {"generated_at", "diff"}
# What another version can write otherwise, although it means the same
WORDING = {"schema", "tool", "inputs", "requirements", "clauses", "reason", "tests"}


def load_report(path: Path) -> dict:
    """An earlier report, if it says which files it was made from and by which version."""
    report = load_previous(path)
    inputs, tool = report.get("inputs"), report.get("tool")
    complete = isinstance(inputs, list) and all(
        isinstance(i, dict) and all(isinstance(i.get(k), str) for k in ("role", "path", "sha256")) for i in inputs
    )
    roles = [i["role"] for i in inputs if i["role"] not in ("junit", "pack")] if complete else []
    single = "requirements" in roles and len(roles) == len({*roles}) and {*roles} <= {*SINGLE}
    if not single or not isinstance(tool, dict) or not isinstance(tool.get("version"), str):
        raise FormatError(path, ["inputs or tool are not as Snoutfox writes them"])
    return report


def _name(shown: str) -> str:
    """The file name at the end of a path from any system. A bundled pack is only a name, such as `bundled:cra`."""
    return re.split(r"[\\/]", shown)[-1]


def find_inputs(report: dict, folder: Path) -> tuple[list[Path], list[str]]:
    """The file behind each input of a report, by its name and SHA-256, and a problem for each that is not there.

    A path in the report is never opened: someone else's report can name any file of this computer."""
    if not folder.is_dir():
        raise FormatError(folder, ["no such folder"])
    inputs, same_version = report["inputs"], report["tool"]["version"] == tool_version()
    names = {_name(i["path"]) for i in inputs}
    there: dict[str, list[Path]] = {}
    packs = [(f"bundled:{p.stem}", p) for p in BUNDLED_PACKS.iterdir()]
    for name, p in [*packs, *((p.name, p) for p in folder.rglob("*"))]:
        if name in names and p.is_file():
            read_input(p)
            there.setdefault(name, []).append(p)
    found = []
    for i in inputs:
        name = _name(i["path"])
        same_name = there.get(name, [])
        any_text = i["path"].startswith("bundled:") and not same_version  # another version's pack changes no verdict
        path = next((p for p in same_name if any_text or SHA256[p] == i["sha256"]), None)
        if path:
            same_name.remove(path)  # two inputs with the same content are two files
        found.append(path)
    problems = []
    for shown in (i["path"] for i, path in zip(inputs, found) if not path):
        problems.append(f"{shown}: " + ("found, but with other content" if there.get(_name(shown)) else "not found"))
    return found, problems


def differences(report: dict, again: dict) -> list[str]:
    """What the report says and its files don't give: the names of the fields, by requirement."""
    same_version = report["tool"]["version"] == again["tool"]["version"]

    def fields(old: dict, new: dict, skip: set[str]) -> list[str]:
        keys = {*old, *new} if same_version else (old.keys() & new.keys()) - WORDING
        differ = [k for k in sorted(keys - skip) if k not in old or k not in new or old[k] != new[k]]
        return [f"{k} (report: {old[k]}, files: {new[k]})" if k in ("status", "value") else k for k in differ]

    before, after = ({q["id"]: q for q in r["requirements"]} for r in (report, again))
    times = Counter(q["id"] for q in report["requirements"])
    found = []
    for i in sorted({*before, *after}):
        if i not in before or i not in after:
            found.append(f"{i}: " + ("not in the report" if i in after else "only in the report"))
        elif times[i] > 1:
            found.append(f"{i}: more than once in the report")
        elif differ := fields(before[i], after[i], set()):
            found.append(f"{i}: {', '.join(differ)}")
    return found + fields(report, again, NOT_IN_THE_FILES | ({"requirements"} if found else set()))


def compare_pages(path: Path, report: dict) -> dict[str, bool]:
    """The pages next to a report by name, and whether each one is what Snoutfox writes for it, if it writes one."""
    try:
        there = {path.with_name(path.stem + end): text for end, text in pages(report).items()}
    except (KeyError, TypeError):  # the files say nothing about it, so only here a mistake shows
        raise FormatError(path, ["diff is not as Snoutfox writes it"]) from None
    return {p.name: p.read_text(encoding="utf-8", errors="replace") == text for p, text in there.items() if p.exists()}
