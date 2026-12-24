"""Read JUnit XML test results and link each test case to requirement IDs."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from .formats import FormatError

REQ_PROPERTY = "req"  # written by the pytest plugin; other runners can write the same property


@dataclass(frozen=True)
class TestCase:
    name: str  # classname::name
    outcome: str  # passed | failed | skipped
    requirements: tuple[str, ...]


def _norm(text: str) -> str:
    """Lower case with '-' as '_', so `REQ-1` matches a Rust or Go test name like `req_1::works`."""
    return text.lower().replace("-", "_")


def load_junit(path: str | Path, known_ids: set[str]) -> list[TestCase]:
    """Requirement IDs come from <property name="req"> or, failing that, from a known ID in the test name.

    The name match ignores case and treats '-' and '_' alike; the ID must stand as a whole word.
    """
    path = Path(path)
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, LookupError, ValueError) as e:  # the last two: an encoding Python can't read
        raise FormatError(path, [f"not valid XML: {e}"]) from None
    if root.tag not in ("testsuites", "testsuite"):
        raise FormatError(path, [f"not JUnit XML (root element is <{root.tag}>)"])
    by_name = {i: re.compile(rf"(?<!\w){re.escape(_norm(i))}(?!\w)") for i in known_ids}
    cases = []
    for tc in root.iter("testcase"):
        name = f"{tc.get('classname', '')}::{tc.get('name', '')}"
        if tc.find("failure") is not None or tc.find("error") is not None:
            outcome = "failed"
        elif tc.find("skipped") is not None:
            outcome = "skipped"
        else:
            outcome = "passed"
        reqs = [p.get("value", "") for p in tc.iter("property") if p.get("name") == REQ_PROPERTY]
        if not reqs:
            reqs = [i for i, rx in by_name.items() if rx.search(_norm(name))]
        cases.append(TestCase(name, outcome, tuple(sorted(set(reqs)))))
    return cases
