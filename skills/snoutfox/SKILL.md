---
name: snoutfox
description: Link tests to written requirements and check the evidence with the Snoutfox command line. Use when a project has a Snoutfox requirements CSV or runs `snoutfox check`, when adding or changing a test that verifies a requirement, when a Snoutfox check fails, or when asked for requirements traceability or a test evidence report.
license: Apache-2.0
compatibility: Python 3.11+ and the snoutfox package, in a version that has the `snoutfox clauses` command
---

# Snoutfox

Snoutfox reads a requirements CSV and test results (JUnit XML), and says per requirement: pass, fail, no result or
untested. A requirement is a decision a person made. Your job is the code and the tests.

## The one rule

Do not edit, reword, delete or re-score an existing requirement to make a check pass, and do not weaken or empty the test
behind it. That includes the limit, its reason, the risk scores, the clauses and a column mapping file. Never add the
label or approval that accepts a requirement change.

If a requirement looks wrong, or can't be met, stop and tell the person: the requirement ID, the value or test you got,
and what you think should change. Edit it only when they ask for that change. Where the pull
request comparison is set up, Snoutfox reports requirement edits there.

## Work loop

1. Find how this project runs Snoutfox: look for `snoutfox` in the CI workflow, `AGENTS.md`, `CLAUDE.md` or the README. Use
   the same requirements file, packs and test command.
2. Read the requirements your change touches before you write code.
3. Write or update the test and link it to the requirement (below).
4. Run the tests with JUnit output, then the check:

   ```bash
   pytest --junitxml=junit.xml
   snoutfox check --requirements requirements.csv --junit junit.xml --report-dir snoutfox-report
   ```

5. Fix the code for each gap you were asked to close, then run both commands again. Old JUnit files give old answers. If a
   fix changes what others rely on, such as a message or file format, an interface, stored data or a dependency, stop first:
   say what you would change and let the person decide.
6. Report what is still open. Don't call the work compliant or certified: the report is evidence, not an assessment.

Exit codes: `0` no gaps, `1` at least one gap (or a changed requirement, with `--fail-on-requirement-change`), `2` invalid
input. On `2`, read the listed problems: nothing was judged.

## Link a test to a requirement

- pytest: `@pytest.mark.req("REQ-1")`. The marker ships with the package.
- Any other runner that writes JUnit XML: put the ID at the start of the test or module name. Case is ignored and `-` equals
  `_`: `req_1::rejects_replay` links to `REQ-1`. From version 0.3.1 on, an ID in the suite name, `TestREQ_1_RejectsReplay`
  and `t.Run("REQ-1 rejects replay")` link too, and an ID that is only a number or a plain word no longer links by name. In
  0.2.1 and older it does, and can turn an untested requirement into a pass. From 0.4.1 on, one letter and a number (`V1`)
  no longer links by name either. From 0.4.2 on, a passed test doesn't link by name to IDs that differ only in capital
  letters, `-` and `_` (`REQ-1` and `REQ_1`).
- Tests that must not be edited: list their names in a links file and pass it with `--links` (version 0.3.1 or newer, see the
  file formats below).

Link a test only if it would fail when the requirement is broken. One test may name several requirements.

## Read a gap

| Status | Meaning | What to do |
|---|---|---|
| fail | A linked test failed, or the measured value misses the limit | Fix the code. The output names the failed tests |
| no result | The requirement has a metric, but this run has no value | Run the measurement and write it to the results JSON. Never type in a value by hand |
| untested | No metric and no linked test that ran | Write a test, or link an existing one that really verifies it. If the linked test was skipped, find out why |

The highest risk is listed first. A pass "with a note" is weaker evidence, so report it. Report failed tests "linked to no
requirement" too: they change no verdict, but one of them may be the test that a requirement needs. For scripts, read
`gaps` and `requirements` in `snoutfox-report/evidence-*.json`.

## Start a new requirements file

Draft it with the person, and let them confirm each statement, limit and score. Leave `metric`, `comparator` and
`threshold` empty when a test decides. A threshold needs a reason in `rationale`; if you don't know the reason, ask. Risk
is impact x likelihood x change, each 1 to 3.

```csv
id,statement,metric,comparator,threshold,rationale,impact,likelihood,change,clauses
REQ-1,Replayed messages are rejected,,,,,3,2,2,cra:annex1.p1.2d
REQ-2,The 99th percentile response time stays under the control loop period,latency_p99_ms,<=,100,The control loop runs every 100 ms,2,2,1,
```

`clauses` is optional and needs a matching `--pack`. List the valid IDs with `snoutfox clauses cra` (or `ai-act`, or a
TOML file). Don't guess an ID. Clause mappings are informative, not legal advice, so ask a person to confirm them.

All file formats: https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md
