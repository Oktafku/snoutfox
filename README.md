# evidence-engine (working name)

**Proof of concept, private, not for use yet.**

The tool turns a component's written requirements and its test results into dated, requirement-traced evidence. Each
requirement has a metric, a threshold and the reason for that threshold, plus a risk score. The tool shows what passed,
what failed and what has no result yet, ranked by risk, and which regulation or standard clause each item supports.

It is domain-neutral. The first demo uses public vehicle telemetry
([vehicle-telemetry-evidence](https://github.com/Oktafku/vehicle-telemetry-evidence)).

## Status

| Milestone | What | State |
|---|---|---|
| 1 | File formats v0, loaders, `evidence validate`, CI | this PR |
| 2 | Judge results against thresholds, rank gaps by risk, read JUnit XML | next |
| 3 | Report (Markdown + JSON) with provenance, diff between releases | |
| 4 | Check helpers: metric per data slice, robustness, drift | |
| 5 | Clause packs: AI Act, CRA | |
| 6 | Demo, legal review, decision on open source | |

## Try it

```bash
uv sync                 # or: pip install -e . (then install pytest yourself)
uv run pytest -q
uv run evidence validate --requirements examples/telemetry/requirements.csv \
  --results examples/telemetry/results.json --pack packs/example-ai-act.toml
```

Input formats: [`docs/formats.md`](docs/formats.md). Why things are the way they are, with sources:
[`docs/design-log.md`](docs/design-log.md).

Clause mappings are informative, not legal advice.

Maintained by Bug Zapper. MIT licence.
