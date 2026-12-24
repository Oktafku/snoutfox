"""Judge each requirement against its result and linked tests, and rank the gaps by risk."""

from __future__ import annotations

import operator
from dataclasses import dataclass

from .formats import Requirement, Results
from .junit import TestCase

OPS = {"<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt, "==": operator.eq}

PASS, FAIL, NO_RESULT, UNTESTED = "pass", "fail", "no result", "untested"
GAPS = (FAIL, NO_RESULT, UNTESTED)


@dataclass(frozen=True)
class Verdict:
    requirement: Requirement
    status: str
    value: float | None
    tests_passed: int
    failed_tests: tuple[str, ...]
    reason: str

    @property
    def tests_failed(self) -> int:
        return len(self.failed_tests)


def judge(reqs: list[Requirement], results: Results | None, tests: list[TestCase]) -> list[Verdict]:
    values = {r.requirement: r.value for r in (results.results if results else ())}
    verdicts = []
    for req in reqs:
        linked = [t for t in tests if req.id in t.requirements and t.outcome != "skipped"]
        passed = sum(t.outcome == "passed" for t in linked)
        failed_tests = tuple(t.name for t in linked if t.outcome != "passed")
        failed = len(failed_tests)
        value = values.get(req.id)
        if req.measured:
            if value is None:
                status, reason = NO_RESULT, "no measured value in this run"
            elif not OPS[req.comparator](value, req.threshold):
                status, reason = FAIL, f"{value:g} is not {req.comparator} {req.threshold:g}"
            elif failed:
                status, reason = FAIL, f"value within threshold, but {failed} linked test(s) failed"
            else:
                status, reason = PASS, f"{value:g} {req.comparator} {req.threshold:g}"
        else:
            if failed:
                status, reason = FAIL, f"{failed} of {len(linked)} linked test(s) failed"
            elif passed:
                status, reason = PASS, f"{passed} linked test(s) passed; no acceptance criterion"
            else:
                status, reason = UNTESTED, "no metric and no linked test"
        verdicts.append(Verdict(req, status, value, passed, failed_tests, reason))
    return verdicts


def ranked_gaps(verdicts: list[Verdict]) -> list[Verdict]:
    """Failures and missing evidence, highest risk first."""
    gaps = [v for v in verdicts if v.status in GAPS]
    return sorted(gaps, key=lambda v: (-v.requirement.risk, GAPS.index(v.status), v.requirement.id))
