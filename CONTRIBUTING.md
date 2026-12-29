# Contributing to Snoutfox

Snoutfox is maintained by Bug Zapper. Issues and pull requests are welcome. Reviews happen as time
allows, and larger changes are best discussed in an issue first.

## Ground rules

- **Runtime stays standard library only.** A new runtime dependency needs a design-log entry
  (`docs/design-log.md`) before the code. Dev tools (pytest, Ruff) are fine.
- **Clause packs cite the primary source.** Every clause in `src/snoutfox/packs/` quotes or points to the Official Journal text on
  EUR-Lex. Mappings are informative, not legal advice; don't word anything as "compliant" or "certified".
- **Public data only.** No client, employer or personal data in code, examples, issues or commit messages.
- **Docs move with the code.** When behaviour or a format changes, update `docs/design.md` (with its diagrams) and
  `docs/formats.md` in the same pull request. `tests/test_docs.py` catches missing modules and commands, and runs the
  README example.

## Set up

```bash
uv sync
git config commit.template .gitmessage   # optional: commit message template
```

## Before you push

```bash
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

CI runs the same checks, with the tests on Python 3.11 and 3.13 on Linux and on 3.14 on Linux, Windows and macOS. It also
runs the examples in `.github/workflows/ci.yml`. The macOS tests are in `macos.yml` and run on pull requests only: if the
run says that no runner was found, GitHub had no free Mac, and it can be started again.

The tests run every line and every branch of `src/snoutfox/` and of the add-on in `suggest/`, with nothing excluded.
`coverage.yml` fails if a change leaves one out. These commands show which one (for the add-on, run them in `suggest/`):

```bash
uv run coverage run -m pytest -q
uv run coverage combine -q
uv run coverage report
```

Coverage only says that a line ran. To check a new test, put a mistake in that line: the test should fail.

## Branch names

`<type>/<short-topic>`, lower case, words joined by hyphens. Examples: `feat/reqif-import`, `fix/junit-empty-suite`,
`packs/cra-annex-ii`.

| Type | Use it for |
|---|---|
| `feat` | New behaviour in the engine or CLI |
| `fix` | A bug fix |
| `packs` | Clause pack content (new clauses, wording fixes, sources) |
| `docs` | Documentation only |
| `test` | Tests only |
| `ci` | CI and build configuration |
| `chore` | Dependency bumps, tooling, housekeeping |

## Commit messages

Same types as branches. The template in `.gitmessage` shows the layout:

```
<type>: <what changes, imperative, max 72 characters>

Why the change is needed and anything a reviewer can't see in the diff.
Wrap at 72 characters.

Refs: #<issue>
```

Example: `fix: count skipped JUnit tests as no result`.

## Pull requests

- One topic per pull request, based on `main`.
- Fill in the template (`.github/pull_request_template.md`): what changed, why, how you checked it.
- CI must be green. The maintainer squash-merges, so the pull request title becomes the commit subject and follows
  the commit format above.

## Security

Please don't open a public issue for a security problem. Follow [`SECURITY.md`](SECURITY.md): use private
vulnerability reporting or email info@bugzapper-testing.com.

## Licence

Snoutfox is licensed under Apache-2.0 (`LICENSE`, `NOTICE`). Under section 5 of that licence, a contribution you
submit is licensed under the same terms.
