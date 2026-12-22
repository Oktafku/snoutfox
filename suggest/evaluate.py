"""Leave-one-out check on the synthetic examples: hide one, then see whether its own clause is suggested.

Run: uv run python evaluate.py --model-dir path/to/folder (or --embedder module:function)"""

import argparse
from pathlib import Path

import numpy as np
from snoutfox_suggest import model
from snoutfox_suggest.suggest import load_clauses, load_examples, rank

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--model-dir", type=Path, default=model.DEFAULT_DIR)
parser.add_argument("--embedder", metavar="MODULE:FUNCTION")
args = parser.parse_args()
base = model.load_own(args.embedder) if args.embedder else model.load(args.model_dir)
clauses = load_clauses("cra")
examples, unrelated = load_examples("cra")
texts = [*clauses.values(), *unrelated, *(t for group in examples.values() for t in group)]
vectors = dict(zip(texts, base(texts)))


def embed(batch):
    return np.stack([vectors[t] for t in batch])


first = top = total = 0
for clause, group in examples.items():
    for text in group:
        others = {**examples, clause: [t for t in group if t != text]}
        found = [c for c, _ in rank([text], clauses, others, unrelated, embed)[0]]
        total += 1
        first += found[:1] == [clause]
        top += clause in found
quiet = sum(rank([t], clauses, examples, [u for u in unrelated if u != t], embed) == [[]] for t in unrelated)
print(f"own clause suggested first: {first} of {total}; among the suggestions: {top} of {total}")
print(f"unrelated examples left without a suggestion: {quiet} of {len(unrelated)}")
