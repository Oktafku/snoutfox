"""Judge each requirement against its result and linked tests, and rank the gaps by risk."""

from __future__ import annotations

import operator
from dataclasses import dataclass

from .formats import Requirement, Results
from .junit import TestCase

OPS = {"<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt, "==": operator.eq}

PASS, FAIL, NO_RESULT, UNTESTED = "pass", "fail", "no result", "untested"
GAPS = (FAIL, NO_RESULT, UNTESTED)


def exact(number: float) -> str:
    """With all its digits, so that two limits that differ never look the same."""
    return repr(number).removesuffix(".0")


def rounded(value: float | None, comparator: str, threshold: float) -> str:
    """With six digits, or with all of them if rounding would move the value to the other side of its limit."""
    if value is None:
        return ""
    short, holds = f"{value:g}", OPS[comparator]
    return short if holds(float(short), threshold) == holds(value, threshold) else exact(value)


@dataclass(frozen=True)
class Verdict:
    requirement: Requirement
    status: str
    value: float | None
    tests: tuple[TestCase, ...]  # every linked test, also the skipped ones
    reason: str
    source: str | None = None  # where the value comes from, for people

    @property
    def tests_passed(self) -> int:
        return sum(t.outcome == "passed" for t in self.tests)

    @property
    def tests_not_run(self) -> int:
        return sum(t.outcome == "skipped" for t in self.tests)

    @property
    def failed_tests(self) -> tuple[str, ...]:
        return tuple(t.name for t in self.tests if t.outcome == "failed")


def judge(reqs: list[Requirement], results: Results | None, tests: list[TestCase]) -> list[Verdict]:
    results_by_id = {r.requirement: r for r in (results.results if results else ())}
    by_id: dict[str, list[TestCase]] = {}
    for t in tests:
        for i in t.requirements:
            by_id.setdefault(i, []).append(t)
    verdicts = []
    for req in reqs:
        named = by_id.get(req.id, [])
        linked = [t for t in named if t.outcome != "skipped"]
        failed = sum(t.outcome == "failed" for t in linked)
        passed = len(linked) - failed
        result = results_by_id.get(req.id)
        value, source = (result.value, result.source) if result else (None, None)
        not_run = f"; {len(named) - len(linked)} linked test(s) count as not run" if len(named) > len(linked) else ""
        if req.measured:
            limit = f"{req.comparator} {exact(req.threshold)}"
            measured = rounded(value, req.comparator, req.threshold)
            if value is None and failed:
                status, reason = FAIL, f"no measured value in this run, and {failed} linked test(s) failed"
            elif value is None:
                status, reason = NO_RESULT, "no measured value in this run"
            elif not OPS[req.comparator](value, req.threshold):
                status, reason = FAIL, f"{measured} is not {limit}"
            elif failed:
                status, reason = FAIL, f"value within threshold, but {failed} linked test(s) failed"
            else:
                status, reason = PASS, f"{measured} {limit}{not_run}"
        else:
            if failed:
                status, reason = FAIL, f"{failed} of {len(linked)} linked test(s) failed"
            elif passed:
                part = sum(bool(t.note) for t in linked)
                noted = f", {part} of them with a note" if part else ""
                status, reason = PASS, f"{passed} linked test(s) passed{noted}{not_run}; no acceptance criterion"
            elif named:
                status, reason = UNTESTED, f"no metric, and its {len(named)} linked test(s) count as not run"
            else:
                status, reason = UNTESTED, "no metric and no linked test"
        verdicts.append(Verdict(req, status, value, tuple(named), reason, source))
    return verdicts


def ranked_gaps(verdicts: list[Verdict]) -> list[Verdict]:
    """Failures and missing evidence, highest risk first."""
    gaps = [v for v in verdicts if v.status in GAPS]
    return sorted(gaps, key=lambda v: (-v.requirement.risk, GAPS.index(v.status), v.requirement.id))
