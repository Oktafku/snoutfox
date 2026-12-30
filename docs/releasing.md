# Releasing

For the maintainer. A release is one version tag: it publishes the package to PyPI, creates the GitHub release with
the built files and makes the GitHub Action usable as `Oktafku/snoutfox@<tag>` and `Oktafku/snoutfox@v1`. The workflow is
`.github/workflows/release.yml`; it uses PyPI trusted publishing, so no API token is stored anywhere.

## One-time setup

1. **PyPI account.** Sign in at pypi.org (or create the account) and turn on two-factor authentication.
2. **Pending publisher.** PyPI → Your account → Publishing → "Add a new pending publisher" → GitHub, with:
   - PyPI project name: `snoutfox`
   - Owner: `Oktafku`
   - Repository name: `snoutfox`
   - Workflow name: `release.yml`
   - Environment name: `pypi`

   The project is created on PyPI by the first successful upload. A pending publisher does not reserve the name, so
   do the first release soon after.
3. **GitHub environment.** Repository → Settings → Environments → New environment `pypi`. Optional but recommended:
   add yourself as a required reviewer, so every upload waits for your click, and limit deployment to tags `v*`.
4. **Branch `v1`.** Workflows with `Oktafku/snoutfox@v1` run what is on it. Create it at the latest 1.x release: open the tag on
   GitHub, type `v1` into the list of branches and choose "Create branch". Then add a branch rule for it that blocks force
   pushes and deletion. Version 2.0 needs a branch `v2` in the same way, before the release.

## Each release

1. Set `version` in `pyproject.toml` (e.g. `0.1.1`), run `uv lock` here and in `suggest/`, and merge that through a pull request.
   Look at its macOS run too: it is not a required check, because GitHub often has no free Mac. Start it again if it got none.
2. Check on GitHub that this pull request is merged: a tag made before it doesn't match the version, so nothing reaches PyPI,
   and the tag can't be moved. Then tag the merge commit on `main` and push the tag:

   ```bash
   git switch main && git pull
   git tag -a v0.1.0 -m "Snoutfox 0.1.0"
   git push origin v0.1.0
   ```

3. The `release` workflow checks that the tag equals `v` + the version, runs the tests, builds, checks that the
   installed wheel runs with its bundled packs, makes the component list (SBOM, CycloneDX JSON), then (after your approval, if you set a reviewer) uploads to PyPI and
   creates the GitHub release with generated notes, the built files and the component list. Last, it moves `v1` to the release.
   That only works forward: if the tag is not based on the release before it, the step fails and `v1` stays where it is.
4. Check: `pip install snoutfox==0.1.0` in a fresh environment, then `snoutfox validate --requirements <file> --pack cra`.
   Also check that the branch `v1` is at the release.
5. Edit the release notes: start with "Security update: yes" (with the severity) or "Security update: no", because
   [`user-information.md`](user-information.md) tells users to look there. If yes, publish a
   [security advisory](https://github.com/Oktafku/snoutfox/security/advisories/new) once the release is out.

You can also create the tag from the GitHub web page (Releases → Draft a new release → new tag on publish, target
`main`). The workflow then adds the built files to that release instead of creating one.

The workflows use other people's actions by commit, with the version in a comment, `hatchling` by exact version, and in the
release job also `uv` by exact version. That job doesn't use the cache that other jobs can write to.
Nothing updates these by itself: before a release, look for newer versions, change the commit and the comment together, and
let CI run. CI also runs every Monday and checks the locked packages and `hatchling` for known vulnerabilities. GitHub
pauses scheduled runs in a public repository after 60 days without activity, so check the Actions tab after a quiet period.

A published version can't be replaced on PyPI. If something is wrong, fix it and release the next patch version.

A verdict that gets stricter needs a line in the release notes, because it can turn a green check red. With `@v1` that
happens without a change in the user's workflow.

## GitHub Marketplace

The listing comes from this repository: `action.yml` at the root gives the name and description, `README.md` the page.
The name has to stay unique on the Marketplace, and changing it changes the listing.

1. Open `action.yml` on GitHub and use **Draft a release** in the banner, or edit a release that is already out.
2. Tick **Publish this Action to the GitHub Marketplace**. The first time, accept the Marketplace Developer Agreement
   from the link next to it. Publishing needs two-factor authentication.
3. Categories: **Testing** first, **Continuous integration** second.
4. Tick it again for every later release that should show on the listing.

To take the listing down, untick the box on each release that has it.
