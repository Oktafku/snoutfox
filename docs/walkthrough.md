# 10-minute walkthrough

A script for showing the engine to someone who builds or assesses regulated software. Everything runs from a fresh
clone with `uv sync`. The data is the public telemetry example (`examples/telemetry/`): real reports from
[vehicle-telemetry-evidence](https://github.com/Oktafku/vehicle-telemetry-evidence) on the public Vehicle Energy
Dataset. Clause mappings are informative, not legal advice.

| Minute | Step | Show |
|---|---|---|
| 0-1 | The problem | A technical file must contain test reports (CRA Annex VII point 6; AI Act Annex IV point 2(g) asks for test logs and reports dated and signed by the responsible persons). The engine dates and traces evidence; it does not sign it. Teams have requirements in one tool and results in CI, and stitch them by hand |
| 1-3 | Requirements | `examples/telemetry/requirements.csv` |
| 3-4 | Tests and results | a test with `@pytest.mark.req`, `examples/telemetry/real/results-clean.json` |
| 4-5 | Clean run | `snoutfox check`, exit 0 |
| 5-8 | Fault run and report | `snoutfox check --previous`, exit 1, the Markdown report |
| 8-10 | Questions | see the end of this page |

## 1-3 min: requirements

Open `examples/telemetry/requirements.csv`. Point at three columns:

- `threshold` and `rationale`: every threshold has a written reason (a reference measurement, a declared value). An
  auditor asks "why 0.1?"; the answer is in the row.
- `impact`, `likelihood`, `change`: the risk score that orders the gaps.
- `clauses` and `component`: which regulation paragraphs and which part of the system the requirement covers.

The file can be an export from any requirements tool; `examples/rm-export/` shows a column mapping for one.

## 3-4 min: tests and results

Two kinds of evidence feed the judge:

- **Tests** linked by ID. In the telemetry repo: `@pytest.mark.req("REQ-DQ-04")` above a pytest test. The plugin writes
  the ID into JUnit XML (`examples/telemetry/real/junit.xml`).
- **Measured values** (`results-*.json`): metric, value and where it came from, per requirement, per run.

## 4-5 min: clean run

```bash
uv run snoutfox check --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/real/results-clean.json --junit examples/telemetry/real/junit.xml \
  --pack ai-act --pack cra --report-dir reports
# 11 pass, 0 fail, 0 no result, 0 untested   (exit 0: a CI gate passes)
```

## 5-8 min: fault run and report

The same week after a simulated logger update: about half the fleet reports speed in mph.

```bash
uv run snoutfox check --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/real/results-speed-mph.json --junit examples/telemetry/real/junit.xml \
  --pack ai-act --pack cra --report-dir reports \
  --previous reports/evidence-2017-11-08_2017-11-14.json
# 10 pass, 1 fail ... REQ-MON-02: 0.3 is not <= 0.1   (exit 1: the CI gate fails)
```

Open `reports/evidence-2017-11-08_2017-11-14-fault-speed-mph.md` (or the `.html` file next to it, in a browser) and walk down it:

1. **Gaps, highest risk first:** REQ-MON-02 (per-vehicle speed scale), risk 18.
2. **Changes since** the clean report: REQ-MON-02 pass → fail. Fleet-level drift (REQ-MON-01) still passes: averages
   hide the unit change, which is why the per-vehicle requirement exists.
3. **Requirements by component:** the red box is "Speed signal".
4. **Clause coverage:** AI Act Article 15 has one gap. CRA rows show "none mapped": this example has no CRA mapping,
   and a reviewer sees that instead of a silent omission.
5. **Provenance:** SHA-256 of every input, so the report can be re-checked later.

## 8-10 min: questions to ask

- Where do your requirements live, and can you export them as CSV?
- Which of your requirements have a measured threshold, and where is the reason for it written down?
- Who assembles test evidence for an audit or a release today, and how long does it take?
- Does your current tool give a pass/fail on a metric threshold per release, or only on test cases?
- Would this run in your CI as is, and what would stop you from trying it?

## What not to claim

- Not legal advice, not a conformity assessment, not a certificate.
- The packs are drafts from the Official Journal texts; the AI Act pack includes the Regulation (EU) 2026/1744 changes, applied by hand, not the EUR-Lex consolidated text.
- "Requirements by component" shows what the requirements name; it is not an architecture description.
- The telemetry mapping is illustrative: the MAF estimator is not claimed to be a high-risk AI system.
