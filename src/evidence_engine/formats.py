"""Readers and validators for the three input formats (v0). Spec: docs/formats.md."""

from __future__ import annotations

import csv
import json
import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

COMPARATORS = {"<=", ">=", "<", ">", "=="}
REQUIREMENT_COLUMNS = [
    "id", "statement", "metric", "comparator", "threshold", "rationale",
    "impact", "likelihood", "change", "clauses",
]
RESULTS_SCHEMA = "evidence-results/0"
PACK_SCHEMA = "evidence-pack/0"


class FormatError(ValueError):
    """Raised with every problem found in one file, not only the first."""

    def __init__(self, path: Path, problems: list[str]):
        self.path, self.problems = path, problems
        super().__init__(f"{path}: " + "; ".join(problems))


@dataclass(frozen=True)
class Requirement:
    id: str
    statement: str
    metric: str
    comparator: str
    threshold: float
    rationale: str
    impact: int
    likelihood: int
    change: int
    clauses: tuple[str, ...]

    @property
    def risk(self) -> int:
        return self.impact * self.likelihood * self.change


@dataclass(frozen=True)
class Result:
    requirement: str
    metric: str
    value: float
    source: str | None = None


@dataclass(frozen=True)
class Results:
    release: str
    generated_at: str
    commit: str | None
    results: tuple[Result, ...]


@dataclass(frozen=True)
class Clause:
    id: str
    ref: str
    title: str


@dataclass(frozen=True)
class Pack:
    id: str
    title: str
    status: str
    source: str
    clauses: tuple[Clause, ...]

    def clause_ids(self) -> set[str]:
        return {f"{self.id}:{c.id}" for c in self.clauses}


def _score(raw: str, field: str, row: str, problems: list[str]) -> int:
    if raw not in {"1", "2", "3"}:
        problems.append(f"{row}: {field} must be 1, 2 or 3, got {raw!r}")
        return 0
    return int(raw)


def load_requirements(path: str | Path) -> list[Requirement]:
    path = Path(path)
    problems: list[str] = []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = [c for c in REQUIREMENT_COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise FormatError(path, [f"missing columns: {', '.join(missing)}"])
        rows = list(reader)
    reqs, seen = [], set()
    for n, r in enumerate(rows, start=2):
        rid = (r["id"] or "").strip()
        where = f"line {n} ({rid or 'no id'})"
        if not rid:
            problems.append(f"{where}: id is empty")
        elif rid in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(rid)
        if not (r["metric"] or "").strip():
            problems.append(f"{where}: metric is empty")
        if r["comparator"] not in COMPARATORS:
            problems.append(f"{where}: comparator must be one of {sorted(COMPARATORS)}")
        try:
            threshold = float(r["threshold"])
            if not math.isfinite(threshold):
                raise ValueError
        except (TypeError, ValueError):
            problems.append(f"{where}: threshold is not a number")
            threshold = math.nan
        if not (r["rationale"] or "").strip():
            problems.append(f"{where}: rationale is empty (every threshold needs a reason)")
        scores = [_score((r[k] or "").strip(), k, where, problems)
                  for k in ("impact", "likelihood", "change")]
        clauses = tuple(c.strip() for c in (r["clauses"] or "").split(";") if c.strip())
        reqs.append(Requirement(rid, (r["statement"] or "").strip(), (r["metric"] or "").strip(),
                                r["comparator"], threshold, (r["rationale"] or "").strip(),
                                *scores, clauses))
    if not rows:
        problems.append("no requirements")
    if problems:
        raise FormatError(path, problems)
    return reqs


def load_results(path: str | Path) -> Results:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise FormatError(path, [f"not valid JSON: {e}"]) from None
    problems: list[str] = []
    if not isinstance(data, dict):
        raise FormatError(path, ["top level must be an object"])
    if data.get("schema") != RESULTS_SCHEMA:
        problems.append(f"schema must be {RESULTS_SCHEMA!r}")
    for key in ("release", "generated_at"):
        if not isinstance(data.get(key), str) or not data.get(key):
            problems.append(f"{key} is missing")
    items = data.get("results")
    if not isinstance(items, list):
        problems.append("results must be a list")
        items = []
    results = []
    for i, item in enumerate(items):
        where = f"results[{i}]"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be an object")
            continue
        value = item.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            problems.append(f"{where}: value must be a finite number")
            continue
        if not item.get("requirement") or not item.get("metric"):
            problems.append(f"{where}: requirement and metric are required")
            continue
        results.append(Result(item["requirement"], item["metric"], float(value), item.get("source")))
    if problems:
        raise FormatError(path, problems)
    return Results(data["release"], data["generated_at"], data.get("commit"), tuple(results))


def load_pack(path: str | Path) -> Pack:
    path = Path(path)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise FormatError(path, [f"not valid TOML: {e}"]) from None
    problems: list[str] = []
    if data.get("schema") != PACK_SCHEMA:
        problems.append(f"schema must be {PACK_SCHEMA!r}")
    for key in ("id", "title", "status", "source"):
        if not isinstance(data.get(key), str) or not data.get(key):
            problems.append(f"{key} is missing")
    clauses, seen = [], set()
    for i, c in enumerate(data.get("clauses", [])):
        if not all(isinstance(c.get(k), str) and c.get(k) for k in ("id", "ref", "title")):
            problems.append(f"clauses[{i}]: id, ref and title are required")
            continue
        if c["id"] in seen:
            problems.append(f"clauses[{i}]: duplicate id {c['id']!r}")
        seen.add(c["id"])
        clauses.append(Clause(c["id"], c["ref"], c["title"]))
    if not clauses:
        problems.append("no clauses")
    if problems:
        raise FormatError(path, problems)
    return Pack(data["id"], data["title"], data["status"], data["source"], tuple(clauses))


def cross_check(reqs: list[Requirement], results: Results | None, packs: list[Pack]) -> list[str]:
    """Problems that only show when the files are read together."""
    problems: list[str] = []
    by_id = {r.id: r for r in reqs}
    if results:
        for res in results.results:
            req = by_id.get(res.requirement)
            if req is None:
                problems.append(f"result for unknown requirement {res.requirement}")
            elif req.metric != res.metric:
                problems.append(f"{res.requirement}: result metric {res.metric!r} "
                                f"does not match requirement metric {req.metric!r}")
    if packs:
        known = set().union(*(p.clause_ids() for p in packs))
        for r in reqs:
            for c in r.clauses:
                if c not in known:
                    problems.append(f"{r.id}: clause {c!r} is not in the loaded packs")
    return problems
