# GitHub Action

Start from the workflow in the [README](../README.md#in-ci-github-actions). This page has the inputs, the pull request comment
and the check for changed requirements. What ends up on GitHub, and who can read it:
[user information](user-information.md#what-the-action-puts-on-github).

The step writes the report to `snoutfox-report/`, adds the Markdown report to the job summary, uploads the folder as
the `snoutfox-evidence` artifact and fails when there is a gap (exit 1) or invalid input (exit 2). Python 3.11+ must be on the
runner (it is on `ubuntu-latest`; else use `actions/setup-python` first). Snoutfox runs from the Action's own folder, so
from version 0.4.1 on nothing is installed or downloaded for it.

## Inputs

`links`, `release`, `commit`, and folders and patterns in `junit`, need version 0.3.1 or newer.

| Input | Default | What it does |
|---|---|---|
| `requirements` | required | Requirements CSV, or a tool export used with `mapping` |
| `mapping` | | Column mapping (TOML) for a tool export |
| `results` | | Measured values (results JSON) |
| `junit` | | JUnit XML files, folders or patterns (`reports/*.xml`), one per line |
| `links` | | [Links file](formats.md#links-file-toml): the tests of each requirement, for tests that don't name it themselves |
| `pack` | | Clause packs, one per line: a TOML file or a bundled pack (`ai-act`, `cra`, `example-ai-act`) |
| `release` | | Release name in the report. Empty means the one in `results`, else the tag that was pushed, else "unversioned" |
| `commit` | | Commit in the report. Empty means the one in `results`, or without `results` the commit of this run (on a pull request, GitHub's temporary merge commit) |
| `previous` | | Report JSON to list changes against. Empty on a pull request means the base branch's last report |
| `report-dir` | `snoutfox-report` | Where to write the report |
| `artifact-name` | `snoutfox-evidence` | Name of the uploaded report. Empty to skip the upload |
| `pr-diff` | `"true"` | On a pull request, compare with the base branch's last report and keep one comment with the changes |
| `fail-on-requirement-change` | `"false"` | On a pull request, also fail when an existing requirement was changed or removed ([below](#when-the-requirements-change-too)) |

Outputs: `exit-code` and `report-dir`.

## What a pull request shows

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
the comment says there is nothing to compare with. It says the same, and the run shows a warning, if that artifact holds more
than one report, because Snoutfox can't know which one is the last. So give `report-dir` a folder that holds nothing else.

Pull requests from forks get a read-only token, so they get the comparison in the job summary and no comment. Outside
GitHub, `snoutfox check --previous old.json --pr-comment comment.md` writes the same text to a file.

## When the requirements change too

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
      - uses: Oktafku/snoutfox@v0.4.1
        with:
          # ...
          fail-on-requirement-change: ${{ !contains(github.event.pull_request.labels.*.name, 'requirements-accepted') }}
```

It also fails when there is no earlier report to compare with, so run it on `main` once first. From the command line,
the same switch is `snoutfox check --previous old.json --fail-on-requirement-change`.

What this doesn't cover:

- **Who accepts.** Anyone who can label, including an agent with write access, can accept, and the label stays on for
  later commits. To require a named person, list the requirements file, the links file, the pack files and the workflow in
  [`CODEOWNERS`](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners)
  and turn on "Require review from Code Owners" for `main`. Whether a failed check blocks a merge is also a repository setting.
- **Test code.** Snoutfox reads test results. It can't see that a test was emptied, so test changes still need a review.
- **Links.** The comparison doesn't list tests that were linked or unlinked. A change in the links file needs a review too.
