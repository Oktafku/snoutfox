# Security policy

Snoutfox is a proof of concept. Reports are still welcome.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting on this repository
(**Security** tab, **Report a vulnerability**), or email info@bugzapper-testing.com. Include what you found, how to
reproduce it, and the version or commit you tested.

## What happens next

- We aim to send an acknowledgement within 5 working days.
- We confirm or reject the finding, agree a fix date with you, and keep you posted.
- Once a fix is released we publish an advisory describing the vulnerability, its impact and the fix, and credit you
  unless you prefer otherwise.

## Supported versions

Fixes go into the next release: a new version on PyPI and a new tag for the GitHub Action
(`Oktafku/snoutfox@<tag>`). Older releases are not patched, so update to the latest.

## Scope

The code in this repository: the `snoutfox` package (CLI, pytest plugin, report writers), the bundled clause packs,
the GitHub Action (`action.yml`) and the CI and release workflows. For bugs in third-party actions and tools that
Snoutfox uses or is built with (for example `actions/upload-artifact` in the Action), please report upstream too.
