"""Command line: read requirements and a clause pack, write a review file. The requirements file is never changed."""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

from snoutfox.formats import FormatError, load_mapping, load_requirements

from . import model
from .suggest import load_clauses, load_examples, rank

NOTICE = (
    "Suggestions only, from text similarity. A person must accept or reject each one. "
    "They can be wrong or miss clauses. Informative, not legal advice."
)
NO_SUGGESTION = "No suggestion. This does not mean that no clause fits."
COLUMNS = (
    "requirement",
    "statement",
    "suggested_clause",
    "similarity",
    "already_mapped",
    "clause_text",
    "decision",
    "notice",
    "model_sha256",
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="snoutfox-suggest", description=NOTICE)
    parser.add_argument("--requirements", required=True)
    parser.add_argument("--mapping", help="column mapping (TOML) for a tool export")
    parser.add_argument("--pack", choices=["cra"], default="cra")
    parser.add_argument("--out", required=True, type=Path, help="review file to write (CSV); must not exist yet")
    parser.add_argument("--model-dir", type=Path, default=model.DEFAULT_DIR)
    parser.add_argument("--download-model", action="store_true", help=f"fetch the model from {model.URL} if missing")
    args = parser.parse_args(argv)
    try:
        reqs = load_requirements(args.requirements, load_mapping(args.mapping) if args.mapping else None)
        if args.out.exists():
            raise model.ModelError(f"{args.out} already exists and may hold decisions; choose another name")
        if args.download_model and not all((args.model_dir / f).is_file() for f in model.FILES):
            model.download(args.model_dir)
        embed = model.load(args.model_dir)
    except (FormatError, model.ModelError, OSError) as e:
        print(f"invalid: {e}", file=sys.stderr)
        return 2
    clauses = load_clauses(args.pack)
    found = rank([r.statement for r in reqs], clauses, *load_examples(args.pack), embed)
    with args.out.open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for req, suggestions in zip(reqs, found):
            for clause, score in suggestions:
                mapped = "yes" if clause in req.clauses else "no"
                writer.writerow(
                    [req.id, req.statement, clause, f"{score:.2f}", mapped, clauses[clause], "", NOTICE, model.SHA256]
                )
            if not suggestions:
                writer.writerow([req.id, req.statement, "", "", "", NO_SUGGESTION, "", NOTICE, model.SHA256])
    print(f"wrote {args.out}: {sum(map(len, found))} suggestions for {len(reqs)} requirements\n{NOTICE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
