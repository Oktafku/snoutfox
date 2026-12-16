"""Command line. Milestone 1 has one command: validate the input files."""

from __future__ import annotations

import argparse
import sys

from .formats import FormatError, cross_check, load_pack, load_requirements, load_results


def _validate(args: argparse.Namespace) -> int:
    try:
        reqs = load_requirements(args.requirements)
        results = load_results(args.results) if args.results else None
        packs = [load_pack(p) for p in args.pack]
    except FormatError as e:
        print(f"invalid: {e.path}", file=sys.stderr)
        for p in e.problems:
            print(f"  - {p}", file=sys.stderr)
        return 2
    problems = cross_check(reqs, results, packs)
    if problems:
        print("invalid: files do not agree", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        return 2
    n_res = len(results.results) if results else 0
    print(f"ok: {len(reqs)} requirements, {n_res} results, {len(packs)} clause pack(s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="evidence")
    sub = parser.add_subparsers(dest="command", required=True)
    v = sub.add_parser("validate", help="check the input files against the v0 formats")
    v.add_argument("--requirements", required=True)
    v.add_argument("--results")
    v.add_argument("--pack", action="append", default=[], help="clause pack (TOML); repeatable")
    v.set_defaults(func=_validate)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
