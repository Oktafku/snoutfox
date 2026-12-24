# Input formats, v0

Three plain files. Any tool or language can write them; the engine only reads them. A breaking change bumps the
version in the `schema` field (or adds a column version for the CSV).

## 1. Requirements: CSV, UTF-8, one row per requirement

| Column | Type | Rule |
|---|---|---|
| `id` | text | Unique, not empty. Used to link tests and results |
| `statement` | text | What the component must do, in one sentence |
| `metric` | text | Name of the measured value, e.g. `maf_mae_current`. Empty: the requirement is verified by its linked tests |
| `comparator` | `<=` `>=` `<` `>` `==` | How the value is judged against the threshold |
| `threshold` | number | Finite number |
| `rationale` | text | **Required when there is a threshold.** Why this threshold: a declared value, a reference measurement, a standard |
| `impact`, `likelihood`, `change` | 1, 2 or 3 | Risk score = impact × likelihood × change (1 to 27) |
| `clauses` | text | Clause IDs separated by `;`, written `<pack id>:<clause id>`, e.g. `aia:art15`. May be empty |
| `component` | text | Optional. The parts of the system the requirement applies to, separated by `;`, e.g. `Speed signal;RPM signal`. The report groups requirements by component |

`metric`, `comparator` and `threshold` are given together or not at all. Required columns: `id`, `impact`,
`likelihood`, `change` (or defaults for them in a mapping file). Extra columns are allowed and ignored.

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
text = "1. High-risk AI systems shall be designed ..."   # optional: verbatim wording, for reviewers
```

Packs are data, so a new regulation needs no code change. `text` is optional and the judge does not use it; it
lets a reviewer check the mapping without opening the regulation.

`--pack` takes a file path or the name of a pack shipped inside the package, so `pip install snoutfox` is enough to
use them (`--pack cra`). `snoutfox clauses cra` prints a pack's clause IDs with their wording. A file path wins over a bundled name. In the report, a bundled pack is recorded as
`bundled:<name>` with its SHA-256; the tool version says which copy it was. Shipped packs (in `src/snoutfox/packs/`):

| Name | Pack id | Scope | Status |
|---|---|---|---|
| `ai-act` | `aia` | AI Act Art. 9-15 (article and paragraph level), Art. 72, Annex IV points | draft, OJ 2024 text with the Regulation (EU) 2026/1744 changes to these entries applied by hand |
| `cra` | `cra` | CRA Annex I Part I (1), (2)(a)-(m), Part II (1)-(8), Annex VII points 1-8 | draft, OJ 2024 text |
| `example-ai-act` | `aia` | three article titles | format example only |

`ai-act` and `example-ai-act` share the id `aia`, so load one of them, not both.

## 4. Column mapping for tool exports: TOML (optional, `--mapping`)

Requirements tools (DOORS, codebeamer, Polarion, PTC Integrity, Jira) export CSV with their own column names. A mapping
file renames them, so no export needs editing:

```toml
clause_separator = ";"          # optional

[columns]                       # engine field = column name in the export
id = "Absolute Number"
statement = "Object Text"

[defaults]                      # constant value when the export has no such column
impact = 2
likelihood = 2
change = 1
```

Unknown field names are rejected. Example: `examples/rm-export/`.

## 5. JUnit XML (`--junit`, repeatable)

Standard JUnit XML from any runner. A test case links to requirements through `<property name="req" value="ID"/>`
(the pytest plugin writes this for `@pytest.mark.req("ID")`), or, if it has no such property, through a known
requirement ID in its class or test name. The name match ignores case and treats `-` and `_` alike, so `REQ-1` links
a Rust or Go test named `req_1::works`; the ID must stand as a whole word (`req_10` and `test_req_1_x` do not link to
`REQ-1`). Failure and error count as failed, skipped as not run.

## 6. Report (output of `snoutfox check --report-dir DIR`)

`evidence-<release>.json` (schema `evidence-report/0`), plus `evidence-<release>.md` and `evidence-<release>.html`
with the same content. The HTML file is self-contained (inline CSS and SVG, no JavaScript, nothing fetched), follows
the reader's light or dark setting, has an Auto / Light / Dark switch and prints light on A4. JSON keys:
`tool`, `generated_at`, `release`, `results_generated_at`, `commit`, `inputs` (role, path, SHA-256), `summary`,
`requirements` (criterion, reason, value, tests passed/failed, `failed_tests` (names), risk, status, reason, components), `gaps` (IDs, highest risk first),
`clauses` (each pack clause with its mapped requirements and their status) and `diff` (against `--previous`: status
changes, criterion changes (`criteria`: metric, comparator or threshold), other edits to a requirement (`edited`: `id`, `field` = statement, reason, risk or clauses, `from`, `to`; a field an older report lacks is skipped), added and removed requirements; `null` without
`--previous`). `--pr-comment FILE` writes the diff as short Markdown for a pull request, worst first, at most 30 rows. When any requirement names a component, the
Markdown adds "Requirements by component": a Mermaid diagram (one box per component with its requirements inside, gaps in red, no connecting lines; GitHub renders
it) and the same data as a table. It helps with the architecture parts of a technical file (CRA Annex VII point 2(a),
AI Act Annex IV point 2) but is not an architecture description: it shows only what the requirements name.

Text from the input files is shown as written in all three formats. In Markdown, characters that GitHub would read as
formatting, links, images or HTML are escaped, web addresses are not clickable, and `@name` gets an
invisible space so that nobody is notified. Diagram labels use character codes for everything
except letters, digits, spaces and `_ . -`. On the command line, each message stays on one line and "##[" or a leading "::" is split, because CI services read some
lines as commands; the Action also switches those commands off while the check runs.

## Cross-checks (`snoutfox validate` and `snoutfox check`)

- every result points to a known requirement and the same metric;
- results exist only for requirements with a metric, at most one per requirement per run;
- tests name only known requirement IDs;
- every clause ID in the requirements exists in a loaded pack (only when at least one pack is given).

`validate` exits 0 when valid, 2 when not. `check` also exits 1 when any requirement fails or lacks evidence, and, with
`--fail-on-requirement-change`, when a requirement in the `--previous` report was changed or removed. Every
problem in a file is listed, not only the first.

A file that can't be read at all is invalid input too and exits 2, also for `--previous`: one that is missing, not UTF-8,
or not valid CSV, JSON, TOML or XML.
