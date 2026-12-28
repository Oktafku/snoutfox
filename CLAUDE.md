# snoutfox

Snoutfox, an evidence engine: requirements plus test results in, requirement-traced evidence out. What it
does and how to run it: `README.md`. Formats: `docs/formats.md`. Decisions and their sources: `docs/design-log.md`.

Code, docs, examples and commit messages use only public data. Maintainer-only checks live in `CLAUDE.local.md`
(not committed).

## House rules

- The engine uses the Python standard library only (design log, 2026-12-15). A new runtime dependency needs its own
  design-log entry first.
- Clause mappings are informative, not legal advice. Cite the primary source (EUR-Lex) for every clause.
- Builds and runs use uv (`uv sync`, `uv run`, `uv build`; lockfile `uv.lock` is committed).
- Before every commit: `uv run ruff check .`, `uv run ruff format --check .` and `uv run pytest -q`, plus the checks in `CLAUDE.local.md` if you have it.
  CI also fails if the tests miss a line or a branch of `src/snoutfox/` or `suggest/` (how to find it: `CONTRIBUTING.md`).
- Docs are part of every change: update `docs/design.md` (data flow, components, judge rules, both diagrams) and
  `docs/formats.md` when behaviour or formats change. Keep the README short: what it is, one picture, install, and links.
  Detail goes to `docs/`. `tests/test_docs.py` catches missing modules, commands and files, and runs the README example;
  before asking for a merge, also read both diagrams and the README picture against the code.
- Work on a branch and open a PR. The owner merges.

## Skills in `.claude/skills/`

| Skill | Use it for |
|---|---|
| `ponytail` | Smallest complete change. Default mode for code work here |
| `ponytail-review` | Lean review of a change or PR before asking the owner to merge |
| `ponytail-audit` | Whole-repo audit at each milestone end. Report only, changes nothing |
| `humanizer` | Strip AI-writing tells from README and docs. Keeps every fact |

Sources and pinned commits: `.claude/skills/SOURCES.md`.

## Coding guidelines (Karpathy)

From [forrestchang/andrej-karpathy-skills](https://github.com/forrestchang/andrej-karpathy-skills) (MIT), based on
Andrej Karpathy's notes on LLM coding pitfalls. They bias toward caution over speed; for trivial tasks, use judgment.

### 1. Think before coding

Don't assume. Don't hide confusion. Surface tradeoffs.

- State your assumptions explicitly. If uncertain, ask.
- If multiple interpretations exist, present them; don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop. Name what's confusing. Ask.

### 2. Simplicity first

Minimum code that solves the problem. Nothing speculative.

- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If you write 200 lines and it could be 50, rewrite it.

### 3. Surgical changes

Touch only what you must. Clean up only your own mess.

- Don't "improve" adjacent code, comments or formatting. Don't refactor what isn't broken.
- Match existing style, even if you'd do it differently.
- If you notice unrelated dead code, mention it; don't delete it.
- Remove imports, variables and functions that your own change made unused.

The test: every changed line should trace directly to the request.

### 4. Goal-driven execution

Define success criteria. Loop until verified.

- "Add validation" → write tests for invalid inputs, then make them pass.
- "Fix the bug" → write a test that reproduces it, then make it pass.
- "Refactor X" → tests pass before and after.
- For multi-step tasks, state a brief plan: `1. [step] → verify: [check]`.
