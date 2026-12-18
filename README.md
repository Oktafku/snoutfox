<p align="center">
  <img src="docs/assets/snoutfox-symbol-tile.svg" width="120" alt="Snoutfox mark: a fox head drawn as the highlighted cell of a test-point grid">
</p>

<h1 align="center">Snoutfox</h1>

<p align="center"><b>Requirement-traced test evidence.</b></p>

<p align="center">
  <sub>powered by</sub><br>
  <a href="https://www.bugzapper-testing.com/"><img src="docs/assets/bugzapper-lockup-tile.svg" height="40" alt="Bug Zapper"></a>
</p>

**Proof of concept. Not for production use. The clause packs are drafts: informative, not legal advice.**

The tool turns a component's written requirements and its test results into dated, requirement-traced evidence. Each
requirement can carry a metric, a threshold and the reason for that threshold, plus a risk score. The tool shows what
passed, what failed and what has no evidence yet, ranked by risk, and which regulation or standard clause each item
supports.

It is domain-neutral. The first demo uses public vehicle telemetry
([vehicle-telemetry-evidence](https://github.com/Oktafku/vehicle-telemetry-evidence)).

## How it works

```mermaid
flowchart LR
    A["Your requirements<br/>(CSV, or an export from<br/>DOORS, codebeamer, Jira...)"] --> E
    B["Your test run<br/>(JUnit XML from pytest<br/>or any runner)"] --> E
    C["Measured values<br/>(accuracy, drift, latency...<br/>as results JSON)"] --> E
    D["Clause pack<br/>(AI Act, CRA...)"] --> E
    E{{"snoutfox check"}} --> F["Per requirement:<br/>pass / fail / no result / untested"]
    E --> G["Gaps ranked by risk<br/>(impact x likelihood x change)"]
    E --> H["Exit code for CI:<br/>0 clean, 1 gaps, 2 bad input"]
    E --> R["Dated report (Markdown + JSON):<br/>clause coverage, input hashes,<br/>changes since the last release"]
    P["Last release's report"] -.-> E
```

1. **Requirements** say what must hold. A *measured* requirement has a metric, a threshold and the reason for it
   (e.g. "p99 latency <= 100 ms, because the control loop runs at 100 ms"). A *test-verified* requirement has none
   and passes when its linked tests pass. The report flags those as having no acceptance criterion.
2. **Tests** link to requirements with `@pytest.mark.req("REQ-1")`, or by putting the ID in the test name for other
   runners.
3. **Measured values** come from your own evaluation code. Helpers in `snoutfox.checks` cover the usual ML
   ones (metric per data slice and the worst slice, robustness under a declared perturbation, PSI drift), and
   `ResultsWriter` writes the results file. The engine only judges the numbers.
4. **`snoutfox check`** joins everything and fails the pipeline when evidence is missing or a requirement fails.
5. **The report** (`--report-dir`) is the evidence record for the release: every requirement with its criterion,
   reason, value and tests, clause coverage, and the SHA-256 of each input file. Pass last release's report JSON
   with `--previous` to list what changed.

## Try it

```bash
uv sync                 # or: pip install -e . (then install pytest yourself)
uv run pytest -q

# Check the input files only
uv run snoutfox validate --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/results.json --pack packs/example-ai-act.toml

# Judge a requirements-tool export with a column mapping
uv run snoutfox check --requirements examples/rm-export/requirements-export.csv \
  --mapping examples/rm-export/mapping.toml --results examples/rm-export/results.json \
  --junit examples/rm-export/junit.xml --pack packs/example-ai-act.toml \
  --report-dir reports
```

Real data: a clean week of public vehicle telemetry passes, then a simulated unit change fails one
requirement and the report shows what changed. Walkthrough: [examples/telemetry/README.md](examples/telemetry/README.md).

A worked ML example, from evaluation code to a failing drift requirement:

```bash
uv run python examples/ml-component/evaluate.py
uv run snoutfox check --requirements examples/ml-component/requirements.csv \
  --results examples/ml-component/results.json --pack packs/example-ai-act.toml
# 3 pass, 1 fail ... EST-04: 1.58461 is not <= 0.2  (field inputs drifted)
```

Output of the second command (exit code 1, because there are gaps):

```text
wrote reports/evidence-example-1.0.0.json
wrote reports/evidence-example-1.0.0.md
1 pass, 1 fail, 0 no result, 1 untested

Gaps, highest risk first:
   3  fail       SRS-102: 1 of 2 linked test(s) failed
   1  untested   SRS-103: no metric and no linked test
```

## Status

| Milestone | What | State |
|---|---|---|
| 1 | File formats v0, loaders, `snoutfox validate`, CI | done |
| 2 | `snoutfox check`: judge results, rank gaps by risk, JUnit XML, column mapping for tool exports | done |
| 3 | Report (Markdown + JSON) with provenance, diff between releases | done |
| 4 | Check helpers: metric per data slice, robustness, drift; results writer | done |
| 5 | Clause packs: AI Act (Art. 9-15, 72, Annex IV), CRA (Annex I, VII), wording from the OJ | draft (OJ text; AI Act entries include the Regulation (EU) 2026/1744 changes, applied by hand) |
| 6 | Demo, legal review, decision on open source | done: demo on real telemetry, Apache-2.0 |

## Docs

- [`docs/formats.md`](docs/formats.md): the input files
- [`docs/design.md`](docs/design.md): components and the rules the judge applies
- [`docs/design-log.md`](docs/design-log.md): decisions and their sources
- [`docs/walkthrough.md`](docs/walkthrough.md): a 10-minute demo script on the telemetry example

Clause mappings are informative, not legal advice.

DOORS, codebeamer, Polarion, PTC Integrity and Jira are trademarks of their owners; this project is not
affiliated with them.

Maintained by Bug Zapper. Apache-2.0 licence (`LICENSE`, `NOTICE`). How to contribute: [`CONTRIBUTING.md`](CONTRIBUTING.md).
