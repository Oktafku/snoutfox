"""Worked example: evaluate a toy estimator with the check helpers and write results.json.

Synthetic data with a fixed seed, so the numbers are reproducible. Not a real component.
Run:  uv run python examples/ml-component/evaluate.py
Then: uv run evidence check --requirements examples/ml-component/requirements.csv \
        --results examples/ml-component/results.json --pack packs/example-ai-act.toml
"""

import random
from pathlib import Path

from evidence_engine.checks import mae, psi, robustness_drop, worst_slice
from evidence_engine.results import ResultsWriter

rng = random.Random(7)


def truth(xs):
    return [2 * x + 1 for x in xs]


def predict(xs):
    """Toy estimator: 0.9 units off for low readings (the 'cold' condition), exact elsewhere."""
    return [2 * x + 1 + (0.9 if x < 2 else 0.0) for x in xs]


def condition(x):
    return "cold" if x < 2 else "warm"


train = [rng.uniform(0, 10) for _ in range(2000)]
holdout = [rng.uniform(0, 10) for _ in range(500)]
field = [rng.uniform(2, 12) for _ in range(500)]  # a new site: readings sit 2 units higher
y = truth(holdout)

w = ResultsWriter(release="example-0.1.0")
src = "examples/ml-component/evaluate.py"
w.add("EST-01", "mae_holdout", mae(y, predict(holdout)), source=src)
label, value = worst_slice(y, predict(holdout), [condition(x) for x in holdout], mae, higher_is_better=False)
w.add("EST-02", "mae_worst_slice", value, source=f"{src} (worst slice: {label})")
w.add("EST-03", "mae_drop_gain_5pct",
      robustness_drop(predict, holdout, y, lambda x: x * 1.05, mae, higher_is_better=False), source=src)
w.add("EST-04", "input_psi", psi(train, field), source=src)
print(f"wrote {w.write(Path(__file__).parent / 'results.json')}")
