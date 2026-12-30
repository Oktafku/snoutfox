# Security policy

Reports are welcome, also about older versions.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting on this repository
(**Security** tab, **Report a vulnerability**), or email info@bugzapper-testing.com. Include what you found, how to
reproduce it, and the version or commit you tested.

## What happens next

- We aim to send an acknowledgement within 5 working days.
- We aim to confirm or reject the finding, tell you when we expect a fix if we plan one, and keep you posted.
- When we release a fix, we intend to publish an advisory describing the vulnerability, its impact and the fix, and
  credit you unless you prefer otherwise.

## Supported versions

Fixes go into the next release: a new version on PyPI and a new tag for the GitHub Action
(`Oktafku/snoutfox@<tag>`), which `Oktafku/snoutfox@v1` then runs if it is a 1.x release. Older releases, including 0.x, are not
patched, so update to the latest. We aim to fix security problems, but no support period is promised.

## Scope

The code in this repository: the `snoutfox` package (CLI, pytest plugin, report writers), the bundled clause packs,
the GitHub Action (`action.yml`) and the CI and release workflows. For bugs in third-party actions and tools that
Snoutfox uses or is built with (for example `actions/upload-artifact` in the Action), please report upstream too.
