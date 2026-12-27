"""Small metric helpers for ML components. Standard library only; plain sequences in, one number out.

Each helper returns a value the engine can judge against a requirement's threshold. They don't decide pass or fail.
"""

from __future__ import annotations

import bisect
import math
from collections import Counter
from collections.abc import Callable, Hashable, Sequence

Metric = Callable[[Sequence, Sequence], float]
_EMPTY_BIN_FLOOR = 1e-4


def mae(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Mean absolute error."""
    _same_length(y_true, y_pred)
    return sum(abs(t - p) for t, p in zip(y_true, y_pred)) / len(y_true)


def accuracy(y_true: Sequence, y_pred: Sequence) -> float:
    """Share of exact matches."""
    _same_length(y_true, y_pred)
    return sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true)


def per_slice(y_true: Sequence, y_pred: Sequence, slices: Sequence[Hashable], metric: Metric) -> dict[Hashable, float]:
    """The metric computed separately for each slice label (e.g. vehicle type, weather, sensor model)."""
    _same_length(y_true, y_pred, slices)
    groups: dict[Hashable, tuple[list, list]] = {}
    for t, p, s in zip(y_true, y_pred, slices):
        groups.setdefault(s, ([], []))
        groups[s][0].append(t)
        groups[s][1].append(p)
    return {s: metric(t, p) for s, (t, p) in groups.items()}


def worst_slice(
    y_true: Sequence, y_pred: Sequence, slices: Sequence[Hashable], metric: Metric, higher_is_better: bool
) -> tuple[Hashable, float]:
    """The slice with the worst metric value, and that value. An average can hide one bad slice; this can't.

    A slice whose metric is NaN counts as the worst one."""
    values = per_slice(y_true, y_pred, slices, metric)
    pick, worst = (min, -math.inf) if higher_is_better else (max, math.inf)
    label = pick(values, key=lambda s: worst if math.isnan(values[s]) else values[s])
    return label, values[label]


def robustness_drop(
    predict: Callable[[Sequence], Sequence],
    inputs: Sequence,
    y_true: Sequence,
    perturb: Callable[[object], object],
    metric: Metric,
    higher_is_better: bool,
) -> float:
    """How much the metric gets worse when each input is perturbed (noise, offset, dropped signal...).

    Positive means worse. The perturbation is declared by the caller, so the requirement can name it.
    """
    clean = metric(y_true, predict(inputs))
    perturbed = metric(y_true, predict([perturb(x) for x in inputs]))
    return clean - perturbed if higher_is_better else perturbed - clean


def psi(reference: Sequence[float], current: Sequence[float], bins: int = 10) -> float:
    """Population Stability Index of `current` against `reference`.

    Bin edges are reference quantiles, so each reference bin holds about the same share. A value that is more than one
    of the edges (a constant, or a fault flag that is mostly off) gets a bin of its own. The bins that this leaves with
    less than half of the usual share, and too few rows to compare, are counted together. Empty bins get a small floor
    so the log stays finite. 0 means the same distribution. With few rows per window (around 100 with 10 bins) sampling
    noise alone can push PSI past common thresholds such as 0.2.
    """
    if not reference or not current:
        raise ValueError("reference and current must not be empty")
    ref = sorted(reference)
    cuts = Counter(ref[k] for k in {min(len(ref) - 1, int(len(ref) * i / bins)) for i in range(1, bins)})
    edges = sorted(cuts)

    def rows_per_bin(values: Sequence[float]) -> Counter:
        return Counter((v,) if cuts[v] > 1 else bisect.bisect_right(edges, v) for v in values)

    before, after = rows_per_bin(reference), rows_per_bin(current)
    n, m = len(reference), len(current)
    # Too few: under five rows expected in the shorter window, the usual rule for a chi-squared test
    rare = {b for b in before | after if before[b] * 2 * bins < n and before[b] * min(n, m) < 5 * n}
    for rows in (before, after):
        rows["rare"] = sum(rows.pop(b, 0) for b in rare)
    shares = ((max(before[b] / n, _EMPTY_BIN_FLOOR), max(after[b] / m, _EMPTY_BIN_FLOOR)) for b in before | after)
    return math.fsum((c - r) * math.log(c / r) for r, c in shares)


def _same_length(*seqs: Sequence) -> None:
    lengths = {len(s) for s in seqs}
    if len(lengths) != 1 or 0 in lengths:
        raise ValueError(f"inputs must be non-empty and the same length, got {sorted(lengths)}")
