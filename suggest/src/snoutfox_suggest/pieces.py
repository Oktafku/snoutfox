"""The pieces a user already has: requirements, test names and lines of notes, each as one text to compare."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from snoutfox.formats import Requirement
from snoutfox.junit import TestCase


@dataclass(frozen=True)
class Piece:
    label: str  # what a person looks for: "requirement R1", "test pkg.mod::name"
    text: str
    loose: bool = True  # test names and notes: short and many, so matched more strictly than requirements


def readable(test: str) -> str:
    """`pkg.TestLogin::test_wrongPassword[tls]` becomes `wrong password`."""
    name = re.sub(r"[\[(].*", "", test.rsplit("::", 1)[-1])
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name)
    return re.sub(r"^test ", "", " ".join(re.findall(r"[^\W_]+", spaced)).lower())


def from_requirements(reqs: list[Requirement]) -> list[Piece]:
    return [Piece(f"requirement {r.id}", r.statement, loose=False) for r in reqs]


def from_tests(tests: list[TestCase], listed: set[str]) -> list[Piece]:
    """Tests that name a listed requirement are left out: the requirement stands for them. So are repeats that differ
    only in their parameters, and tests that did not pass."""
    found = {}
    for t in tests:
        text = readable(t.name)
        if t.outcome == "passed" and text and not listed.intersection(t.requirements):
            found.setdefault(re.sub(r"\[.*", "", t.name), text)
    return [Piece(f"test {name}", text) for name, text in found.items()]


def from_notes(path: Path) -> list[Piece]:
    """One piece per line that has at least three words."""
    lines = path.read_text(encoding="utf-8").splitlines()
    return [Piece(f"{path.name} line {n}", t.strip()) for n, t in enumerate(lines, 1) if len(t.split()) > 2]
