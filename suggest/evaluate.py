"""Check on the synthetic examples: hide one example per clause, then see whether each clause finds its own among
all the hidden ones and the unrelated examples.

Run: uv run python evaluate.py --model-dir path/to/folder (or --embedder module:function)"""

import argparse
from pathlib import Path

import numpy as np
from snoutfox_suggest import model
from snoutfox_suggest.suggest import closest, load_clauses, load_examples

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


for loose in (False, True):
    first = top = total = 0
    for n in range(min(map(len, examples.values()))):
        hidden = {c: group[n] for c, group in examples.items()}
        others = {c: [t for t in group if t != hidden[c]] for c, group in examples.items()}
        # Half of the unrelated examples are pieces to be ignored, the other half are what the add-on compares with.
        pieces = [*hidden.values(), *unrelated[::2]]
        found = closest(clauses, pieces, [loose] * len(pieces), others, unrelated[1::2], embed)
        for clause, hits in found.items():
            names = [pieces[i] for i, _ in hits]
            total += 1
            first += names[:1] == [hidden[clause]]
            top += hidden[clause] in names
    kind = "tests and notes" if loose else "requirements"
    print(f"matched as {kind}: own example first for {first} of {total}, among the three for {top}")
