# Component design

How the engine is built. Users start with the README; this page is for contributors. `tests/test_docs.py` fails if a
module in `src/evidence_engine/` is missing from the table below, so the page can't silently fall behind the code.

## Components

```mermaid
flowchart LR
    subgraph inputs[Input files]
        REQ[requirements CSV<br/>or tool export]
        MAP[mapping TOML]
        RES[results JSON]
        JU[JUnit XML]
        PACK[clause pack TOML]
    end
    PLUG[pytest_plugin] -. writes req IDs into .-> JU
    REQ --> FMT[formats]
    MAP --> FMT
    RES --> FMT
    PACK --> FMT
    JU --> JUNIT[junit]
    FMT --> JUDGE[judge]
    JUNIT --> JUDGE
    CLI[cli] --> FMT
    CLI --> JUNIT
    CLI --> JUDGE
    CLI --> REP[report]
    JUDGE --> REP
    PREV[previous report JSON] -.-> REP
    REP --> OUT[evidence-release.json<br/>evidence-release.md]
```

| Module | Job | Reads | Gives |
|---|---|---|---|
| `formats` | Load and validate requirements (with an optional column mapping), results and clause packs; cross-check them | CSV, TOML, JSON | `Requirement`, `Results`, `Pack`; a list of every problem found |
| `junit` | Read JUnit XML and link each test case to requirement IDs (property `req`, else a known ID in the test name) | JUnit XML | `TestCase` (name, outcome, requirement IDs) |
| `judge` | Decide pass / fail / no result / untested per requirement; sort the gaps by risk | the objects above | `Verdict` list, ranked gaps |
| `report` | Build the report: verdicts, ranked gaps, clause coverage, provenance (SHA-256 of every input, release, commit, tool version); diff against a previous report; render Markdown | verdicts, packs, input paths, previous report JSON | `evidence-<release>.json` and `.md` |
| `pytest_plugin` | `@pytest.mark.req("ID")` writes the ID into pytest's JUnit XML | pytest markers | `<property name="req">` |
| `cli` | `evidence validate` and `evidence check` (with `--report-dir`, `--previous`); exit codes for CI | command-line arguments | text summary, report files; exit 0 / 1 / 2 |

## Rules the judge applies

| Requirement kind | Status |
|---|---|
| Measured (has metric, comparator, threshold) | **fail** if the value misses the threshold or a linked test failed; **no result** if this run has no value; else **pass** |
| Test-verified (no metric) | **fail** if a linked test failed; **pass** if at least one linked test passed (reported as "no acceptance criterion"); **untested** if none |

Skipped tests count as not run. Gaps are sorted by risk score (high first), then fail before no result before untested,
then by ID.

## Exit codes

`0` valid and no gaps · `1` at least one gap (`check` only) · `2` input files invalid or inconsistent.

## Boundaries

- Standard library only (csv, json, tomllib, xml.etree). XML is parsed with `xml.etree`, which does not fetch
  external entities.
- No network access and no ALM or issue-tracker connectors. The engine reads exported files.
- The report JSON is the evidence record and the input for the next release's diff; the Markdown is a rendering of
  it. The report records which inputs it was built from, by hash, so a reviewer can re-run and compare.
