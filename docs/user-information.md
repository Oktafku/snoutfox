# Information for users

What to know before you use Snoutfox, in the order of the user information list in the Cyber Resilience Act (Regulation
(EU) 2024/2847, Annex II). Informative, not legal advice: this is free, open-source software, and it claims no CRA
conformity.

## Who makes it, and how to reach us

Bug Zapper, https://www.bugzapper-testing.com/, info@bugzapper-testing.com. To report a vulnerability, follow
[`SECURITY.md`](../SECURITY.md).

## Which version you have

- Command line: `pip show snoutfox`.
- GitHub Action: the tag or commit after `Oktafku/snoutfox@` in your workflow. With `@v1`, look at the report.
- A report: the version is at the top, next to the date, and under `tool` in the JSON file.

## What it is for

Linking requirements to test results and writing a report that shows which requirements have passing evidence. From version
1.1.0 on, it can also list test results that only look like a pass (`snoutfox scan`) and check a report against its input files
again (`snoutfox recheck`). It is for engineers, on their own computer or in a CI job.

It does not decide whether a product meets a law or is safe. Don't use its result as the only basis for a release or for a
decision about safety or conformity: a person has to read the report first.

What protects you and your data:

- The command line tool opens no network connection and needs no third-party package at run time.
- It keeps no settings and writes only to the report folder and to the comment file, if you ask for them. From version 0.4.2
  on, it stops if the path that you give for one of them goes through a link in the checkout.
- Text from your input files is shown as text in the report, not as markup. GitHub may still turn text such as `#12` or a
  commit hash into a link.
- XML that loads external entities, or whose entities expand to an extreme size, is refused. The size limit comes from
  the XML library in your Python, so keep Python up to date.

## Uses and situations that raise the risk

- **Someone else can change the input files.** Snoutfox believes the test results it is given. Whoever can write the
  JUnit, results or links file can make a requirement pass. The hashes in the report show which file was used, not that it was
  honest. Protect the job that makes these files.
- **A test tool hides that nothing was tested.** Some tools write a test that did not run, or checked nothing, like a pass.
  Snoutfox recognises the cases listed in [`formats.md`](formats.md#passed-failed-not-run), which also names the ones it can't see.
  So if `snoutfox scan` finds nothing, that doesn't mean that every test checked something.
- **Old test results are still in the folder.** Snoutfox can't tell them from new ones. Empty the folder before each test run.
- **You run Snoutfox on a branch of someone you don't trust.** The branch can bring links. If an input file is one, text from
  the file behind it can end up in the report or the log. So read the report before you share it, and in CI, run this job
  without secrets. Up to version 0.4.1, a link could also take the report or the comment file to another place. It could
  overwrite a file there, and in a script or a start file, text from the branch could run as a command. So update, or keep both
  outside the checkout. From version 0.4.2 on, Snoutfox replaces such a link or stops, and from 1.0.0 on also if a link of
  your own leads to one. But it doesn't notice if the current folder itself lies behind one. So start it in the main folder of
  the checkout. From version 1.1.0 on, the Action uploads only what Snoutfox says it wrote, and nothing after an error.
- **Someone can change the report afterwards.** The report has no signature. If that matters to you, keep it where
  changes are recorded, or keep its hash somewhere else. `snoutfox recheck` shows whether the report still fits its input files,
  but someone can change both together.
- **You print a report file in a job log or a terminal.** It shows text from the input files as written, so Azure Pipelines
  or TeamCity can read some of it as a command. Open the file instead, or keep it as an artifact.
- **Your requirements are confidential.** The report holds their full text, unencrypted, the names of the linked tests and of
  failed tests without a requirement, the `status` or `result` word of a test that counts as failed or not run, the `source`
  text of each measured value, the path of every input file (for a folder or a pattern, of each file found in it), the release
  name and the commit. Test names can contain test data: pytest, for example, puts parameter values in them. The Action puts the
  report on GitHub (next section).
- **The Action runs on pull requests from forks.** Use the `pull_request` trigger, not `pull_request_target`, so that code
  from a fork runs without write access and without your secrets. In a private repository, check that the
  settings for pull requests from forks don't give them either.
- **Very large inputs.** There is no size limit, and the time grows with requirements times tests. In one run
  with version 0.3.1, 2,000 requirements and 20,000 tests took about 5 seconds.

## What the Action puts on GitHub

Everyone who can read the repository can see these. In a public repository, that is everyone.

| What | Where | How to turn it off |
|---|---|---|
| The Markdown report | Job summary | Can't be turned off; run the command line tool in a step of your own instead |
| The report as JSON, Markdown and HTML, with the pack `cra` also the page by points of Annex I (up to version 0.4.1, everything in the report folder) | Artifact `snoutfox-evidence` | `artifact-name: ""`, which also ends the comparison on pull requests |
| The number of open gaps, the names of failed tests without a requirement, what changed in requirements and results, with old and new text, and the release and commit of the earlier report | One comment on the pull request | `pr-diff: "false"` |
| Gaps, test names (failed, not run, passed with a note, or the first one if none is linked), the `status` or `result` word of a test that counts as failed or not run, IDs of changed requirements and of those that a test name can't tell apart, and messages about invalid input, which can quote file paths, test names and values from your files | Job log | Can't be turned off |

It needs `contents: read`, `actions: read` to find the earlier report, and `pull-requests: write` for the comment. Leave out
the last two if you don't want the comparison.

## Support and updates

No support period is promised. We aim to fix security problems and wrong passes that can be seen from the test results, and
to keep the command line options, the exit codes and the Action's inputs working as in 1.0. Fixes go into the next release;
older releases are not patched. What stays the same in the file formats is in [formats.md](formats.md#what-stays-the-same).

Snoutfox comes without warranty, and liability is limited as far as the law allows: sections 7 and 8 of the
[licence](../LICENSE) say how, and nothing on this page changes them. The code is open source, so you can
keep using and changing it whatever happens.

The command line tool doesn't update itself or tell you about new versions. The Action does update itself if your workflow
says `Oktafku/snoutfox@v1`: each run then uses the latest 1.x release. To turn that off, put the full commit hash of a release
in place of `v1`. Otherwise a stricter release can turn a green check red without a change on your side.

To hear about updates, choose **Watch**, **Custom** on the GitHub repository and tick releases and security alerts. GitHub
then notifies you. From 0.2.1 on, the release notes say whether a release fixes a security problem. When we publish a
[security advisory](https://github.com/Oktafku/snoutfox/security/advisories), it describes the problem and the fix.

To update:

- Command line: `pip install --upgrade snoutfox`.
- Action: with `@v1` there is nothing to do for a 1.x release. Otherwise change the version after `Oktafku/snoutfox@`. A tag
  can be moved, so use the full commit hash of the release if you want to be sure that the code stays the same.

## Setting it up safely

- Install it from PyPI, in a virtual environment. To use the pytest marker, install it in the one your tests run in; pytest
  then loads the plugin by itself.
- In a workflow, start from the example in the [README](../README.md#in-ci-github-actions) and give the job only the
  permissions listed above.
- To notice a loosened requirement, turn on `fail-on-requirement-change` and require a review of the requirements
  file and the links file.

## Changes that affect the security of your data

- Turning on the pull request comment or the artifact in a public repository publishes that content.
- Making a private repository public also shows its old job summaries, artifacts and comments, unless they have expired or
  you deleted them.
- The pytest plugin runs inside your test process, with the same rights as your tests.

## Removing it and your data

- Command line: `pip uninstall snoutfox`, then delete the report folders. It keeps no settings and no other files.
- Action: remove the step from the workflow. Then delete the workflow runs, which removes their summaries, logs and
  artifacts, and delete the comments on pull requests. Otherwise artifacts and logs stay until GitHub's retention time ends
  (90 days by default), and comments stay for good. GitHub may already
  have sent a comment by email; deleting it doesn't recall that.

## If you build it into something else

The report's JSON format is in [`formats.md`](formats.md), with what stays the same between versions.
Act on the exit code: 0 means no gaps, 1 at least one gap (or a changed or removed requirement, if you use
`--fail-on-requirement-change`), 2 invalid input. Treat 2 as a failure, never as a pass. For `snoutfox scan`, 1 means that it
lists a test that only looks like a pass, and for `snoutfox recheck`, that the report and the files don't fit together.

## What it is built from

The package has no runtime dependencies except Python itself, which you keep up to date. Each release from 0.2.0 carries a
component list (SBOM, CycloneDX JSON) on the [releases page](https://github.com/Oktafku/snoutfox/releases).

The Action runs that code from its own folder. It also uses `bash`, Python and GitHub's `gh` from the runner, and
`actions/upload-artifact`, fixed to a commit. Up to version 0.4.0 it also downloaded a build tool, `hatchling`, and what that
needs from PyPI on every run, and only `hatchling` itself was fixed to one version.
