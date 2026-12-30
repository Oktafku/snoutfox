# Component design

How the engine is built. Users start with the README; this page is for contributors. `tests/test_docs.py` fails if a
module in `src/snoutfox/` is missing from the table below, so the page can't silently fall behind the code.

## Data flow

What goes in and what comes out. The README shows one example of it as a picture.

```mermaid
flowchart LR
    A["Your requirements<br/>(CSV, or an export from<br/>DOORS, codebeamer, Jira...)"] --> E
    B["Your test run<br/>(JUnit XML from pytest<br/>or any runner)"] --> E
    L["Links file, if tests don't<br/>name their requirement (TOML)"] -.-> E
    C["Measured values<br/>(accuracy, drift, latency...<br/>as results JSON)"] --> E
    D["Clause pack<br/>(AI Act, CRA: bundled,<br/>or your own TOML)"] --> E
    E{{"snoutfox check"}} --> F["Per requirement:<br/>pass / fail / no result / untested"]
    E --> G["Gaps ranked by risk<br/>(impact x likelihood x change)"]
    E --> H["Exit code for CI:<br/>0 clean, 1 gaps (or changed<br/>requirements, if you ask), 2 bad input"]
    E --> R["Dated report (JSON, Markdown, HTML):<br/>clause coverage, input hashes,<br/>changes since the last report.<br/>With the CRA pack also a page<br/>with the tests by point of Annex I"]
    E --> C2["Pull request comment:<br/>what got worse, better, new,<br/>or has a changed criterion"]
    P["Last release's report, or the<br/>base branch's on a pull request"] -.-> E
    B --> S{{"snoutfox scan"}} --> T["Tests that look fine,<br/>but are not a pass"]
    O["An earlier report<br/>and its input files"] --> K{{"snoutfox recheck"}} --> V["What differs between the report<br/>and what the files give now"]
```

1. **Requirements** say what must hold. A *measured* requirement has a metric, a threshold and the reason for it
   (e.g. "p99 latency <= 100 ms, because the control loop runs at 100 ms"). A *test-verified* requirement has none
   and passes when its linked tests pass. The report flags those as having no acceptance criterion.
2. **Tests** link to requirements with `@pytest.mark.req("REQ-1")`, or by putting the ID in the test name for other
   runners (case and `-`/`_` ignored, so a Rust test module `req_1` works), or with a links file that lists test names.
3. **Measured values** come from the user's own evaluation code. Helpers in `snoutfox.checks` cover the usual ML
   ones (metric per data slice and the worst slice, robustness under a declared perturbation, PSI drift), and
   `ResultsWriter` writes the results file. The engine only judges the numbers.
4. **`snoutfox check`** joins everything and fails the pipeline when evidence is missing or a requirement fails.
5. **The report** (`--report-dir`) is the evidence record for the release. Pass last release's report JSON with `--previous`
   to list what changed, including requirements that were reworded, removed or given a looser threshold.

`snoutfox scan` needs only the test results: it applies the same rules to them and lists what looks fine there, but is not a
pass. `snoutfox recheck` takes an earlier report and its input files, judges the files again and names what differs.

## Components

```mermaid
flowchart LR
    subgraph inputs[Input files]
        REQ[requirements CSV<br/>or tool export]
        MAP[mapping TOML]
        RES[results JSON]
        JU[JUnit XML]
        LINKS[links TOML]
        PACK[clause pack TOML<br/>or bundled name]
    end
    BUND[bundled packs<br/>src/snoutfox/packs] -.-> PACK
    PLUG[pytest_plugin] -. writes req IDs into .-> JU
    subgraph yours[Your evaluation code]
        CHK[checks] --> RW[results]
    end
    RW -. writes .-> RES
    REQ --> FMT[formats]
    MAP --> FMT
    LINKS --> FMT
    RES --> FMT
    PACK --> FMT
    JU --> JUNIT[junit]
    FMT -- known IDs, links --> JUNIT
    FMT --> JUDGE[judge]
    JUNIT --> JUDGE
    CLI[cli] --> FMT
    CLI --> JUNIT
    CLI --> JUDGE
    CLI --> REP[report]
    JUDGE --> REP
    PREV[previous report JSON] -.-> REP
    REP --> HTML[htmlreport]
    REP --> OUT[evidence-release.json<br/>evidence-release.md]
    HTML --> OUTH[evidence-release.html<br/>evidence-release.cra.html]
    REP --> COM[pull request comment<br/>Markdown]
    CLI --> REC[recheck]
    OUT -. an earlier report .-> REC
    REP -- "the same, made again<br/>from its input files" --> REC
    REC --> DIF[what differs]
```

| Module | Job | Reads | Gives |
|---|---|---|---|
| `formats` | Load and validate requirements (with an optional column mapping), results, clause packs and the links file; resolve a pack argument to a file or a pack bundled in `src/snoutfox/packs/`; cross-check them. Reads every input file once and keeps the SHA-256 of what it read, so the report names the bytes that were judged | CSV, TOML, JSON | `Requirement`, `Results`, `Pack`, links per ID; a list of every problem found |
| `junit` | Find the JUnit files behind files, folders and patterns; link each test case to requirement IDs (property `req`, else a CTest label or a known ID in the class, test or suite name, plus the links file); see tests that a tool reports as passed although they did not run, broke off or had a failed check inside, and failures that only a suite reports ([rules](formats.md#5-junit-xml---junit-and-links-file---links-optional)) | JUnit XML, links per ID | `TestCase` (name, outcome, requirement IDs, note if the result needs a second look, and whether the file shows it as fine) |
| `judge` | Decide pass / fail / no result / untested per requirement; sort the gaps by risk | the objects above | `Verdict` list, ranked gaps |
| `report` | Build the report: verdicts, ranked gaps, requirements by component (Mermaid boxes + table), clause coverage, provenance (SHA-256 of every input, release, commit, tool version); diff against a previous report (status, criterion, other requirement edits, added, removed); render Markdown and the short pull request comment; write JSON, Markdown and HTML next to the last report, then move them into place | verdicts, packs, input paths, previous report JSON | `evidence-<release>.json`, `.md`, `.html` and, with points of CRA Annex I, `.cra.html` |
| `recheck` | Read an earlier report; find its input files in a folder by name and SHA-256, never by the path that the report names; name what differs between that report and a new one from the same files, also in the pages next to it. If another version wrote it, leave out what that version may word differently, bundled packs too | report JSON, a folder | the files, a list of differences |
| `htmlreport` | Render the report JSON as self-contained HTML pages. The report: headline and status bar (one slice per requirement, fails at the right end), changes, gaps, failed tests without a requirement, requirements with their linked tests (folded), a bar per component, clause-coverage cells, provenance, and a "powered by Bug Zapper" footer. The CRA test index: a bar with one slice per point of Annex I in the colour of the worst requirement that names it, and under each point the requirements that name it, with their tests. Inline CSS and the bundled SVG marks (`src/snoutfox/assets/`) only, no JavaScript and nothing fetched. Light or dark follows the browser, and an Auto / Light / Dark switch (CSS `:has`) overrides it; print is always light on A4 | report dict | HTML text |
| `checks` | Metric helpers for ML components: MAE, accuracy, metric per data slice and the worst slice, robustness drop under a declared perturbation, PSI drift. They return numbers; the judge decides | plain Python sequences, a predict function | one float (or slice label and float) |
| `results` | `ResultsWriter`: collect measured values in evaluation code and write `evidence-results/1` | requirement ID, metric name, value | results JSON |
| `pytest_plugin` | `@pytest.mark.req("ID")` writes the ID into pytest's JUnit XML | pytest markers | `<property name="req">` |
| `cli` | `snoutfox validate`, `snoutfox clauses` (lists a pack's clause IDs) and `snoutfox check` (with `--report-dir`, `--release`, `--commit`, `--previous`, `--pr-comment`, `--fail-on-requirement-change`), `snoutfox scan` (tests that look fine in the result files, but are not a pass) and `snoutfox recheck` (also names what the files can't confirm, such as the date); exit codes for CI. Says what to do when no test links or when a test name can't tell two IDs apart, and lists linked tests with a note and failed tests without a requirement. A missing input file is invalid input (2), and so is a report folder or comment file behind a link in the checkout | command-line arguments | text summary, report files; exit 0 / 1 / 2 |

## Rules the judge applies

| Requirement kind | Status |
|---|---|
| Measured (has metric, comparator, threshold) | **fail** if the value misses the threshold or a linked test failed; **no result** if this run has no value; else **pass** |
| Test-verified (no metric) | **fail** if a linked test failed; **pass** if at least one linked test passed (reported as "no acceptance criterion"); **untested** if none |

Skipped and disabled tests count as not run, and so do tests that a tool writes as passed although nothing was checked
([list](formats.md#passed-failed-not-run)). A test program that broke off counts as failed. A failure that only a suite
reports fails the requirements its tests link to. A failed test that is linked to no requirement changes no verdict, so every
output lists it instead. A pass with a weak spot (some checks skipped, a retry, linked tests that did not run) stays a pass,
and the report and the command line say so. Gaps are sorted by risk score (high first), then fail before no result before
untested, then by ID.

## Exit codes

`0` valid and no gaps · `1` at least one gap, or a changed or removed requirement with `--fail-on-requirement-change` (`check` only) · `2` input files invalid or inconsistent.

For `scan`, `1` means that a test looks fine but is not a pass. For `recheck`, it means that the report and the files don't fit
together.

## Boundaries

- Standard library only (csv, json, tomllib, xml.etree, math, bisect). The check helpers take plain sequences, so
  numpy arrays or pandas columns work after `list(...)`, and the engine never imports an ML framework. XML is parsed with `xml.etree`, which does not fetch
  external entities.
- The engine has no network access and no ALM or issue-tracker connectors. The engine reads exported files.
- The Markdown report and the pull request comment escape input text (`_cell` in `report`), because GitHub renders them.
- The HTML pages escape every input value (`html.escape`) and load nothing from outside the file, so they can be
  opened offline, attached to a ticket or printed to PDF.
- `suggest/` is a separate, optional package (`snoutfox-suggest`) with its own dependencies. It imports the loaders from
  `formats`; nothing in `src/snoutfox/` imports it. It writes a review file and never edits the requirements, so a
  clause reaches the engine only after a person has put it in the `clauses` column.
- `action.yml` (GitHub Action) is a thin wrapper: it runs `snoutfox check` from the action's own checkout, without
  installing or downloading anything, appends the Markdown report to the job summary, uploads the files of the report and
  passes the exit code on. Which report that is, it takes from what Snoutfox says it wrote, not from what is in the folder. On a
  pull request it also downloads the base branch's last report (artifact of the newest push run of the same workflow that has one
  and whose commit is on that branch) as `--previous`, and posts or updates one comment with the text the engine wrote. If that
  artifact holds more than one report, it uses none and says so. It judges and compares nothing itself. Missing permissions never
  fail the job, except with `fail-on-requirement-change`, which fails when there is no earlier report. `tests/test_action.py`
  runs its shell steps with a stand-in for `gh`.
- `skills/snoutfox/SKILL.md` holds instructions for AI coding agents and no code. Nothing in the package reads it. It can only
  ask an agent to leave requirements alone; the diff on the pull request is what shows whether it did.
- The report JSON is the evidence record and the input for the next release's diff; the Markdown is a rendering of
  it. The report records which inputs it was built from, by hash, so `recheck` can judge them again and compare. That shows
  that the two fit together, not who wrote them: the report has no signature.
