"""Command line: `evidence validate` checks the input files, `evidence check` judges them and writes the report."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .formats import (
    FormatError,
    cross_check,
    load_mapping,
    load_pack,
    load_requirements,
    load_results,
)
from .judge import GAPS, judge, ranked_gaps
from .junit import load_junit
from .report import build_report, load_previous, write_report


def _load(args: argparse.Namespace):
    """Load and cross-check all inputs. Returns (reqs, results, tests) or None after printing problems."""
    try:
        mapping = load_mapping(args.mapping) if args.mapping else None
        reqs = load_requirements(args.requirements, mapping)
        results = load_results(args.results) if args.results else None
        packs = [load_pack(p) for p in args.pack]
        tests = [t for j in args.junit for t in load_junit(j, {r.id for r in reqs})]
    except FormatError as e:
        print(f"invalid: {e.path}", file=sys.stderr)
        for p in e.problems:
            print(f"  - {p}", file=sys.stderr)
        return None
    problems = cross_check(reqs, results, packs)
    known = {r.id for r in reqs}
    problems += sorted({f"test {t.name} names unknown requirement {i}"
                        for t in tests for i in t.requirements if i not in known})
    if problems:
        print("invalid: files do not agree", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return None
    return reqs, results, packs, tests


def _validate(args: argparse.Namespace) -> int:
    loaded = _load(args)
    if loaded is None:
        return 2
    reqs, results, packs, tests = loaded
    n_res = len(results.results) if results else 0
    print(f"ok: {len(reqs)} requirements, {n_res} results, {len(tests)} tests, "
          f"{len(packs)} clause pack(s)")
    return 0


def _check(args: argparse.Namespace) -> int:
    loaded = _load(args)
    if loaded is None:
        return 2
    reqs, results, packs, tests = loaded
    if args.previous and not args.report_dir:
        print("invalid: --previous needs --report-dir", file=sys.stderr)
        return 2
    verdicts = judge(reqs, results, tests)
    if args.report_dir:
        try:
            previous = load_previous(args.previous) if args.previous else None
        except FormatError as e:
            print(f"invalid: {e.path}: {'; '.join(e.problems)}", file=sys.stderr)
            return 2
        inputs = [("requirements", args.requirements)]
        inputs += [("mapping", args.mapping)] if args.mapping else []
        inputs += [("results", args.results)] if args.results else []
        inputs += [("junit", j) for j in args.junit] + [("pack", p) for p in args.pack]
        report = build_report(verdicts, results, packs, [(r, Path(p)) for r, p in inputs], previous)
        for path in write_report(report, args.report_dir):
            print(f"wrote {path}")
    counts = {s: sum(v.status == s for v in verdicts) for s in ("pass", *GAPS)}
    print(", ".join(f"{n} {s}" for s, n in counts.items()))
    gaps = ranked_gaps(verdicts)
    if gaps:
        print("\nGaps, highest risk first:")
        for v in gaps:
            print(f"  {v.requirement.risk:>2}  {v.status:<9}  {v.requirement.id}: {v.reason}")
    return 1 if gaps else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evidence")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func, help_text in (
        ("validate", _validate, "check the input files against the formats"),
        ("check", _check, "judge requirements against results and tests; exit 1 on any gap"),
    ):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--requirements", required=True)
        p.add_argument("--mapping", help="column mapping (TOML) for a tool export")
        p.add_argument("--results", help="metric results (JSON)")
        p.add_argument("--junit", action="append", default=[], help="JUnit XML; repeatable")
        p.add_argument("--pack", action="append", default=[], help="clause pack (TOML); repeatable")
        if name == "check":
            p.add_argument("--report-dir", help="write evidence-<release>.json and .md here")
            p.add_argument("--previous", help="earlier report JSON to diff against (needs --report-dir)")
        p.set_defaults(func=func)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
