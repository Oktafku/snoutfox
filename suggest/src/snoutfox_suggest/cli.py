"""Command line: for each clause that no requirement names, list the closest requirements, tests and notes.

Input files are never changed."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from snoutfox.cli import _say
from snoutfox.formats import FormatError, load_mapping, load_requirements
from snoutfox.junit import load_junit

from . import model
from .pieces import from_notes, from_requirements, from_tests
from .suggest import LIMIT, closest, load_clauses, load_examples

NOTICE = (
    "Suggestions only, from text similarity. A person must answer each row. "
    "They can be wrong or miss a better match. Informative, not legal advice."
)
OWN_MODEL = (
    "note: your function {} receives the texts of your requirements, tests and notes. What it does with them, "
    "including sending them anywhere, is outside this add-on."
)
NOTHING = "Nothing close found. This does not mean that nothing covers it."
COLUMNS = (
    "clause",
    "clause_text",
    *(f"closest_{n}" for n in range(1, LIMIT + 1)),
    "answer (covered by ... / does not apply because ... / to do)",
    "notice",
    "model",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="snoutfox-suggest", description=NOTICE)
    parser.add_argument("--requirements", help="requirements file (CSV)")
    parser.add_argument("--mapping", help="column mapping (TOML) for a tool export")
    parser.add_argument("--junit", action="append", default=[], help="JUnit XML test results; may be repeated")
    parser.add_argument("--notes", action="append", default=[], type=Path, help="text file, one item per line")
    parser.add_argument("--pack", choices=["cra"], default="cra")
    parser.add_argument("--out", required=True, type=Path, help="review file to write (CSV); must not exist yet")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--model-dir", type=Path, default=model.DEFAULT_DIR, help="folder with the model files")
    source.add_argument("--embedder", metavar="MODULE:FUNCTION", help="your own embedding function instead")
    args = parser.parse_args(argv)
    if not (args.requirements or args.junit or args.notes):
        parser.error("give at least one of --requirements, --junit, --notes")
    try:
        reqs = []
        if args.requirements:
            reqs = load_requirements(args.requirements, load_mapping(args.mapping) if args.mapping else None)
        ids = {r.id for r in reqs}
        pieces = from_requirements(reqs)
        pieces += from_tests([t for path in args.junit for t in load_junit(path, ids)], ids)
        pieces += [p for path in args.notes for p in from_notes(path)]
        if args.out.exists():
            raise model.ModelError(f"{args.out} already exists and may hold answers; choose another name")
        clauses = load_clauses(args.pack)
        named = {c for r in reqs for c in r.clauses}
        still_open = {c: text for c, text in clauses.items() if c not in named}
        if args.embedder:
            embed, used = model.load_own(args.embedder), f"own function {args.embedder}"
            print(OWN_MODEL.format(args.embedder), file=sys.stderr)
        else:
            embed, used = model.load(args.model_dir), f"all-MiniLM-L6-v2 sha256:{model.SHA256}"
        found = closest(clauses, [p.text for p in pieces], [p.loose for p in pieces], *load_examples(args.pack), embed)
    except (FormatError, model.ModelError, OSError, UnicodeDecodeError) as e:
        _say(f"invalid: {e}", file=sys.stderr)
        return 2
    with args.out.open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for clause, text in still_open.items():
            near = [f"{pieces[i].label}: {pieces[i].text} ({score:.2f})" for i, score in found[clause]] or [NOTHING]
            writer.writerow([clause, text, *near, *[""] * (LIMIT - len(near)), "", NOTICE, used])
    print(
        f"wrote {args.out}: {len(still_open)} of {len(clauses)} clauses open, compared with {len(pieces)} "
        f"requirements, tests and notes\n{NOTICE}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
