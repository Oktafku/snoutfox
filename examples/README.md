# Examples

Run these from a clone of the repository:

```bash
uv sync                 # or: pip install -e . (then install pytest yourself)
uv run pytest -q
```

| Folder | What it shows |
|---|---|
| [`telemetry/`](telemetry/README.md) | Real data: a clean week of public vehicle telemetry passes, then a simulated unit change fails one requirement and the report shows what changed |
| `ml-component/` | From evaluation code to a failing drift requirement |
| `rm-export/` | An export from a requirements tool, read with a column mapping (illustrative values) |

## Check the input files only

```bash
uv run snoutfox validate --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/results.json --pack example-ai-act
```

## ML component

```bash
uv run python examples/ml-component/evaluate.py
uv run snoutfox check --requirements examples/ml-component/requirements.csv \
  --results examples/ml-component/results.json --pack example-ai-act
# 3 pass, 1 fail ... EST-04: 1.58461 is not <= 0.2  (field inputs drifted)
```

The measured values come from your own evaluation code. The helpers in `snoutfox.checks` cover the usual ones for ML, and
`ResultsWriter` writes the results file ([design](../docs/design.md#components)).

## Requirements-tool export

```bash
uv run snoutfox check --requirements examples/rm-export/requirements-export.csv \
  --mapping examples/rm-export/mapping.toml --results examples/rm-export/results.json \
  --junit examples/rm-export/junit.xml --pack example-ai-act --report-dir reports
```

It exits with 1, because there are gaps:

```text
wrote reports/evidence-example-1.0.0.json
wrote reports/evidence-example-1.0.0.md
wrote reports/evidence-example-1.0.0.html
1 pass, 1 fail, 0 no result, 1 untested

Gaps, highest risk first:
   3  fail       SRS-102: 1 of 2 linked test(s) failed
      failed test: estimator::SRS-102 rejects NaN input
   1  untested   SRS-103: no metric and no linked test
```
