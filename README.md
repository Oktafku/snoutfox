<p align="center">
  <img src="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/snoutfox-symbol-tile.svg" width="88" alt="Snoutfox mark: a fox head drawn as the highlighted cell of a test-point grid">
</p>

<h1 align="center">Snoutfox</h1>

<h3 align="center">Find the requirements your tests don't cover.</h3>

<p align="center">
  Open-source requirements traceability: links requirements to JUnit test results,
  ranks the gaps by risk and writes a dated test evidence report.
</p>

<p align="center">
  <a href="https://github.com/Oktafku/snoutfox/actions/workflows/ci.yml"><img src="https://github.com/Oktafku/snoutfox/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status on main"></a>
  <a href="https://github.com/Oktafku/snoutfox/actions/workflows/coverage.yml"><img src="https://github.com/Oktafku/snoutfox/actions/workflows/coverage.yml/badge.svg?branch=main" alt="Status of the 100% code coverage check on main"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="https://pypi.org/project/snoutfox/">PyPI</a> ·
  <a href="#in-ci-github-actions">GitHub Action</a> ·
  <a href="https://www.bugzapper-testing.com/snoutfox/tuftlynx-report.html">Sample report</a> ·
  <a href="#docs">Docs</a> ·
  <a href="https://github.com/Oktafku/snoutfox/blob/main/LICENSE">Apache-2.0</a>
</p>

<p align="center"><b>Version 1: stable file formats. No support period is promised.</b><br>The clause packs are drafts: informative, not legal advice.</p>

## How it works

<p align="center">
  <picture>
    <source media="(max-width: 640px)" srcset="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/how-it-works-phone.svg">
    <img src="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/how-it-works.svg" width="100%" alt="Example: 4 of 4 tests pass, but only 3 of 5 requirements do. Tests link to REQ-1, REQ-2 and REQ-4, which pass. REQ-5 fails because 240 ms is over its 200 ms limit. No test links to REQ-3, so Snoutfox marks it untested, with the highest risk.">
  </picture>
</p>

1. **Write the requirements in a CSV.** Each has an ID, a sentence and three risk scores. If you measure a value, add its
   threshold and the reason for it.
2. **Link the tests.** Use `@pytest.mark.req("REQ-1")`, or put the ID in the test name in any other runner that writes JUnit XML.
   To leave the tests as they are, list their names in a
   [links file](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#links-file-toml).
3. **Run `snoutfox check`.** Every requirement gets a verdict, gaps are ranked by risk, and an open gap fails the build.

## Install

```bash
pip install snoutfox          # Python 3.11+, no runtime dependencies
```

You can start without requirements. `snoutfox scan reports/` reads the JUnit files in a folder and lists tests that look fine
there although they did not run, broke off, had a failed check inside or are known to fail.
[What it can and can't see](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#passed-failed-not-run).

To try the whole check, save this as `requirements.csv`:

```csv
id,statement,impact,likelihood,change
REQ-1,Rejects a wrong password,3,2,1
REQ-2,Locks the account after 5 wrong tries,3,3,2
```

and this as `test_login.py`:

```python
import pytest


@pytest.mark.req("REQ-1")
def test_wrong_password():
    assert "guess" != "s3cret"
```

Then run:

```bash
pip install pytest
pytest --junitxml=junit.xml
snoutfox check --requirements requirements.csv --junit junit.xml --report-dir reports
```

pytest passes. Snoutfox exits with 1, because nothing tests REQ-2:

```text
1 pass, 0 fail, 0 no result, 1 untested

Gaps, highest risk first:
  18  untested   REQ-2: no metric and no linked test
```

- **Requirements in DOORS, codebeamer, Polarion or Jira?** Export a CSV and
  [map its columns](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#4-column-mapping-for-tool-exports-toml-optional---mapping).
- **Working towards the Cyber Resilience Act or the AI Act?** With `--pack cra` or `--pack ai-act`, the report
  lists the clauses your requirements name. Naming a clause does not mean it is met. Both packs are
  [drafts](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#3-clause-pack-toml), informative only.
  `snoutfox clauses cra` lists the clause IDs, and `--pack cra` adds
  [a page with the tests for each point of Annex I](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#tests-by-point-of-cra-annex-i).
- **Only checking the files?** `snoutfox validate` reads the inputs and judges nothing.

## The report

<p align="center">
  <a href="https://www.bugzapper-testing.com/snoutfox/tuftlynx-report.html">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/report-dark.webp">
    <img src="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/report-light.webp" width="100%" alt="Snoutfox HTML report: 1 open gap in 11 requirements, a status bar with 10 pass and 1 fail, what changed since the last release, and the failing requirement with its limit, measured value, reason and risk score of 18">
  </picture></a>
</p>

One dated record per release, as HTML, Markdown and JSON. It holds every requirement with its limit, reason, value and tests,
and the SHA-256 of each input file. Give it the last release's report with `--previous` and it also lists what changed.

Later, `snoutfox recheck evidence-1.4.json archive/` says whether the report still fits the input files in that folder and
whether they give the same verdicts. So keep these files too.
[What that shows, and what it can't](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#check-a-report-again-snoutfox-recheck).

The picture shows [public vehicle telemetry](https://github.com/Oktafku/snoutfox/blob/main/examples/telemetry/README.md) with
a simulated fault. "EU AI Act 3/3" means that requirements name all three clauses of a small example pack, not that they are
met. The [full sample report](https://www.bugzapper-testing.com/snoutfox/tuftlynx-report.html) comes from
[Tuftlynx](https://github.com/Oktafku/tuftlynx), a proof-of-concept workshop environment monitor in Rust, with simulated sensors.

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
      - uses: Oktafku/snoutfox@v1    # the latest 1.x release
        if: ${{ !cancelled() }}      # report failed tests too
        with:
          requirements: requirements.csv
          junit: junit.xml           # a file, folder or pattern per line
          # results: results.json    # optional: measured values
          # pack: cra                # optional: one pack per line
```

The step fails when there is a gap, adds the report to the job summary and uploads it as an artifact. On a pull request it
keeps one comment up to date.
[All inputs, and how to stay on one version](https://github.com/Oktafku/snoutfox/blob/main/docs/github-action.md).

### It also shows when a requirement changed

A check can go green because the code got better or because someone loosened the requirement. The comment lists both:

| Change | Requirement | Before | Now |
|---|---|---|---|
| Worse | REQ-MON-02 | pass | fail |
| Criterion changed | REQ-ML-02 | maf_mae_current <= 6.25 | maf_mae_current <= 9 |

<sub>Shortened from the telemetry example, with a simulated fault and a threshold loosened for illustration.</sub>

You can make such a change [fail the check until someone accepts it](https://github.com/Oktafku/snoutfox/blob/main/docs/github-action.md#when-the-requirements-change-too).
Snoutfox can't see that a test was emptied, so test changes still need a review.

## With an AI coding agent

Copy [`skills/snoutfox/`](https://github.com/Oktafku/snoutfox/tree/main/skills/snoutfox) to where your agent looks for
skills, for example `.claude/skills/` or `.agents/skills/`. It tells the agent how to link tests, read the gaps and stop when a
requirement looks wrong, instead of editing it. These are instructions, and an agent can misread or ignore them.
[Setup, and a text for `AGENTS.md`](https://github.com/Oktafku/snoutfox/blob/main/docs/ai-agents.md).

## Limits

- Snoutfox reads what your test tool writes. Some tools write a test that checked nothing like a pass, and
  [not every case can be seen](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#passed-failed-not-run).
- A report is not a conformity assessment and not a certificate. A person has to read it and decide.
- The clause packs are drafts. Clause mappings are informative, not legal advice.

## Docs

| Page | What is in it |
|---|---|
| [User information](https://github.com/Oktafku/snoutfox/blob/main/docs/user-information.md) | Safe use, what the Action puts on GitHub, updates, removal |
| [Examples](https://github.com/Oktafku/snoutfox/blob/main/examples/README.md) | Real telemetry with a simulated fault, an ML component, a requirements-tool export |
| [File formats](https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md) | Requirements, results, clause packs, column mapping, linking tests, report |
| [GitHub Action](https://github.com/Oktafku/snoutfox/blob/main/docs/github-action.md) | All inputs, the pull request comment, requirement changes |
| [Design](https://github.com/Oktafku/snoutfox/blob/main/docs/design.md) | Data flow, components and the rules behind each verdict |
| [Find open CRA points](https://github.com/Oktafku/snoutfox/tree/main/suggest) | An experimental add-on that lists the Annex I points no requirement names yet |

Tried it on your own project? [Tell us what was missing](https://github.com/Oktafku/snoutfox/issues/new). Issues are public. If
you would rather not post there, write to info@bugzapper-testing.com. Please leave confidential requirements out of both. To help with the code, see
[`CONTRIBUTING.md`](https://github.com/Oktafku/snoutfox/blob/main/CONTRIBUTING.md). For a security problem, see
[`SECURITY.md`](https://github.com/Oktafku/snoutfox/blob/main/SECURITY.md).

<p align="center">
  <sub>powered by</sub><br>
  <a href="https://www.bugzapper-testing.com/"><img src="https://raw.githubusercontent.com/Oktafku/snoutfox/main/docs/assets/bugzapper-lockup-tile.svg" height="40" alt="Bug Zapper"></a>
</p>

<p align="center"><sub>Apache-2.0. DOORS, codebeamer, Polarion, Jira and other product names used in this project are trademarks of their owners; this project is not affiliated with them.</sub></p>
