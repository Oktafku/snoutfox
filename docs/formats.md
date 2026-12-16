# Input formats, v0

Three plain files. Any tool or language can write them; the engine only reads them. A breaking change bumps the
version in the `schema` field (or adds a column version for the CSV).

## 1. Requirements: CSV, UTF-8, one row per requirement

| Column | Type | Rule |
|---|---|---|
| `id` | text | Unique, not empty. Used to link tests and results |
| `statement` | text | What the component must do, in one sentence |
| `metric` | text | Name of the measured value, e.g. `maf_mae_current` |
| `comparator` | `<=` `>=` `<` `>` `==` | How the value is judged against the threshold |
| `threshold` | number | Finite number |
| `rationale` | text | **Required.** Why this threshold: a declared value, a reference measurement, a standard |
| `impact`, `likelihood`, `change` | 1, 2 or 3 | Risk score = impact × likelihood × change (1 to 27) |
| `clauses` | text | Clause IDs separated by `;`, written `<pack id>:<clause id>`, e.g. `aia:art15`. May be empty |

Extra columns are allowed and ignored.

## 2. Results: JSON, one file per run

```json
{
  "schema": "evidence-results/0",
  "release": "v1.4.0",
  "generated_at": "2026-12-15T21:30:00Z",
  "commit": "9e6b0f6",
  "results": [
    {"requirement": "REQ-ML-01", "metric": "maf_mae_reference_holdout", "value": 4.5,
     "source": "tests/test_model_validation.py"}
  ]
}
```

- `schema`, `release`, `generated_at` (ISO 8601) and `results` are required. `commit` and per-result `source` are optional.
- `value` is a finite number (booleans are rejected; write pass/fail checks as a share or a count).
- `metric` must match the requirement's `metric`. That catches results written against an old requirements file.
- Extra keys are allowed and ignored.

## 3. Clause pack: TOML

```toml
schema = "evidence-pack/0"
id = "aia"                       # prefix used in the requirements' clauses column
title = "EU AI Act, Regulation (EU) 2024/1689"
status = "draft"                 # example | draft | reviewed
source = "https://eur-lex.europa.eu/eli/reg/2024/1689/oj"

[[clauses]]
id = "art15"
ref = "Article 15"
title = "Accuracy, robustness and cybersecurity"
```

Packs are data, so a new regulation needs no code change. `packs/example-ai-act.toml` is a format example only.

## Cross-checks (`evidence validate`)

- every result points to a known requirement and the same metric;
- every clause ID in the requirements exists in a loaded pack (only when at least one pack is given).

Exit code 0 when valid, 2 when not. Every problem in a file is listed, not only the first.

Milestone 2 adds JUnit XML: tests carry the requirement ID (pytest marker `@pytest.mark.req("REQ-ML-01")`, or the ID in
the test name for other runners).
