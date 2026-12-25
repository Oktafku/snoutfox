# With an AI coding agent

[`skills/snoutfox/`](../skills/snoutfox/SKILL.md) is a skill in the open
[Agent Skills](https://github.com/agentskills/agentskills) format. It tells an agent how to link tests to requirements, read
the gaps and stop when a requirement looks wrong, instead of editing it. Copy the folder to where your agent looks for
skills, for example `.agents/skills/` or `.claude/skills/`. It needs version 0.2.0 or newer.

If your agent doesn't read skills, put this in `AGENTS.md`:

```markdown
## Requirements and evidence
- Requirements are in `requirements.csv`. Never edit, reword or delete one to make a check pass. If one looks wrong, stop and ask.
- Link each test to the requirement it verifies: `@pytest.mark.req("REQ-1")`, or the ID in the test name.
- If closing a gap needs a new message format, file format, interface or dependency, ask before you build it.
- Before you finish: `pytest --junitxml=junit.xml; snoutfox check --requirements requirements.csv --junit junit.xml`.
  Exit 1 lists the open gaps and the failed tests. Report any you did not close.
```

These are instructions, and an agent can misread or ignore them. To see whether a requirement was changed, use the pull
request comment ([when the requirements change too](github-action.md#when-the-requirements-change-too)).
