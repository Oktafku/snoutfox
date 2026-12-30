# snoutfox-suggest

An optional add-on to [Snoutfox](https://github.com/Oktafku/snoutfox). It goes through the points of CRA Annex I, picks
the ones that none of your requirements names yet, and shows the requirements, tests and notes with the closest wording.
A person then answers each open point: covered by something, does not apply, or still to do.

**Suggestions only, from text similarity. A person must answer each row. They can be wrong or miss a better match.
Informative, not legal advice.**

`snoutfox check` and its report do not use a model. This is a separate package, and Snoutfox works without it.

## Use

Get the model once (91 MB). The add-on cannot download anything, so fetch these two files yourself, on any machine, and
copy them into one folder:

- [`model.safetensors`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/model.safetensors)
- [`vocab.txt`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/1110a243fdf4706b3f48f1d95db1a4f5529b4d41/vocab.txt)

Then, from a clone. The add-on is not on PyPI, so a package of that name there is not ours:

```bash
cd suggest
uv sync
uv run snoutfox-suggest --requirements requirements.csv --junit junit.xml --out review.csv --model-dir path/to/folder
```

Give it what you have. At least one of these is needed:

| Option | What it reads |
|---|---|
| `--requirements` | A Snoutfox requirements file, or a tool export with `--mapping` |
| `--junit` | Test results as JUnit XML; may be repeated. Only the names of tests that passed are compared |
| `--notes` | A text file with one item per line, such as a copied list; may be repeated. Running text matches poorly |

- **Requirements already mapped:** only the points that no requirement names are listed, so a good mapping gives a short
  file.
- **Starting from scattered pieces:** leave out what you don't have. With only tests or notes, all 21 points are listed.

1. Open `review.csv`. Each row is one open point with its wording, up to three close matches with a similarity score,
   and an empty `answer` column for you.
2. Where a requirement covers the point, add the clause ID to its `clauses` column. Where only a test does, write the
   requirement it checks. If a point of Part I does not apply, CRA Article 13(4) asks for a clear
   justification in the technical documentation. For Part II, Article 13(3) asks how you apply it, not whether.
3. Run it again under a new file name to see what is still open, then `snoutfox validate` and `snoutfox check` as usual.

The add-on never changes your files and refuses to overwrite a review file. "Nothing close found" does not mean that
nothing covers the point, and a named clause does not mean that it is met. Only the `cra` pack is supported, and only
Annex I Part I (2)(a) to (m) and Part II (1) to (8).

## How it works

A small text-embedding model (all-MiniLM-L6-v2) turns sentences into vectors. Each clause is the average of its
Official Journal wording and eight example requirements. A match is shown when it is closer to the clause than to a set
of ordinary, unrelated requirements. Test names and notes are short and many, so they must pass two more checks: the
clause is one of their two closest, and they are closer to it than any unrelated example is to any clause.
The model is used as downloaded. It writes no text.

The example requirements in `src/snoutfox_suggest/examples-cra.toml` are synthetic: an AI tool (Claude) drafted them
from the public text of [Regulation (EU) 2024/2847](https://eur-lex.europa.eu/eli/reg/2024/2847/oj).

## Use your own model

If your company already runs a text-embedding model, name a Python function that calls it, instead of `--model-dir`:

```python
# own_model.py, in the folder you run the command from
def embed(texts: list[str]) -> list[list[float]]:
    """One row of numbers per text, all rows the same length."""
    return my_company_model(texts)
```

```bash
uv run snoutfox-suggest --requirements requirements.csv --out review.csv --embedder own_model:embed
```

The function gets the texts of your requirements, tests and notes, the clause wording and the example requirements. **It
is your code: what it does with those texts, including sending them anywhere, is outside this add-on.** The review file
names the function instead of a model hash. Chat models do not fit here; it has to be an embedding model.

The figures below hold only for the built-in model. Check yours first:
`uv run python evaluate.py --embedder own_model:embed`.

## What leaves your machine

With the built-in model, nothing. The add-on contains no network code, no download and no usage reporting, and once
installed it runs with the network unplugged. Its only dependencies are numpy and Snoutfox itself. It reads the
files you name, the two model files and the clause and example files that come with the packages. It writes one review
file where you tell it to. That file contains text from your requirements, tests and notes, so store it with the same
care.

Each run checks both model files against the SHA-256 values in `model.py` and refuses anything else. The review file
records the hash of the model. Only installing the packages and fetching the model need a connection. You can fetch the
model on another machine and copy it over. With `--embedder`, this section holds for everything except your own function.

## How good is it?

Good enough to save some searching, not to be trusted on its own.

- **One project with a careful mapping** ([Tuftlynx](https://github.com/Oktafku/tuftlynx) at commit 42aaa46, 49
  requirements): 1 of 21 points was open. To test the matching, the mapping was hidden and all points were looked up
  again: for 18 of the 20 mapped points, a requirement that belongs to them was among the three closest. Of the 60
  suggestions for these points, 22 matched the mapping.
- **Test names only:** on Tuftlynx and two other open-source projects (their test names read from the source), 26 of the
  63 rows had a match. In one reading, 14 of those 26 had a fitting test among them, so expect about half to be wrong.
- **Synthetic examples:** with one example per clause hidden, the clause found its own among the three closest for 138 of
  168 when matched as requirements and 120 of 168 when matched as test names or notes. Reproduce this with
  `uv run python evaluate.py --model-dir path/to/folder`.

The same three projects and examples were used to choose the method, so expect lower figures on yours.

## Develop

```bash
uv sync
uv run pytest -q     # the model is not needed
```

Apache-2.0, like Snoutfox.
