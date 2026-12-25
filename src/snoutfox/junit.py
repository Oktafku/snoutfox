"""Find and read JUnit XML test results and link each test case to requirement IDs."""

from __future__ import annotations

import glob
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from pathlib import Path

from .formats import FormatError

REQ_PROPERTY = "req"  # written by the pytest plugin; other runners can write the same property
LABELS_PROPERTY = "cmake_labels"  # CTest writes a test's LABELS here, separated by ";"
NOT_RUN = {"notrun", "disabled"}  # status of a disabled test in GoogleTest and CTest, with or without <skipped>


@dataclass(frozen=True)
class TestCase:
    name: str  # classname::name
    outcome: str  # passed | failed | skipped
    requirements: tuple[str, ...]
    note: str = ""  # what the test program itself skipped, read from its output


def find_junit(given: list[str]) -> list[Path]:
    """The files behind each argument (a file, a folder or a pattern like reports/*.xml), each file once."""
    files: dict[Path, Path] = {}
    for arg in given:
        path = Path(arg)
        if path.is_dir():
            found = sorted(path.rglob("*.xml"))
        elif not path.exists() and glob.has_magic(arg):
            found = sorted(map(Path, glob.glob(arg, recursive=True)))
        else:
            found = [path]
        if not found:
            raise FormatError(path, ["no XML file found"])
        for f in found:
            files.setdefault(f.resolve(), f)
    return list(files.values())


def _norm(text: str) -> str:
    """Lower case with '-' as '_', so `REQ-1` matches a Rust or Go test name like `req_1::works`."""
    return text.lower().replace("-", "_")


def _name_patterns(ids: set[str]) -> dict[str, tuple[str, re.Pattern]]:
    """ID -> (its normal form, a pattern that finds it in a lower-case test name).

    A wrong link can turn an untested requirement into a pass, so a doubtful name does not link."""
    norms = {i: _norm(i) for i in ids}
    parents = {n[:k] for n in norms.values() for k, char in enumerate(n) if char == "_"}
    patterns = {}
    for i, norm in norms.items():
        if not re.search(r"[^\W\d_]", i) or not re.search(r"[\W\d_]", i):
            continue  # a plain number or a plain word is in too many test names
        end = r"(?![\w-])(?!\.\d)"  # not REQ-10, REQ-1-2 or REQ-1.2
        if norm[-1].isdigit() and norm not in parents:
            end = rf"(?:{end}|(?=_[^\W\d_]{{2}}))"  # REQ_1_rejects_replay, but not REQ-1-SEC
        body = "[-_]".join(re.escape(part) for part in norm.split("_"))
        patterns[i] = norm, re.compile(rf"(?<![\w-])(?:test_?)?{body}{end}")
    return patterns


def _skipped_inside(output: str) -> tuple[bool, str]:
    """(whether nothing ran, a note), from what a test program printed.

    Meson and CTest report a whole program as one passed test, even if it skipped every check. TAP says which checks
    were skipped. A summary in another format is only quoted."""
    if re.search(r"^1\.\.0\b.*#\s*skip", output, re.IGNORECASE | re.MULTILINE):
        return True, "the whole program was skipped"
    checks = re.findall(r"^[ \t]*(?:not )?ok \d+\b.*", output, re.MULTILINE)
    skipped = sum(bool(re.search(r"#\s*skip", c, re.IGNORECASE)) for c in checks)
    if not skipped:
        said = re.findall(r"\b[1-9]\d* skipped\b|\[  SKIPPED \] \d+ tests?\b", output)
        return False, f"its output says {said[-1]!r}" if said else ""
    if skipped == len(checks):
        return True, f"all {skipped} checks inside it were skipped"
    return False, f"{skipped} of {len(checks)} checks inside it were skipped"


def load_junit(path: str | Path, known_ids: set[str]) -> list[TestCase]:
    """Requirement IDs come from <property name="req"> or, failing that, from a known ID in a CTest label or in the
    class, test or suite name.

    The name match ignores case and treats '-' and '_' alike. Rules: docs/formats.md section 5.
    """
    path = Path(path)
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, LookupError, ValueError) as e:  # the last two: an encoding Python can't read
        raise FormatError(path, [f"not valid XML: {e}"]) from None
    if root.tag not in ("testsuites", "testsuite"):
        raise FormatError(path, [f"not JUnit XML (root element is <{root.tag}>)"])
    suites: dict[ET.Element, str] = {}  # element -> names of the suites around it; outer suites come first
    for suite in root.iter("testsuite"):
        around = f"{suites.get(suite, '')} {suite.get('name', '')}"
        suites.update(dict.fromkeys(suite, around))
    by_name = _name_patterns(known_ids)
    cases = []
    for tc in root.iter("testcase"):
        name = f"{tc.get('classname', '')}::{tc.get('name', '')}"
        nothing_ran, note = _skipped_inside(tc.findtext("system-out") or "")
        if tc.find("failure") is not None or tc.find("error") is not None:
            outcome = "failed"
        elif tc.find("skipped") is not None or tc.get("status") in NOT_RUN or nothing_ran:
            outcome = "skipped"
        else:
            outcome = "passed"
        props = [(p.get("name"), p.get("value", "")) for p in tc.iter("property")]
        reqs = {value for key, value in props if key == REQ_PROPERTY}
        if not reqs:
            reqs = {i for key, value in props if key == LABELS_PROPERTY for i in value.split(";") if i in known_ids}
            text = f"{name} {suites.get(tc, '')}".lower()
            norm = _norm(text)
            reqs |= {i for i, (short, rx) in by_name.items() if short in norm and rx.search(text)}
        cases.append(TestCase(name, outcome, tuple(sorted(reqs)), note))
    return cases


def apply_links(tests: list[TestCase], links: dict[str, list[str]]) -> tuple[list[TestCase], list[str]]:
    """Add the links file's requirement IDs. Returns (tests, a problem for each name that no test has)."""
    by_name: dict[str, list[int]] = {}
    for n, t in enumerate(tests):
        by_name.setdefault(t.name, []).append(n)
    added: dict[int, set[str]] = {}
    problems = []
    for req, names in links.items():
        for wanted in names:
            if "*" in wanted:
                rx = re.compile(".*".join(map(re.escape, wanted.split("*"))), re.DOTALL)
                found = [n for name, where in by_name.items() if rx.fullmatch(name) for n in where]
            else:
                found = by_name.get(wanted, [])
            if not found:
                problems.append(f"links file, {req}: no test is named {wanted!r}")
            for n in found:
                added.setdefault(n, set()).add(req)
    linked = [
        replace(t, requirements=tuple(sorted({*t.requirements, *added[n]}))) if n in added else t
        for n, t in enumerate(tests)
    ]
    return linked, problems
