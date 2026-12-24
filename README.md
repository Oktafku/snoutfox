<p align="center">
  <img src="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/snoutfox-symbol-tile.svg" width="120" alt="Snoutfox mark: a fox head drawn as the highlighted cell of a test-point grid">
</p>

<h1 align="center">Snoutfox</h1>

<p align="center"><b>Open-source requirements traceability and test evidence.</b></p>

<p align="center">
  <sub>powered by</sub><br>
  <a href="https://www.bugzapper-testing.com/"><img src="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/bugzapper-lockup-tile.svg" height="40" alt="Bug Zapper"></a>
</p>

**Proof of concept. Not for production use. The clause packs are drafts: informative, not legal advice.**

Snoutfox links a component's written requirements to its test results (JUnit XML from any runner) and writes a dated,
requirement-traced evidence report for each release. Each
requirement can carry a metric, a threshold and the reason for that threshold, plus a risk score. The tool shows what
passed, what failed and what has no evidence yet, ranked by risk, and which regulation or standard clause each item
supports. Overview and a full sample report:
[bugzapper-testing.com/snoutfox](https://www.bugzapper-testing.com/snoutfox/).

It is domain-neutral. The main demo is [Tuftlynx](https://github.com/Oktafku/tuftlynx), a proof-of-concept workshop
environment monitor written in Rust, with simulated sensors. It runs Snoutfox through the GitHub Action on every push to
main and every pull request, and keeps the HTML report as a build artifact. This repo also has a smaller example on public vehicle telemetry
([`examples/telemetry/`](https://github.com/Oktafku/snoutfox/blob/main/examples/telemetry/README.md)).

## How it works

```mermaid
flowchart LR
    A["Your requirements<br/>(CSV, or an export from<br/>DOORS, codebeamer, Jira...)"] --> E
    B["Your test run<br/>(JUnit XML from pytest<br/>or any runner)"] --> E
    C["Measured values<br/>(accuracy, drift, latency...<br/>as results JSON)"] --> E
    D["Clause pack<br/>(AI Act, CRA: bundled,<br/>or your own TOML)"] --> E
    E{{"snoutfox check"}} --> F["Per requirement:<br/>pass / fail / no result / untested"]
    E --> G["Gaps ranked by risk<br/>(impact x likelihood x change)"]
    E --> H["Exit code for CI:<br/>0 clean, 1 gaps (or changed<br/>requirements, if you ask), 2 bad input"]
    E --> R["Dated report (JSON, Markdown, HTML):<br/>clause coverage, input hashes,<br/>changes since the last report"]
    E --> C2["Pull request comment:<br/>what got worse, better, new,<br/>or has a changed criterion"]
    P["Last release's report, or the<br/>base branch's on a pull request"] -.-> E
```

1. **Requirements** say what must hold. A *measured* requirement has a metric, a threshold and the reason for it
   (e.g. "p99 latency <= 100 ms, because the control loop runs at 100 ms"). A *test-verified* requirement has none
   and passes when its linked tests pass. The report flags those as having no acceptance criterion.
2. **Tests** link to requirements with `@pytest.mark.req("REQ-1")`, or by putting the ID in the test name for other
   runners (case and `-`/`_` ignored, so a Rust test module `req_1` works).
3. **Measured values** come from your own evaluation code. Helpers in `snoutfox.checks` cover the usual ML
   ones (metric per data slice and the worst slice, robustness under a declared perturbation, PSI drift), and
   `ResultsWriter` writes the results file. The engine only judges the numbers.
4. **`snoutfox check`** joins everything and fails the pipeline when evidence is missing or a requirement fails.
5. **The report** (`--report-dir`) is the evidence record for the release, written as JSON, Markdown and a
   self-contained HTML page (light and dark with a switch, prints to PDF): every requirement with its criterion,
   reason, value and tests, clause coverage, and the SHA-256 of each input file. Pass last release's report JSON
   with `--previous` to list what changed, including requirements that were reworded, removed or given a looser threshold.

## Install

```bash
pip install snoutfox          # Python 3.11+, no runtime dependencies
snoutfox check --requirements requirements.csv --junit junit.xml --pack cra --report-dir reports
```

The AI Act and CRA clause packs ship inside the package: pass `--pack ai-act`, `--pack cra` or a path to your own
TOML file. Both packs are drafts and informative only. `snoutfox clauses cra` lists the clause IDs a
requirement can name.

Optional: [`suggest/`](https://github.com/Oktafku/snoutfox/tree/main/suggest) is a separate add-on (installed from
source, not on PyPI) that lists the CRA Annex I points no requirement names yet, with the requirements, tests and notes of
the closest wording, for a person to answer. It compares wording with a small text model, so matches can be wrong or
missing. `snoutfox check` and its report do not use a model.

## With an AI coding agent

[`skills/snoutfox/`](https://github.com/Oktafku/snoutfox/tree/main/skills/snoutfox) is a skill in the open
[Agent Skills](https://github.com/agentskills/agentskills) format. It tells an agent how to link tests to requirements, read
the gaps and stop when a requirement looks wrong, instead of editing it. Copy the folder to where your agent looks for
skills, for example `.agents/skills/` or `.claude/skills/`. It needs version 0.2.0 or newer.

If your agent doesn't read skills, put this in `AGENTS.md`:

```markdown
## Requirements and evidence
- Requirements are in `requirements.csv`. Never edit, reword or delete one to make a check pass. If one looks wrong, stop and ask.
- Link each test to the requirement it verifies: `@pytest.mark.req("REQ-1")`, or the ID in the test name.
- Before you finish: `pytest --junitxml=junit.xml; snoutfox check --requirements requirements.csv --junit junit.xml`.
  Exit 1 lists the open gaps and the failed tests. Report any you did not close.
```

These are instructions, and an agent can misread or ignore them. To see whether a requirement was changed, use the pull
request comment ([below](#when-the-requirements-change-too)).

## In CI (GitHub Actions)

Save this as `.github/workflows/evidence.yml` and change the test command and file names:

```yaml
name: evidence
on:
  push:
    branches: [main]             # each run here is what pull requests are compared with
  pull_request:
permissions:
  contents: read
  actions: read                  # find the last report from main
  pull-requests: write           # post the comment
jobs:
  evidence:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - run: pip install pytest snoutfox && pytest --junitxml=junit.xml
      - uses: Oktafku/snoutfox@v0.2.1
        if: ${{ !cancelled() }}      # report failed tests too
        with:
          requirements: requirements.csv
          junit: junit.xml           # one file per line
          # results: results.json    # optional: measured values
          # pack: cra                # optional: one pack per line
```

The step writes the report to `snoutfox-report/`, adds the Markdown report to the job summary, uploads the folder as
the `snoutfox-evidence` artifact and fails when there is a gap (exit 1) or invalid input (exit 2). Other inputs:
`mapping`, `previous` (a report JSON to compare with), `pr-diff` (`"false"` turns off the pull request comparison), `fail-on-requirement-change`, `report-dir`, `artifact-name` (empty to skip the upload). Output:
`exit-code`. Python 3.11+ must be on the runner (it is on `ubuntu-latest`; else use `actions/setup-python` first).

### What a pull request shows

On a pull request the step finds the last report from the base branch, compares the two and keeps one comment up to date.
Example, from the telemetry demo with a simulated fault and a threshold loosened for illustration:

> ### Snoutfox: 1 open gap, 1 requirement changed or removed
>
> 10 pass · 1 fail · 0 no result · 0 untested
>
> Compared with the report for `2017-11-08_2017-11-14` (2026-12-23T22:30:00Z):
>
> | Change | Requirement | Before | Now | Why |
> |---|---|---|---|---|
> | Worse | REQ-MON-02 | pass | fail | 0.3 is not <= 0.1 |
> | Criterion changed | REQ-ML-02 | maf_mae_current <= 6.25 | maf_mae_current <= 9 | 1.25 x declared MAE (5.0); post-release monitoring of the declared accuracy |

Both sides are judged on real test results, because the base branch's report comes from its own push run. That run has
to use the same workflow file and artifact name. Until there is one, or after its artifact expires (90 days by default),
the comment says there is nothing to compare with. Pull requests from forks get a read-only token, so they get the
comparison in the job summary and no comment. Outside GitHub, `snoutfox check --previous old.json --pr-comment comment.md`
writes the same text to a file.

### When the requirements change too

A check can go green because the code got better or because the requirement got easier. That matters more when an AI
coding agent works on both. So Snoutfox reports every existing requirement that was removed or whose statement, criterion,
reason, risk score or clauses changed, and counts them in the comment's headline. New requirements are listed but not
counted.

To make the check fail on such a pull request until someone adds a label, add one input and pick a label name:

```yaml
on:
  pull_request:
    types: [opened, synchronize, reopened, labeled, unlabeled]
# ...
      - uses: Oktafku/snoutfox@v0.2.1
        with:
          # ...
          fail-on-requirement-change: ${{ !contains(github.event.pull_request.labels.*.name, 'requirements-accepted') }}
```

It also fails when there is no earlier report to compare with, so run it on `main` once first. From the command line,
the same switch is `snoutfox check --previous old.json --fail-on-requirement-change`.

What this doesn't cover:

- **Who accepts.** Anyone who can label, including an agent with write access, can accept, and the label stays on for
  later commits. To require a named person, list the requirements file, the pack files and the workflow in
  [`CODEOWNERS`](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners)
  and turn on "Require review from Code Owners" for `main`. Whether a failed check blocks a merge is also a repository setting.
- **Test code.** Snoutfox reads test results. It can't see that a test was emptied, so test changes still need a review.

## Try it from a clone

```bash
uv sync                 # or: pip install -e . (then install pytest yourself)
uv run pytest -q

# Check the input files only
uv run snoutfox validate --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/results.json --pack example-ai-act

# Judge a requirements-tool export with a column mapping
uv run snoutfox check --requirements examples/rm-export/requirements-export.csv \
  --mapping examples/rm-export/mapping.toml --results examples/rm-export/results.json \
  --junit examples/rm-export/junit.xml --pack example-ai-act \
  --report-dir reports
```

Real data: a clean week of public vehicle telemetry passes, then a simulated unit change fails one
requirement and the report shows what changed. Walkthrough: [examples/telemetry/README.md](https://github.com/Oktafku/snoutfox/blob/main/examples/telemetry/README.md).

A worked ML example, from evaluation code to a failing drift requirement:

```bash
uv run python examples/ml-component/evaluate.py
uv run snoutfox check --requirements examples/ml-component/requirements.csv \
  --results examples/ml-component/results.json --pack example-ai-act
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
| 7 | v0.1.0: packs inside the package, HTML report, PyPI release with trusted publishing, GitHub Action | done |
| 8 | v0.2.0: evidence and requirement changes shown on pull requests, a skill for AI coding agents | done |

## Docs

- [`docs/user-information.md`](https://github.com/Oktafku/snoutfox/blob/main/docs/user-information.md): safe use, what the Action puts on GitHub, updates, removal
- [`docs/formats.md`](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md): the input files
- [`docs/design.md`](https://github.com/Oktafku/snoutfox/blob/main/docs/design.md): components and the rules the judge applies
- [`docs/design-log.md`](https://github.com/Oktafku/snoutfox/blob/main/docs/design-log.md): decisions and their sources
- [`docs/releasing.md`](https://github.com/Oktafku/snoutfox/blob/main/docs/releasing.md): how a version reaches PyPI and the Action

Clause mappings are informative, not legal advice. A report is not a conformity assessment and not a certificate.

DOORS, codebeamer, Polarion, PTC Integrity and Jira are trademarks of their owners; this project is not
affiliated with them.

Maintained by Bug Zapper. Apache-2.0 licence (`LICENSE`, `NOTICE`). How to contribute: [`CONTRIBUTING.md`](https://github.com/Oktafku/snoutfox/blob/main/CONTRIBUTING.md).
Security issues: [`SECURITY.md`](https://github.com/Oktafku/snoutfox/blob/main/SECURITY.md).
