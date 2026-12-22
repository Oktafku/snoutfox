# snoutfox-suggest

An optional add-on to [Snoutfox](https://github.com/Oktafku/snoutfox). It compares each requirement with the points of
CRA Annex I and suggests up to three that use similar wording, for a person to accept or reject.

**Suggestions only, from text similarity. A person must accept or reject each one. They can be wrong or miss clauses.
Informative, not legal advice.**

`snoutfox check` and its report do not use a model. This is a separate package, and Snoutfox works without it.

## Use

From a clone (the add-on is not on PyPI):

```bash
cd suggest
uv sync
uv run snoutfox-suggest --requirements ../examples/telemetry/requirements.csv --out review.csv --download-model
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

The add-on does not send your requirements anywhere. Its only download is the model (83 MB), and only with
`--download-model`. It comes from `chroma-onnx-models.s3.amazonaws.com`, the copy the Chroma database project publishes,
and is refused if its SHA-256 differs from the one in `model.py`. The review file records that hash. ONNX Runtime, the
library that runs the model, sends usage data to Microsoft by default. The add-on sets `ORT_DISABLE_TELEMETRY=1`, which
switches that off on Linux and macOS. On Windows this switch may have no effect, and Windows may send usage data to
Microsoft, depending on your settings. After the download the add-on needs no network.

## How good is it?

Measured on synthetic examples, leaving one out at a time: the example's own clause was among the suggestions for 153
of 168 and came first for 114. Of 24 unrelated examples, 16 got no suggestion, so expect some to reject. Reproduce it
with `uv run python evaluate.py`. The same examples were used to choose the method, so expect lower figures on real
requirements. There is no independent test on real products yet.

## Develop

```bash
uv sync
uv run pytest -q     # no download needed
```

Apache-2.0, like Snoutfox.
