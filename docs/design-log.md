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
