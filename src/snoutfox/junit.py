"""Find and read JUnit XML test results and link each test case to requirement IDs."""

from __future__ import annotations

import glob
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

from .formats import FormatError, read_input

REQ_PROPERTY = "req"  # written by the pytest plugin; other runners can write the same property
LABELS_PROPERTY = "cmake_labels"  # CTest writes a test's LABELS here, separated by ";"
KNOWN_FAILURE = "it is marked as known to fail"
# What tools write in a test's `status` or `result` if it ran, and if it failed. Any other word counts as not run: every
# tool has its own words for that, and one that is missing here then shows as a gap instead of a pass.
RAN = {"run", "completed", "pass", "passed", "ok", "success", "successful", "succeeded", "true"}
FAILED = {"fail", "failed", "failure", "error", "broken"}
# Summary lines of test programs: (tests counted, tests skipped among them). A missing group counts as 0.
SUMMARIES = [
    re.compile(pattern, re.MULTILINE)
    for pattern in (
        r"^\[  PASSED  \] (?P<ran>\d+) test(?:s|\(s\))?\.",  # GoogleTest, cmocka
        r"^test result: ok\. (?P<ran>\d+) passed;",  # Rust
        r"^Ran (?P<ran>\d+) tests? in .*\s+OK(?: \(.*?skipped=(?P<skipped>\d+))?",  # unittest
        r"Tests run: *(?P<ran>\d+), Failures: *\d+, Errors: *\d+, Skipped: *(?P<skipped>\d+)",  # JUnit
        r"^(?:\[doctest\] )?test cases: *\d+ *\|(?: *(?P<ran>\d+) passed)?.*\bskipped\b",  # doctest, Catch2
        r"^.{0,200}?\b(?P<ran>\d+) passed\b.{0,200} in [\d.]+s\b",  # pytest
        r"^(?!.*\d (?:passed|failed|xfailed|xpassed|error))(?P<ran>)"
        r".{0,200}?\d (?:skipped|deselected)\b.{0,200} in [\d.]+s\b",  # pytest, nothing ran
        r"^(?P<ran>)No tests ran\b",  # Catch2
    )
]

CUT = "test output was removed since it exceeds the threshold"  # CTest leaves this in long output


@dataclass(frozen=True)
class TestCase:
    name: str  # classname::name
    outcome: str  # passed | failed | skipped
    requirements: tuple[str, ...]
    note: str = ""  # why this result is weaker than it looks, for a person to read
    looks_fine: bool = False  # it has no <failure>, <error> or <skipped> in the file, or it is a known failure


class NotJUnit(FormatError):
    """An XML file of another kind. A results folder often holds one, such as a coverage report."""


def find_junit(given: list[str], argument: str = "--junit") -> list[Path]:
    """The files behind each argument (a file, a folder or a pattern like reports/*.xml), each file once."""
    files: dict[Path, Path] = {}
    for arg in given:
        if not arg:  # to Path, "" is the current folder
            raise FormatError(Path(argument), ["an empty name (a variable that isn't set?)"])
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


def look_alikes(ids: Iterable[str]) -> list[list[str]]:
    """IDs that a test name can't tell apart: they differ only in capital letters, '-' and '_'."""
    groups: dict[str, list[str]] = {}
    for i in ids:
        groups.setdefault(_norm(i), []).append(i)
    return [group for group in groups.values() if len(group) > 1]


@lru_cache(maxsize=1)  # a run can have hundreds of files, all with the same IDs
def _name_patterns(ids: frozenset[str]) -> dict[str, tuple[str, re.Pattern]]:
    """ID -> (its normal form, a pattern that finds it in a lower-case test name).

    A wrong link can turn an untested requirement into a pass, so a doubtful name does not link."""
    norms = {i: _norm(i) for i in ids}
    known = {*norms.values()}
    parents = {n[:k] for n in known for k, char in enumerate(n) if char == "_" and n[:k] in known}
    patterns = {}
    for i, norm in norms.items():
        if not re.search(r"[^\W\d_]", i) or not re.search(r"[\W\d_]", i) or re.fullmatch(r"[^\W\d_]\d+", i):
            continue  # a plain number, a plain word, or one letter and a number (V1, S3) is in too many test names
        end = r"(?![\w-])(?!\.\d)"  # not REQ-10, REQ-1-2 or REQ-1.2
        if norm[-1].isdigit() and norm not in parents:
            end = rf"(?:{end}|(?=_[^\W\d_]{{2}}))"  # REQ_1_rejects_replay, but not REQ-1-SEC
        body = "[-_]".join(re.escape(part) for part in norm.split("_"))
        patterns[i] = norm, re.compile(rf"(?<![\w-])(?:disabled_)?(?:test_?)?{body}{end}")
    return patterns


def _planned(output: str) -> int:
    """How many checks a TAP program says it has (`1..5`). The output can hold that of several programs."""
    return sum(int(n) for n in re.findall(r"^1\.\.(\d{1,9})\s*(?:#.*)?$", output, re.MULTILINE))


def _broke_off(output: str, listed: int = 0) -> str:
    """What shows that a TAP program didn't get to its end, or "". `listed` is the number of tests its suite has."""
    # Meson adds the second one. Its file has a result for each check that ran, and none for the program
    ended = r"^Bail out!|^\(test program exited with status code -?\d+\)"
    said = re.search(ended, output, re.IGNORECASE | re.MULTILINE)
    if said:
        return f"its output says {said[0]!r}"
    planned = _planned(output)
    shown = max(listed, len(re.findall(r"^(?:not )?ok(?=\s|$)", output, re.MULTILINE)))
    return f"its output shows {shown} of {planned} planned checks" if shown < planned and CUT not in output else ""


def _miscounted(suite: ET.Element) -> str:
    """What doesn't fit in the plan or the numbers of a TAP program that Meson ran, or "".

    Meson reports an error for that, but not in its file, which then doesn't say either if the program crashed."""
    checks, output = suite.findall("testcase"), suite.findtext("system-out", "")  # Meson reads no TAP from stderr
    # Meson lists each line `ok 1 text` as a test "1 text", with the suite's name as its class and without a time
    meson = all(tc.get("classname") == suite.get("name") and tc.get("time") is None for tc in checks)
    numbers = [re.match(r"\d{0,9}", tc.get("name", ""))[0] for tc in checks]
    ran = len(re.findall(r"^(?:not )?ok", output, re.MULTILINE))
    if not (meson and all(numbers) and 0 < ran == len(numbers)):
        return ""
    plans = [int(n) for n in re.findall(r"^1\.\.(\d{1,9})", output, re.MULTILINE)]
    if len(plans) > 1:
        return f"its output has {len(plans)} plans"
    if plans and plans != [ran]:
        return f"its plan 1..{plans[0]} doesn't fit the {ran} checks that ran"
    last = max(map(int, numbers))
    return f"its checks are numbered up to {last}, but {ran} ran" if last != ran else ""


def _inside(output: str) -> tuple[str, str]:
    """(failed, skipped or "" for neither, a note), from what a test program printed.

    CTest, Meson and Bazel report a whole program as one passed test if it ended with 0, even if it skipped every check
    or one failed or never ran. TAP says how many checks there are, and which ones failed, were skipped or are still to
    do. Known summary lines say whether anything ran; other text is only quoted."""
    # TAP allows a check without a number, but only a plan (`1..3`) shows that a line `ok` or `not ok` is one
    rest = r"(?=\s|$).*" if re.search(r"^1\.\.\d", output, re.MULTILINE) else r" \d+\b.*"
    checks = re.findall(rf"^[ \t]*(?:not )?ok{rest}", output, re.MULTILINE)
    marked = [bool(re.search(r"#\s*(?:skip|todo)", c, re.IGNORECASE)) for c in checks]
    # An indented line belongs to a subtest, and the line of its parent sums it up
    own = [mark for c, mark in zip(checks, marked) if c.startswith(("ok", "not"))]
    failed = sum(c.startswith("not") and not mark for c, mark in zip(checks, marked))
    if failed:
        return "failed", f"{failed} of {len(checks)} checks inside it failed (not ok)"
    stopped = _broke_off(output)
    if stopped:
        return "failed", stopped
    skip_all = re.search(r"^1\.\.0\b.*#\s*skip", output, re.IGNORECASE | re.MULTILINE)
    if skip_all or (not checks and re.search(r"^1\.\.0\s*(?:#.*)?$", output, re.MULTILINE)):
        return "skipped", "the whole program was skipped"
    planned, skipped, notes = _planned(output), sum(marked), []
    if skipped:
        if skipped == len(checks) or 0 < planned <= sum(own):
            return "skipped", f"all {skipped} checks inside it were skipped"
        notes.append(f"{skipped} of {len(checks)} checks inside it were skipped")
    else:
        found = [m.groupdict() for rx in SUMMARIES for m in rx.finditer(output)]
        if found and not checks and all(int(m["ran"] or 0) <= int(m.get("skipped") or 0) for m in found):
            return "skipped", "its output says that no test ran"
        said = re.findall(r"\b[1-9]\d* skipped\b|\[  SKIPPED \] \d+ tests?\b", output)
        notes += [f"its output says {said[-1]!r}"] if said else []
    if CUT in output and (len(own) < planned or checks and not planned):
        notes.append("CTest cut its output, so a failed check in it may not show")
    return "", "; ".join(notes)


def _printed(element: ET.Element) -> str:
    """What a test or a suite printed, without colours."""
    output = "\n".join(e.text or "" for e in element if e.tag in ("system-out", "system-err"))
    # XML can't hold the escape character: CTest and Meson write it out, Bazel writes `?`, others drop it
    return re.sub(r"(?:\[NON-XML-CHAR-0x1B\]|\\x1b|\?)?\[[\d;]*m", "", output)


def _count(element: ET.Element, *names: str) -> int:
    return sum(int(n) for n in (element.get(name, "") for name in names) if n.isdecimal())


def _property(tc: ET.Element, name: str) -> list[str]:
    return [p.get("value", "") for p in tc.iter("property") if p.get("name") == name]


def _outcome(tc: ET.Element, output: str) -> tuple[str, str]:
    """(passed, failed or skipped, a note) for one <testcase>."""
    words = {w.lower(): w for w in (tc.get("status"), tc.get("result")) if w}  # GoogleTest writes both
    inside, note = _inside(output)
    skipped = tc.find("skipped")
    if "xfail" in (skipped.get("type", "") if skipped is not None else "") or "xfail" in words or _property(tc, "fail"):
        return "failed", KNOWN_FAILURE  # pytest; Qt Test 5; Playwright's test.fail()
    if inside == "failed":
        return "failed", note
    if tc.find("failure") is not None or tc.find("error") is not None:
        return "failed", ""
    failed = [words[w] for w in words if w in FAILED]
    if failed:
        return "failed", f"the result file says {failed[0]!r}"
    if skipped is not None or inside == "skipped":
        return "skipped", note
    other = [words[w] for w in words if w not in RAN]
    if other:
        return "skipped", "; ".join(filter(None, [f"the result file says {other[0]!r}", note]))
    retries = sum(e.tag in ("flakyFailure", "flakyError") for e in tc)
    if retries:
        note = "; ".join(filter(None, [f"it passed only after {retries} failed run(s)", note]))
    return "passed", note


def _is_class_name(suite: ET.Element) -> bool:
    """Whether the suite stands for a class. Then the tests' own class names say more: Surefire writes tests of an
    outer JUnit 5 class into the suite of a nested one, under its class name or its display name."""
    name = suite.get("name", "")
    classes = {t.get("classname") for t in suite} - {None, ""}
    return name in classes or any(c[:k] in classes for c in {*classes, name} for k, x in enumerate(c) if x == "$")


def _todo(suite: ET.Element) -> set[ET.Element]:
    """Tests that may be marked as to do. jest-junit writes `test.todo` like a pass, but leaves it out of the suite's
    count. Which ones they are is not written, so every test there that took no time is doubtful."""
    listed = suite.findall("testcase")
    if not suite.get("tests", "").isdecimal() or int(suite.get("tests")) >= len(listed):
        return set()
    return {tc for tc in listed if len(tc) == 0 and tc.get("time", "").strip("0.") == "" and tc.get("time")}


def _hidden_failures(
    root: ET.Element, cases: dict[ET.Element, TestCase], named: Callable[[str], set[str]]
) -> list[TestCase]:
    """A failed test for each suite that reports a failure which none of its tests has, such as a crash or a failed
    set-up, and for one whose program didn't get to its end. It links to what the suite's name and its tests link to."""
    found = []
    for suite in root.iter("testsuite"):
        inside = [cases[tc] for tc in suite.iter("testcase")]
        own = suite.find("error") is not None or suite.find("failure") is not None
        counts = ["failures"] if _property(suite, "QTestVersion") else ["failures", "errors"]  # Qt 5 counts messages
        note = "the suite reports a failure that none of its tests shows" if own or _count(suite, *counts) else ""
        note = note or _broke_off(_printed(suite), len(inside)) or _miscounted(suite)
        if own or (note and not any(c.outcome == "failed" for c in inside)):
            reqs = {i for c in inside for i in c.requirements} | named(suite.get("name", ""))
            found.append(TestCase(f"{suite.get('name', '')}::(suite)", "failed", tuple(sorted(reqs)), note, True))
    return found


def _parents_of_skipped(cases: list[TestCase]) -> list[TestCase]:
    """Go reports a parent test as passed even if its subtests (`Parent/child`) were skipped."""
    out = list(cases)
    names = {c.name for c in cases}
    children: dict[str, list[str]] = {}
    for n in sorted(range(len(out)), key=lambda n: -out[n].name.count("/")):  # deepest first
        c = out[n]
        inside = children.get(c.name, [])
        skipped = inside.count("skipped")
        if c.outcome == "passed" and skipped:
            if skipped == len(inside):
                c = replace(c, outcome="skipped", note="all its subtests were skipped")
            else:
                c = replace(c, note=f"{skipped} of its {len(inside)} subtests were skipped")
            out[n] = c
        for k, char in enumerate(c.name):
            if char == "/" and c.name[:k] in names:
                children.setdefault(c.name[:k], []).append(c.outcome)
    return out


def load_junit(path: str | Path, known_ids: set[str]) -> list[TestCase]:
    """Requirement IDs come from <property name="req"> or, failing that, from a known ID in a CTest label or in the
    class, test or suite name.

    The name match ignores case and treats '-' and '_' alike. Rules: docs/formats.md section 5.
    """
    path = Path(path)
    try:
        root = ET.fromstring(read_input(path))
    except (ET.ParseError, LookupError, ValueError) as e:  # the last two: an encoding Python can't read
        raise FormatError(path, [f"not valid XML: {e}"]) from None
    if root.tag not in ("testsuites", "testsuite"):
        raise NotJUnit(path, [f"not JUnit XML (root element is <{root.tag}>)"])
    by_name = _name_patterns(frozenset(known_ids))
    unclear = {i for group in look_alikes(known_ids) for i in group}

    def named(text: str) -> set[str]:
        text = text.lower()
        norm = _norm(text)
        return {i for i, (short, rx) in by_name.items() if short in norm and rx.search(text)}

    suites: dict[ET.Element, str] = {}  # element -> names of the suites around it; outer suites come first
    for suite in root.iter("testsuite"):
        around = suites.get(suite, "")
        if not _is_class_name(suite):
            around += f" {suite.get('name', '')}"
        suites.update(dict.fromkeys(suite, around))
    counts_assertions = any(_count(tc, "assertions") for tc in root.iter("testcase"))
    doubtful: dict[ET.Element, str] = {}  # tests that only look like a pass, and why
    programs: dict[ET.Element, str] = {}  # what a program printed, if that is not in its test but in the suite
    for suite in root.iter("testsuite"):
        # Bazel writes a program as the only test of a suite with the same name
        listed = suite.findall("testcase")
        if [tc.get("name") for tc in listed] == [suite.get("name")]:
            programs[listed[0]] = _printed(suite)
        # Only jest-junit's own root name: doctest and Catch2 count assertions there, pytest leaves out repeated runs
        if root.get("name") == "jest tests":
            why = "its suite lists tests it doesn't count (Jest: test.todo), and this one took 0 s"
            doubtful |= dict.fromkeys(_todo(suite), why)
        # Qt Test 5 writes a result for every test except a skipped one
        if suite.find("testcase[@result='pass']") is not None:
            silent = [tc for tc in suite.findall("testcase") if tc.get("result") is None]
            doubtful |= dict.fromkeys(silent, "the result file gives no result for it")
    cases: dict[ET.Element, TestCase] = {}
    for tc in root.iter("testcase"):
        name = f"{tc.get('classname', '')}::{tc.get('name', '')}"
        outcome, note = _outcome(tc, "\n".join([_printed(tc), programs.get(tc, "")]))
        if tc in doubtful and outcome == "passed":
            outcome, note = "skipped", doubtful[tc]
        elif outcome == "passed" and tc.get("assertions") == "0":
            if counts_assertions:
                outcome = "skipped"
            note = "; ".join(filter(None, ["it checked nothing that the test tool counted", note]))
        reqs = {*_property(tc, REQ_PROPERTY)}
        if not reqs:
            reqs = {i for value in _property(tc, LABELS_PROPERTY) for i in value.split(";") if i in known_ids}
            by_text = named(f"{name} {suites.get(tc, '')}")
            reqs |= by_text - unclear if outcome == "passed" else by_text  # one test can't cover them all
        shown = [tag for tag in ("failure", "error", "skipped") if tc.find(tag) is not None]
        looks_fine = not shown or (shown == ["skipped"] and note == KNOWN_FAILURE)
        cases[tc] = TestCase(name, outcome, tuple(sorted(reqs)), note, looks_fine)
    return _parents_of_skipped([*cases.values()]) + _hidden_failures(root, cases, named)


def unlinked_failures(tests: list[TestCase]) -> list[TestCase]:
    """Failed tests that are linked to no requirement, for a person to read. Known failures are left out, and so is a
    parent test whose subtest (`Parent/child`) failed, because Go reports both."""
    names = {t.name for t in tests if t.outcome == "failed"}
    parents = {n[:k] for n in names for k, char in enumerate(n) if char == "/" and n[:k] in names}
    return [
        t
        for t in tests
        if t.outcome == "failed" and not t.requirements and t.note != KNOWN_FAILURE and t.name not in parents
    ]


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
                close = [name for name in by_name if name.endswith(f"::{wanted}")]
                hint = f", did you mean {close[0]!r}?" if close else ""
                problems.append(f"links file, {req}: no test is named {wanted!r}{hint}")
            for n in found:
                added.setdefault(n, set()).add(req)
    linked = [
        replace(t, requirements=tuple(sorted({*t.requirements, *added[n]}))) if n in added else t
        for n, t in enumerate(tests)
    ]
    return linked, problems
