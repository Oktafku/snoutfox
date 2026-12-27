"""Readers and validators for the input files (v1). Spec: docs/formats.md."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import sys
import tomllib
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

COMPARATORS = {"<=", ">=", "<", ">", "=="}
REQUIREMENT_COLUMNS = [
    "id",
    "statement",
    "metric",
    "comparator",
    "threshold",
    "rationale",
    "impact",
    "likelihood",
    "change",
    "clauses",
    "component",
]
OPTIONAL_COLUMNS = {"metric", "comparator", "threshold", "rationale", "statement", "clauses", "component"}
RESULTS_SCHEMA = "evidence-results/1"
PACK_SCHEMA = "evidence-pack/1"
BUNDLED_PACKS = Path(__file__).parent / "packs"
SHA256: dict[Path, str] = {}  # of each input, for the report


class FormatError(ValueError):
    """Raised with every problem found in one file, not only the first."""

    def __init__(self, path: Path, problems: list[str]):
        self.path, self.problems = path, problems
        super().__init__(f"{path}: " + "; ".join(problems))


@dataclass(frozen=True)
class Requirement:
    id: str
    statement: str
    metric: str | None  # None: verified by linked tests passing, no measured value
    comparator: str | None
    threshold: float | None
    rationale: str
    impact: int
    likelihood: int
    change: int
    clauses: tuple[str, ...]
    components: tuple[str, ...] = ()  # parts of the system the requirement applies to

    @property
    def risk(self) -> int:
        return self.impact * self.likelihood * self.change

    @property
    def measured(self) -> bool:
        return self.metric is not None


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
    text: str = ""  # the wording, for people; the judge never uses it


@dataclass(frozen=True)
class Pack:
    id: str
    title: str
    status: str
    source: str
    clauses: tuple[Clause, ...]

    def clause_ids(self) -> set[str]:
        return {f"{self.id}:{c.id}" for c in self.clauses}


def read_input(path: Path) -> bytes:
    """Read once and hash the same bytes: at a second read a pipe is empty and a file may have changed."""
    data = path.read_bytes()
    SHA256[path] = hashlib.sha256(data).hexdigest()
    return data


def _score(raw: str, field: str, row: str, problems: list[str]) -> int:
    if raw not in {"1", "2", "3"}:
        problems.append(f"{row}: {field} must be 1, 2 or 3, got {raw!r}")
        return 0
    return int(raw)


def load_toml(path: Path) -> dict:
    try:
        return tomllib.loads(read_input(path).decode("utf-8-sig"))
    except (ValueError, RecursionError) as e:  # also text that is not UTF-8
        raise FormatError(path, [f"not valid TOML: {e}"]) from None


def load_json(path: Path):
    try:
        data = json.loads(read_input(path).decode("utf-8-sig"))
        json.dumps(data, ensure_ascii=False).encode()  # a lone surrogate can be read but not written to a report
    except (ValueError, RecursionError) as e:
        raise FormatError(path, [f"not valid JSON: {e}"]) from None
    return data


def load_mapping(path: str | Path) -> dict:
    """Column mapping for a tool export (DOORS, codebeamer, Jira CSV, ...). Spec: docs/formats.md section 4."""
    path = Path(path)
    data = load_toml(path)
    columns, defaults = data.get("columns", {}), data.get("defaults", {})
    if not isinstance(columns, dict) or not isinstance(defaults, dict):
        raise FormatError(path, ["columns and defaults must be tables"])
    problems = [f"unknown field {k!r}" for k in [*columns, *defaults] if k not in REQUIREMENT_COLUMNS]
    problems += [f"column name for {k!r} must be text" for k, v in columns.items() if not isinstance(v, str)]
    separator = data.get("clause_separator", ";")
    if not isinstance(separator, str) or not separator:
        problems.append("clause_separator must be text")
    if problems:
        raise FormatError(path, problems)
    return {
        "columns": columns,
        "defaults": {k: str(v) for k, v in defaults.items()},
        "clause_separator": separator,
    }


def load_links(path: str | Path) -> dict[str, list[str]]:
    """Requirement ID -> names of the tests that verify it. Spec: docs/formats.md section 5."""
    path = Path(path)
    links = load_toml(path).get("links")
    if not isinstance(links, dict):
        raise FormatError(path, ["the [links] table is missing"])
    problems = [
        f"{i}: must be a list of test names (an ID with a dot needs quotes)"
        for i, names in links.items()
        if not isinstance(names, list) or not names or not all(isinstance(n, str) for n in names)
    ]
    if problems:
        raise FormatError(path, problems)
    return links


def load_requirements(path: str | Path, mapping: dict | None = None) -> list[Requirement]:
    path = Path(path)
    own_names = mapping is not None  # a tool export can have an `Impact` column that means something else
    mapping = mapping or {"columns": {}, "defaults": {}, "clause_separator": ";"}
    source = {f: mapping["columns"].get(f, f) for f in REQUIREMENT_COLUMNS}
    problems: list[str] = []
    raws: list[dict] = []
    lines: list[int] = []  # the line where each row ends: a cell can hold a line break, and a line can be blank
    good = 0  # lines read without a CSV error
    try:
        with io.StringIO(read_input(path).decode("utf-8-sig"), newline="") as f:
            first = f.readline()
            f.seek(0)
            # Excel writes ";" where the comma is the decimal sign
            reader = csv.DictReader(f, delimiter=";" if first.count(";") > first.count(",") else ",", strict=True)
            header = reader.fieldnames or []
            good = reader.line_num
            almost = [c for c in header if c.strip().lower() in {*REQUIREMENT_COLUMNS} - {*header}]
            if almost and not own_names:
                raise FormatError(path, [f"column {c!r} must be written {c.strip().lower()!r}" for c in almost])
            required = [c for c in REQUIREMENT_COLUMNS if c in mapping["columns"] or c not in OPTIONAL_COLUMNS]
            missing = [source[c] for c in required if source[c] not in header and c not in mapping["defaults"]]
            if missing:
                raise FormatError(path, [f"missing columns: {', '.join(missing)}"])
            double = [c for c in source.values() if header.count(c) > 1]
            if double:
                raise FormatError(path, [f"more than one column is named {', '.join(map(repr, double))}"])
            for raw in reader:
                raws.append(raw)
                good = reader.line_num
                lines.append(good)
            problems += [
                f"line {n}: more cells than columns (put text that holds the separator in quotes)"
                for n, raw in zip(lines, raws)
                if any(raw.get(None, []))
            ]
            rows = [
                {
                    f: (raw.get(source[f]) if source[f] in header else mapping["defaults"].get(f)) or ""
                    for f in REQUIREMENT_COLUMNS
                }
                for raw in raws
            ]
    except UnicodeDecodeError as e:
        raise FormatError(path, [f"not valid CSV: {e}"]) from None
    except csv.Error as e:
        hint = " (is a quote not closed?)" if "end of data" in str(e) else ""
        raise FormatError(path, [f"line {good + 1}: not valid CSV: {e}{hint}"]) from None
    reqs, seen = [], set()
    for n, r in zip(lines, rows):
        r = {k: v.strip() for k, v in r.items()}
        rid = r["id"]
        where = f"line {n} ({rid or 'no id'})"
        if not rid:
            problems.append(f"{where}: id is empty")
        elif rid in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(rid)
        metric, comparator, threshold = r["metric"] or None, r["comparator"] or None, None
        given = [x for x in (r["metric"], r["comparator"], r["threshold"]) if x]
        if given and len(given) < 3:
            problems.append(f"{where}: metric, comparator and threshold go together (all or none)")
        elif given:
            if comparator not in COMPARATORS:
                problems.append(f"{where}: comparator must be one of {sorted(COMPARATORS)}")
            try:
                threshold = float(r["threshold"])
                if not math.isfinite(threshold):
                    raise ValueError
            except ValueError:
                problems.append(f"{where}: threshold is not a number: {r['threshold']!r} (use a decimal point)")
            if not r["rationale"]:
                problems.append(f"{where}: rationale is empty (every threshold needs a reason)")
        scores = [_score(r[k], k, where, problems) for k in ("impact", "likelihood", "change")]
        sep = mapping["clause_separator"]
        clauses = tuple(c.strip() for c in r["clauses"].split(sep) if c.strip())
        components = tuple(c.strip() for c in r["component"].split(sep) if c.strip())
        reqs.append(
            Requirement(
                rid, r["statement"], metric, comparator, threshold, r["rationale"], *scores, clauses, components
            )
        )
    if not rows:
        problems.append("no requirements")
    if problems:
        raise FormatError(path, problems)
    return reqs


def load_results(path: str | Path) -> Results:
    path = Path(path)
    data = load_json(path)
    problems: list[str] = []
    if not isinstance(data, dict):
        raise FormatError(path, ["top level must be an object"])
    if data.get("schema") not in (RESULTS_SCHEMA, "evidence-results/0"):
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
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not abs(value) <= sys.float_info.max:
            problems.append(f"{where}: value must be a finite number")
            continue
        if not all(isinstance(item.get(k), str) and item[k] for k in ("requirement", "metric")):
            problems.append(f"{where}: requirement and metric are required")
            continue
        source = item.get("source")
        if source is not None and not isinstance(source, str):  # its type was never fixed
            source = json.dumps(source, ensure_ascii=False)
        results.append(Result(item["requirement"], item["metric"], float(value), source))
    if problems:
        raise FormatError(path, problems)
    return Results(data["release"], data["generated_at"], data.get("commit"), tuple(results))


def bundled_packs() -> list[str]:
    return sorted(p.stem for p in BUNDLED_PACKS.glob("*.toml"))


def resolve_pack(arg: str) -> tuple[Path, bool]:
    """A clause pack argument is a TOML file or the name of a pack shipped in the package. Returns (path, bundled)."""
    if Path(arg).is_file():
        return Path(arg), False
    if arg in bundled_packs():
        return BUNDLED_PACKS / f"{arg}.toml", True
    raise FormatError(Path(arg), [f"no such file, and not a bundled pack ({', '.join(bundled_packs())})"])


def load_pack(path: str | Path) -> Pack:
    path = Path(path)
    data = load_toml(path)
    problems: list[str] = []
    if data.get("schema") not in (PACK_SCHEMA, "evidence-pack/0"):
        problems.append(f"schema must be {PACK_SCHEMA!r}")
    for key in ("id", "title", "status", "source"):
        if not isinstance(data.get(key), str) or not data.get(key):
            problems.append(f"{key} is missing")
    clauses, seen = [], set()
    items = data.get("clauses", [])
    for i, c in enumerate(items if isinstance(items, list) else []):
        if not isinstance(c, dict) or not all(isinstance(c.get(k), str) and c.get(k) for k in ("id", "ref", "title")):
            problems.append(f"clauses[{i}]: id, ref and title are required")
            continue
        if c["id"] in seen:
            problems.append(f"clauses[{i}]: duplicate id {c['id']!r}")
        seen.add(c["id"])
        clauses.append(Clause(c["id"], c["ref"], c["title"], " ".join(str(c.get("text", "")).split())))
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
            elif not req.measured:
                problems.append(f"{res.requirement}: has a result but no metric in the requirements")
            elif req.metric != res.metric:
                problems.append(
                    f"{res.requirement}: result metric {res.metric!r} does not match requirement metric {req.metric!r}"
                )
        times = Counter(res.requirement for res in results.results)
        problems += [f"{i}: more than one result in the same run" for i in sorted(times) if times[i] > 1]
    if packs:
        known = set().union(*(p.clause_ids() for p in packs))
        for r in reqs:
            for c in r.clauses:
                if c not in known:
                    problems.append(f"{r.id}: clause {c!r} is not in the loaded packs (list: `snoutfox clauses PACK`)")
    return problems
