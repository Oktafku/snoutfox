# File formats, version 1

Plain files. Any tool or language can write them; the engine only reads them.

## What stays the same

Version 1 covers the requirements CSV, the results file, clause packs, the mapping and links files and the report JSON.

- A file that is valid in Snoutfox 0.4.1 stays valid, and keeps its meaning, in every release before 2.0. We first promised
  this for 0.4.0, but 0.4.0 accepted three kinds of file that it could read wrongly, and 0.4.1 refuses them: a CSV with a
  quote that is not closed or not doubled, or with a space or text after a closing quote; a CSV without a mapping whose
  column name differs from ours only in capital letters or spaces; and a mapping that names a column which the export doesn't
  have. If another kind of file turns out to hide a requirement or a limit, a later release may refuse it too. The release
  notes will say so.
- New columns and fields may be added, and they are optional. So ignore fields you don't know when you read a report.
- Removing or renaming a field, or changing what it means, needs a new format version and Snoutfox 2.0.
- Files with `evidence-results/0`, `evidence-pack/0` or `evidence-report/0` from Snoutfox 0.x are still read. Snoutfox before
  0.4.0 can't read version 1 files.
- The Markdown and HTML reports and the text on the command line are for people. Their wording and layout can change, so let
  scripts read the JSON and the exit code.
- A verdict can change in a later release if it was wrong, or if the files don't show that it was right. A pass becomes a gap
  if the test did not run, broke off or ended with an error, if a check inside it failed, if it has nothing to do with the
  requirement, or if its name fits several requirements alike. A fail becomes a pass if nothing had failed. The release notes
  say so.

## 1. Requirements: CSV, UTF-8, one row per requirement

The separator is a comma or, from version 0.3.1 on, a semicolon, as Excel writes it in many countries. Numbers use a decimal point.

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
`likelihood`, `change` (or defaults for them in a mapping file). Extra columns are allowed and ignored. A row with
more filled cells than the header has columns is an error, and so is a column that Snoutfox reads and that appears twice.
From version 0.4.1 on, these are errors too, because a requirement or a limit could get lost without a message: a quote that is
not closed or not doubled (write `"the ""safe"" state"`), a space or text after a closing quote, and, without a mapping file,
a column name that differs from one above only in capital letters or spaces (`Threshold`).

## 2. Results: JSON, one file per run

```json
{
  "schema": "evidence-results/1",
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
- `source` says where the value comes from, for people. From version 0.4.2 on, the reports show it next to the value.
- `value` is a finite number (booleans are rejected; write pass/fail checks as a share or a count).
- `metric` must match the requirement's `metric`. That catches results written against an old requirements file.
- Extra keys are allowed and ignored.

## 3. Clause pack: TOML

```toml
schema = "evidence-pack/1"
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
| `ai-act` | `aia` | AI Act Art. 9-15 (article and paragraph level), Art. 72, Annex IV points | draft; wording matches the consolidated text of 27 July 2026, which includes Regulation (EU) 2026/1744 |
| `cra` | `cra` | CRA Annex I Part I (1), (2)(a)-(m), Part II (1)-(8), Annex VII points 1-8 | draft; wording matches the Official Journal text of 20 November 2024; the clause titles are our own short labels |
| `example-ai-act` | `aia` | three article titles | format example only |

If two packs define the same clause, as `ai-act` and `example-ai-act` do, the report lists it once for each of them. From version
0.4.2 on, a pack that is given twice is read once.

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

Unknown field names are rejected. A column that `[columns]` names must be in the export, unless `[defaults]` has a value for that
field; up to 0.4.0, a missing optional column was silently left empty. Example: `examples/rm-export/`.

## 5. JUnit XML (`--junit`) and links file (`--links`, optional)

The links file, folders and patterns, and the rules below for names, labels, suites, and disabled or skipped tests need
version 0.3.1 or newer. Version 0.2.1 and older link more loosely, and can count a disabled test, or a program that skipped
all its checks, as passed.

Standard JUnit XML from any runner. `--junit` takes files, folders (every `*.xml` in them, also in subfolders) and patterns
such as `'reports/*.xml'`, and can be repeated. A file that is named twice is read once. An empty name, as from a variable that
isn't set, is an error from version 0.4.2 on. Before, it stood for every XML file under the current folder.

A test case links to a requirement in one of these ways. The links file adds to the others. A test with a `req` property
is not looked up by label or name.

1. **Property**: `<property name="req" value="ID"/>`. The pytest plugin writes it for `@pytest.mark.req("ID")`.
2. **CTest label**: `set_tests_properties(crypto PROPERTIES LABELS "REQ-1")`. Labels that are no requirement ID are ignored.
3. **Name**: a known requirement ID in the class, test or suite name. A suite that stands for a class is left out, because
   the tests carry their own class name.
4. **Links file**: a list of test names per requirement, for tests you can't or don't want to change.

### IDs in names

Case is ignored and `-` equals `_`. For `REQ-1`:

| Links | Does not link |
|---|---|
| `REQ-1 rejects a replay`, `REQ-1: ...`, `req_1::works` | `REQ-10`, `REQ-1a`, `XREQ-1` |
| `test_req_1_rejects_replay`, `TestREQ_1_Rejects` | `REQ-1.1`, `REQ-1-2`, `REQ-1-SEC` |
| `TestAuth/REQ-1_rejects_a_replay` (Go's `t.Run("REQ-1 rejects a replay")`) | `latest_req_1_rejects` |

- A wrong link can turn an untested requirement into a pass, so a doubtful name does not link.
- An ID that is only a number (`3`, `1.2`), only a plain word (`login`) or, from version 0.4.1 on, one letter and a number
  (`V1`, `S3`) is in too many names to be a sign of anything. It links by property, label or links file.
- An underscore and a word (two letters or more) may follow the ID only if the ID ends in a digit and no other ID in the
  file continues it. With both `REQ-1` and `REQ-1-SEC` in the file, `req_1_rejects_replay` does not link to `REQ-1`.
- IDs that differ only in capital letters, `-` and `_`, such as `REQ-1` and `REQ_1`, look the same in a name. From version
  0.4.2 on, a passed test links to none of them by name, and a failed or skipped one to all of them. A property, a label or
  the links file tells them apart.
- `DISABLED_` may stand in front of the ID (from version 0.4.2 on). In GoogleTest, this prefix switches a test off, and the
  test then shows up as not run.

### Links file: TOML

```toml
[links]
REQ-1 = ["tests.test_login::test_wrong_password", "tests.test_token::*"]
"SRS-1.1" = ["unit::parses the header"]      # an ID with a dot needs quotes
```

Names are written as `<class name>::<test name>`, as in the report; the class name is JUnit's `classname`. `*` stands for any
text, everything else is taken literally. A name that no test has is invalid input, so a renamed test can't drop out unseen.

### Passed, failed, not run

A test counts as failed if it has `<failure>` or `<error>`, or `fail`, `failed`, `failure`, `error` or `broken` as its `status` or
`result`. It counts as not run if it has `<skipped>`, or any other word there that doesn't say that it ran (`run`, `completed`,
`pass`, `passed`, `ok`, `success`, `successful`, `succeeded`, `true`). The report quotes that word, and from version 1.1.0 on
also the word of a test that failed without `<failure>` or `<error>`. Up to 0.4.0, a word that Snoutfox didn't know was
ignored. So a scenario that Behave calls `untested` was a pass if Behave ran with `--no-skipped`, which leaves `<skipped>` out.
A test that counts as not run is never a pass, and the reason in the report says how many there are.

Some tools write a test like a pass although nothing was checked, or lose a failure. From version 0.4.0 on:

- **A suite reports a failure that none of its tests shows**, such as a crash or a failed set-up. Every requirement that the
  suite's tests link to fails.
- **A parent test whose subtests were all skipped** (Go: `t.Run` with `t.Skip`) counts as not run, also if the parent
  checked something itself: the file doesn't show that. If some were skipped, the parent stays a pass with a note.
- **Jest's `test.todo`** looks like a pass in `jest-junit` output, but the suite's test count leaves it out. The file doesn't
  say which test it was. So if a suite lists more tests than it counts, every test in it that took 0 seconds counts as not
  run. That can include a real, very fast test: move the to-do test to another file, or link the fast test with a slower one.
  This works only while the file has `jest-junit`'s default root name, `jest tests`. With another `suiteName`, a to-do
  test still looks like a pass.
- **A known failure** (pytest's `xfail`, Playwright's `test.fail()`, from 0.4.1 on also Qt Test 5's `QEXPECT_FAIL`) counts as
  failed: the test says that the requirement is not met yet.
- **A skipped test in Qt Test 5** has no `result`. From 0.4.1 on it counts as not run, if another test in its suite has
  `result="pass"`. In these files a suite's `errors` also counts warnings and debug lines, so it isn't read as a failure.
- **A test without a single assertion** (`assertions="0"`, written by PHPUnit and Boost.Test) counts as not run, if the tool
  counted assertions in another test of that file. If every count is 0, the checks may come from a library that the tool
  doesn't count, so the test stays a pass with a note.
- **A test that passed only on a retry** (`<flakyFailure>`, `<flakyError>`) stays a pass, with a note.

CTest and Meson report a whole test program as one test, and so does Bazel if the program writes no XML file itself. The test
passes if the program ends with 0 (in CTest, unless the project sets `FAIL_REGULAR_EXPRESSION`), even if every check was
skipped, or one failed or never ran. So Snoutfox also reads the program's output in `<system-out>` and `<system-err>`. Bazel
writes it next to the test, in the suite, and Snoutfox reads it there from version 0.4.2 on. If the output is
[TAP](https://testanything.org/tap-version-14-specification.html), these rules apply, and the first one that fits counts:

| In the output | The test |
|---|---|
| `not ok` without `# SKIP` or `# TODO` | failed (from 0.4.1 on) |
| `Bail out!`, or fewer checks than the plan (`1..5`) says | failed, because the program broke off (from 0.4.2 on) |
| the plan `1..0`, or `# SKIP` or `# TODO` on every check of the plan | not run |
| `# SKIP` or `# TODO` on some checks | keeps its result, and the report says how many |

A check without a number (`not ok - text`) is read only if the output also has a plan. Indented lines belong to a subtest and
can't fail the test by themselves, because the line of their parent sums them up. Snoutfox reads the output of every test in
the file this way, so a test that only prints a sample such as `not ok 1` counts as failed too.

CTest cuts the output of a passed test after 1,024 bytes unless you raise the limit (`ctest --test-output-size-passed 1000000`).
If checks are missing because of that, the test keeps its result, with a note from version 0.4.2 on.

For a test with `protocol: 'tap'`, Meson writes a suite with one test per check that ran. If the program then crashes, breaks off
or ends with an error, Meson says so on its command line and in its own log, but no test in the JUnit file shows it. From version
0.4.2 on, Snoutfox finds it in the suite's output: by `Bail out!`, by Meson's line `(test program exited with status code 1)`, or
by a plan or check numbers that don't fit the checks that ran. It counts as a failure that only the suite reports (above).

`Bail out!`, that line and missing checks count in the output of every suite, whatever tool wrote it. So if a test of a Gradle
class prints one of them only as a sample, every requirement that the tests of this class link to can fail.

Snoutfox also reads the summary lines of GoogleTest, cmocka, Rust, pytest, unittest, JUnit, doctest and Catch2, and counts the
test as not run if they say that nothing ran. Other text ("3 skipped") is only quoted. A summary at the end is missing if CTest
cut the output.

What Snoutfox can't see, because the file looks the same as for a real pass:

- an empty `describe` in Node's test runner, an inconclusive NUnit test written by `JunitXml.TestLogger`, `test.fails` in
  Vitest, a Meson TAP check marked `not ok # TODO`, a Behave scenario without steps, some skipped rows of a data-driven Qt Test 5
  function (only an XML comment mentions them), and every test of a Robot Framework `--dryrun`;
- a Meson TAP program that ran into its time limit with no planned check missing, or that crashed after another mistake in its
  output, such as a line `TAP version 13` that is not the first one. Meson's file then doesn't say how the program ended;
- an old result file. Some tools, such as Maven Surefire, leave the files of earlier runs in the report folder, so a deleted or
  crashed test can still show its last pass. Empty the folder before each run;
- a test that was emptied or checks the wrong thing. So a person still has to review the tests.

### Failed tests without a requirement

A failed test that is linked to no requirement changes no verdict and not the exit code. From version 0.4.1 on, the reports, the
pull request comment and the command line list these tests by name, because the link can be missing due to the failure itself: a
package that doesn't compile, or a class whose set-up fails, is reported under a name without an ID. Known failures are
not listed. Go reports a failed subtest and its parent, so the parent is left out.

### Results without requirements (`snoutfox scan`)

From version 1.1.0 on, `snoutfox scan reports/` applies these rules to result files alone, without a requirements file. It takes
files, folders and patterns, as `--junit` does. XML files of another kind, such as a coverage report, are left out and counted.
This is what it says about three programs that CTest reports as passed:

```text
3 test(s) in 1 file(s): 1 passed, 1 failed, 1 not run

Look fine in the results, but are not a pass:
  reports/ctest.xml: failed test: parser::parser: 1 of 3 checks inside it failed (not ok)
  reports/ctest.xml: not run: radio::radio: the whole program was skipped

Some such tests can't be told from a real pass in a result file. The cases we know: https://github.com/Oktafku/snoutfox/blob/main/docs/formats.md#passed-failed-not-run
```

- The first list holds the tests that count as failed or not run although the file has no `<failure>`, `<error>` or `<skipped>`
  for them, the known failures, and the files without any test. A second list holds the passed tests with a note.
- A test that the file itself shows as failed or skipped is only counted, because your test tool shows it too.
- The exit code is 1 if the first list has an entry, else 0, and 2 for invalid input. 0 doesn't mean that every test checked
  something: what Snoutfox can't see ([above](#passed-failed-not-run)), it can't see here either.

## 6. Report (output of `snoutfox check --report-dir DIR`)

`evidence-<release>.json` (schema `evidence-report/1`), `evidence-<release>.md` and `evidence-<release>.html` are written from
the same data. The Markdown gives the number of linked tests and names those with a note; the other two name them all. The HTML
file is self-contained (inline CSS and SVG, no JavaScript, nothing fetched), follows the reader's light or dark setting, has an
Auto / Light / Dark switch and prints light on A4. From version 0.4.2 on, all files are written before they replace those
of the last report, and a link with one of these names is replaced, not followed. If the path given for the report folder
goes through a link in the Git checkout or below the current folder, Snoutfox stops with an error, because someone else's branch
can bring such a link. If it is yours, name the place behind it instead.

| JSON key | What it holds |
|---|---|
| `tool`, `generated_at` | Name and version of the tool, and when it wrote the report |
| `release`, `commit` | From the results file, else from `--release` and `--commit` |
| `results_generated_at` | From the results file |
| `inputs` | `role`, `path` and `sha256` of each input file |
| `summary` | Number of requirements per status |
| `requirements` | From the requirements file: `id`, `statement`, `metric`, `comparator`, `threshold`, `rationale`, `clauses`, `components`, `risk` and its factors `impact`, `likelihood` and `change` (the factors from 0.4.2 on). The verdict: `status`, `reason`, `value` and `value_source` (from 0.4.2 on). The linked tests: `tests_passed`, `tests_failed`, `tests_not_run`, `failed_tests` (names) and `tests` (all of them, each with `name`, `outcome` = passed, failed or skipped, and a `note` if the result needs a second look) |
| `gaps` | IDs, highest risk first |
| `unlinked_failed_tests` | Names, from 0.4.1 on |
| `clauses` | Each pack clause with its mapped requirements and their status. A pass is about the requirement and its tests, not about the clause |
| `diff` | What changed since the `--previous` report, `null` without one: `previous_release`, `previous_generated_at`, `previous_commit`, `changed` (status), `criteria` (metric, comparator or threshold), `edited` (`field` = statement, reason, risk, clauses and, from 0.4.2 on, component; also impact, likelihood or change score if the risk stayed the same), `added` and `removed`. A field that the older report lacks is skipped |

`--pr-comment FILE` writes the diff as short Markdown for a pull request, worst first, at most 30 rows. GitHub limits the length
of a comment, so from version 0.4.2 on, a text over 180 characters is cut to the place where it changed. For a link in place of
FILE or on the way to it, the rule is the same as for the report folder.

When any requirement names a component, the Markdown adds "Requirements by component": a Mermaid diagram (one box per component
with its requirements inside, gaps in red, no connecting lines; GitHub renders it) and the same data as a table. It helps with
the architecture parts of a technical file (CRA Annex VII point 2(a), AI Act Annex IV point 2) but is not an architecture
description: it shows only what the requirements name.

The Markdown and HTML reports round a measured value to six digits, unless the rounded one would be on the other side of the
limit. Limits keep all their digits. Text from the input files is shown as written in all three formats. In Markdown, characters that GitHub would read as
formatting, links, images or HTML are escaped, web addresses are not clickable, and `@name` gets an
invisible space so that nobody is notified. Diagram labels use character codes for everything
except letters, digits, spaces and `_ . -`. On the command line, each message stays on one line, control characters become spaces, and "##[", "##vso[",
"##teamcity[" or a leading "::" is split, because terminals and CI services read them as commands. The Action also
switches GitHub's commands off while the check runs.

### Tests by point of CRA Annex I

From version 1.1.0 on, a report with the pack `cra` comes with one more page, `evidence-<release>.cra.html`. It has the same data,
sorted by the points of Annex I of the Cyber Resilience Act: each point with the requirements that name it, their tests, results
and gaps, and the points that no requirement names. [Annex VII, point 6](https://eur-lex.europa.eu/eli/reg/2024/2847/oj) asks for
reports of the tests carried out to verify conformity with Annex I. This page helps to put them together and doesn't replace
them.

The bar at the top has one slice per point, in the colours of the report. If the requirements that name a point differ, the worst
one counts: fail, then no result, then untested. An empty slice is a point that no requirement names.

It doesn't say that a point is met. It also can't know which points of Part I (2) apply: that is for the manufacturer's risk
assessment to say (Article 13(3) and (4)). The introductory wording of Part I (2) is on the page only if a requirement names it.
Without points of Annex I in the report there is no such page, and one that an earlier report left under that name is deleted.

### Check a report again (`snoutfox recheck`)

From version 1.1.0 on, `snoutfox recheck evidence-1.4.json archive/` says whether a report still fits the files it was made from.
It looks for each input in that folder and its subfolders by file name and SHA-256, so the files may have moved. Without a folder
it takes the current one. It doesn't open the paths that the report names, because a report from someone else could name any file
of your computer. Then it judges the files again and compares the result with the report and its pages:

```text
same files: 7 of 7, by SHA-256
same requirements and verdicts: 2 pass, 0 fail, 0 no result, 1 untested
same pages: evidence-1.4.md, evidence-1.4.html, evidence-1.4.cra.html
not checked, because the files don't say it: date, release, commit
```

The exit code is 0 if all of it is the same, also for a report with gaps. It is 1 if something differs, which the output names,
and 2 for invalid input.

Keep the input files with the report, byte for byte, or there is nothing to check later:

- The GitHub Action uploads only the report, so the input files need an upload step of their own.
- Git can change line ends when it checks out a file (`core.autocrlf`), and then the SHA-256 differs.
- Input that came from a pipe is gone after the check.

What it can't show:

- **That the report is honest.** It has no signature. Whoever changes the files and writes a new report gets a pair that fits. If
  that matters, keep the report or its SHA-256 where changes are recorded.
- **That nothing was left out.** It looks for the files that the report lists. If a result file was never given to `check`,
  `recheck` doesn't name it, even if it is in the folder.
- **What only the report says:** when it was written, and the comparison with an earlier report (`--previous`). A release and a
  commit are confirmed only if they come from the results file, not if they were given on the command line. The last line of the
  output names what was not checked.
- **The wording of another version.** If another version of Snoutfox wrote the report, its reasons, test lists, clause list,
  bundled packs and pages are not compared. A later version can also judge more strictly. For the full comparison, run the version
  that wrote the report, for example `uvx snoutfox@1.1.0 recheck evidence-1.4.json archive/`. Versions before 1.1.0 don't have
  the command.

## Cross-checks (`snoutfox validate` and `snoutfox check`)

- every result points to a known requirement and the same metric;
- results exist only for requirements with a metric, at most one per requirement per run;
- tests and the links file name only known requirement IDs;
- every name in the links file is the name of a test;
- `--release` and `--commit` don't contradict the results file (`check` only);
- every clause ID in the requirements exists in a loaded pack (only when at least one pack is given).

`validate` exits 0 when valid, 2 when not. `check` also exits 1 when any requirement fails or lacks evidence, and, with
`--fail-on-requirement-change`, when a requirement in the `--previous` report was changed or removed. Every
problem in a file is listed, not only the first.

A file that can't be read at all is invalid input too and exits 2, also for `--previous`: one that is missing, not UTF-8,
or not valid CSV, JSON, TOML or XML.
