# Design log

Every format field and clause mapping is recorded here with the public source it comes from. Nothing in this repository
comes from client or employer work.

| Date | Decision | Why / source |
|---|---|---|
| 2026-12-15 | Python, standard library only for the engine (csv, json, tomllib) | Fast to a demo; runs anywhere Python 3.11+ runs. A single-binary engine is a roadmap item, taken up only if a pipeline user asks |
| 2026-12-15 | Three plain-file inputs: requirements CSV, results JSON, clause pack TOML | Files are the contract between the team's own tests and the engine, so the engine never needs to know the test framework or the ML stack |
| 2026-12-15 | Every threshold must have a rationale | The owner's method: a threshold without a reason can't be audited. Already used in the public [vehicle-telemetry-evidence](https://github.com/Oktafku/vehicle-telemetry-evidence) requirements (MIT, same author) |
| 2026-12-15 | Risk score impact × likelihood × change, each 1–3 | Same public repo; general risk-based testing practice |
| 2026-12-15 | Results carry `release`, `generated_at` and optional `commit` | Evidence has to be tied to a release and a date to be re-checked later |
| 2026-12-15 | Results must name the metric again | Detects results produced against an older requirements file |
| 2026-12-15 | Clause packs are data files with an `id` prefix (`aia:art15`) | New regulations without code changes; several packs at once (e.g. AI Act and CRA) |
| 2026-12-15 | Example pack lists only AI Act article numbers and titles | Source: Regulation (EU) 2024/1689, [ELI](https://eur-lex.europa.eu/eli/reg/2024/1689/oj). Paragraph-level wording and mappings wait for milestone 5 and are checked against the Official Journal text |
| 2026-12-15 | Example telemetry mappings (data checks → Art. 10, drift → Art. 15, model accuracy → Art. 9 and 15) | Illustrative only, to test the format. Not a compliance claim |
| 2026-12-15 | No ALM connector (Jira, Xray, Polarion, codebeamer) | Out of scope by design: the engine reads exported files only |
| 2026-12-16 | uv for environment, lockfile, test runs and builds; `uv.lock` committed; CI uses astral-sh/setup-uv | Owner, 2026-12-16. Same tool as vehicle-telemetry-evidence; reproducible CI. The package itself stays pip-installable |
| 2026-12-16 | Requirements may have no metric ("test-verified"); they pass when linked tests pass and are flagged "no acceptance criterion" | Real exports from requirements tools hold ID and text; thresholds are rarely a structured attribute. Showing that gap is part of the value (owner discussion, 2026-12-16) |
| 2026-12-16 | Column-mapping TOML for tool exports instead of tool-specific importers | Every requirements tool and Jira can export CSV; one mapping file covers them without code. Reading an exported file is not a connector. ReqIF import is deferred until discovery calls show demand |
| 2026-12-16 | JUnit link: `<property name="req">` first, else a known requirement ID in the test name | JUnit XML has no requirement field. pytest writes `user_properties` as `<property>` elements (pytest docs, junitxml); other runners can put the ID in the test name. Matching only known IDs avoids false links |
| 2026-12-16 | `check` exits 1 on any gap (fail, no result, untested) | An evidence gate should fail closed. A tolerance option can come later if users ask |
| 2026-12-16 | Docs kept in step by tests (`tests/test_docs.py`): modules in `docs/design.md`, CLI commands in the README, Mermaid diagrams present | Owner asked for clear docs checked before each merge; GitHub renders Mermaid in Markdown, so the diagrams stay text and reviewable |
| 2026-12-16 | Report = one JSON record plus a Markdown rendering of it | JSON is what the next release diffs against and what a tool can read; Markdown renders on GitHub and in CI artifacts without extra software |
| 2026-12-16 | Provenance by SHA-256 of every input file, plus release, results time, commit and tool version | Evidence is only re-checkable if it says exactly which inputs it came from. Same idea as the requirements hash in vehicle-telemetry-evidence |
| 2026-12-16 | Diff by requirement status (changed, added, removed), values shown for changed ones | A reviewer's first question between releases is "what got worse or is new"; full value diffs can come later if asked |
| 2026-12-16 | Clause coverage lists every clause in the loaded packs, including those with no mapped requirement | Unmapped clauses are a gap a reviewer should see, not hide |
