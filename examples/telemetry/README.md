# Telemetry demo: real data, a clean week and an injected fault

This example runs the engine on output from
[vehicle-telemetry-evidence](https://github.com/Oktafku/vehicle-telemetry-evidence) (public, MIT), which checks
11 written requirements on the public Vehicle Energy Dataset (VED). VED: University of Michigan,
https://github.com/gsoh/VED, Apache License 2.0. The telemetry repo measures; this engine judges,
traces and reports.

| File | What it is |
|---|---|
| `requirements.csv` | The 11 telemetry requirements, with an AI Act article mapping in `clauses` (example pack, titles only) and the system part each one covers in `component` |
| `results.json`, `junit.xml` | Small illustrative inputs used by `snoutfox validate` |
| `real/telemetry-report-*.json` | Real reports from the telemetry repo at commit `51b910a` (recorded in the reports as `15847ea`, its hash before that repo's history was rewritten; same files): reference week 2017-11-01..07, current week 2017-11-08..14 |
| `real/results-*.json` | The same reports converted with `from_telemetry_report.py` |
| `real/junit.xml` | The telemetry repo's own pytest run with this engine's plugin: 22 passed. The 2 Great Expectations contract tests error because that run did not build their Spark input file; they are linked to no requirement, so they change no verdict and the report lists them. Edited for publication: hostname and timestamp removed, and the two error tracebacks (local paths) replaced by a one-line message |

## Walkthrough (about 5 minutes)

```bash
# 1. A clean week: every requirement passes
uv run snoutfox check --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/real/results-clean.json --junit examples/telemetry/real/junit.xml \
  --pack example-ai-act --report-dir reports
# 11 pass, 0 fail, 0 no result, 0 untested   (exit 0)

# 2. The same week after a simulated logger update: about half the fleet reports speed
#    in mph instead of km/h. Compared against the clean report
uv run snoutfox check --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/real/results-speed-mph.json --junit examples/telemetry/real/junit.xml \
  --pack example-ai-act --report-dir reports \
  --previous reports/evidence-2017-11-08_2017-11-14.json
# 10 pass, 1 fail ... REQ-MON-02: 0.3 is not <= 0.1   (exit 1)
```

Open `reports/evidence-2017-11-08_2017-11-14-fault-speed-mph.md`. It shows:

- the gap, ranked by risk: REQ-MON-02 (per-vehicle speed ratio) fails: 30 % of the checked vehicles are outside the speed-scale band, and the source line lists their IDs;
- "Changes since 2017-11-08_2017-11-14": REQ-MON-02 went from pass to fail;
- "Requirements by component": a diagram of which requirements cover the data logger, the speed, RPM and load
  signals and the MAF estimator, with the failing one in red on the speed signal (from the `component` column);
- fleet-level drift (REQ-MON-01) still passes. The unit error only shows up per vehicle, which is why the
  requirement exists;
- which AI Act articles each requirement is mapped to (informative, not legal advice). The mapping is illustrative: the
  MAF estimator is not claimed to be a high-risk AI system;
- SHA-256 of every input, so anyone can re-check the report.

## Regenerate from the telemetry repo

```bash
# in vehicle-telemetry-evidence
uv run telemetry-evidence --out /tmp/tel                     # clean: evidence-ved_171108_week.json
uv run telemetry-evidence --out /tmp/tel --fault speed-mph   # evidence-ved_171108_week-speed-mph.json
# here
uv run python examples/telemetry/from_telemetry_report.py /tmp/tel/evidence-ved_171108_week.json out.json
```
