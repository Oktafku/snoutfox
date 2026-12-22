# snoutfox-suggest

An optional add-on to [Snoutfox](https://github.com/Oktafku/snoutfox). It compares each requirement with the points of
CRA Annex I and suggests up to three that use similar wording, for a person to accept or reject.

**Suggestions only, from text similarity. A person must accept or reject each one. They can be wrong or miss clauses.
Informative, not legal advice.**

`snoutfox check` and its report do not use a model. This is a separate package, and Snoutfox works without it.

## Use

Get the model once (91 MB). The add-on cannot download anything, so fetch these two files yourself, on any machine, and
copy them into one folder:

- [`model.safetensors`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/model.safetensors)
- [`vocab.txt`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/vocab.txt)

Then, from a clone (the add-on is not on PyPI):

```bash
cd suggest
uv sync
uv run snoutfox-suggest --requirements ../examples/telemetry/requirements.csv --out review.csv --model-dir path/to/folder
```

1. Open `review.csv`. Each row holds one suggestion with the clause wording, a similarity score, whether the
   requirement already names that clause, and an empty `decision` column for you.
2. Copy the clause IDs you accept into the `clauses` column of your requirements file. The add-on never changes that
   file, and it refuses to overwrite an existing review file.
3. Run `snoutfox validate` and `snoutfox check` as usual.

A requirement without a suggestion gets a row that says so. That does not mean that no clause fits. The similarity
score only orders the suggestions; it says nothing about whether a mapping is right.

A tool export works with the same `--mapping` file as Snoutfox. Only the `cra` pack is supported, and only Annex I
Part I (2)(a) to (m) and Part II (1) to (8).

## How it works

A small text-embedding model (all-MiniLM-L6-v2) turns sentences into vectors. Each clause is the average of its
Official Journal wording and eight example requirements. A clause is suggested when it is closer to the requirement than
a set of ordinary, unrelated requirements is. The model is used as downloaded. It writes no text.

The example requirements in `src/snoutfox_suggest/examples-cra.toml` are synthetic: an AI tool (Claude) drafted them
from the public text of [Regulation (EU) 2024/2847](https://eur-lex.europa.eu/eli/reg/2024/2847/oj).

## What leaves your machine

Nothing. The add-on contains no network code, no download and no usage reporting, and once installed it runs with the
network unplugged. Its only dependencies are numpy and Snoutfox itself. It reads your requirements file, your mapping
file if you give one, the two model files and the clause and example files that come with the packages. It writes one
review file where you tell it to. That file contains your requirement text, so store it with the same care.

Each run checks both model files against the SHA-256 values in `model.py` and refuses anything else. The review file
records the hash of the model. Only installing the packages and fetching the model need a connection. You can fetch the
model on another machine and copy it over.

## How good is it?

Measured on synthetic examples, leaving one out at a time: the example's own clause was among the suggestions for 153
of 168 and came first for 114. Of 24 unrelated examples, 16 got no suggestion, so expect some to reject. Reproduce it
with `uv run python evaluate.py path/to/folder`. The same examples were used to choose the method, so expect lower
figures on real requirements. There is no independent test on real products yet.

## Develop

```bash
uv sync
uv run pytest -q     # the model is not needed
```

Apache-2.0, like Snoutfox.
