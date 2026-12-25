"""Write a results file (evidence-results/1) from evaluation code."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

from .formats import RESULTS_SCHEMA


class ResultsWriter:
    """Collect measured values for one run, then write them for `snoutfox check --results`.

    >>> w = ResultsWriter(release="1.4.0", commit="9e6b0f6")
    >>> w.add("REQ-ML-01", "mae_holdout", 4.5, source="eval/holdout.py")
    >>> w.write("results.json")  # doctest: +SKIP
    """

    def __init__(self, release: str, commit: str | None = None):
        self.release, self.commit, self.results = release, commit, []

    def add(self, requirement: str, metric: str, value: float, source: str | None = None) -> None:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{requirement}: value must be a finite number, got {value!r}")
        item = {"requirement": requirement, "metric": metric, "value": float(value)}
        if source:
            item["source"] = source
        self.results.append(item)

    def write(self, path: str | Path) -> Path:
        path = Path(path)
        path.write_text(
            json.dumps(
                {
                    "schema": RESULTS_SCHEMA,
                    "release": self.release,
                    "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "commit": self.commit,
                    "results": self.results,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        return path
