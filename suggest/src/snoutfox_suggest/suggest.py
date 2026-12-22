"""Rank clauses by how close their wording is to a requirement. Suggestions only: a person decides."""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from snoutfox.formats import load_pack, resolve_pack

Embed = Callable[[Sequence[str]], np.ndarray]  # one unit-length row per text
LIMIT = 3


def load_examples(pack: str) -> tuple[dict[str, list[str]], list[str]]:
    data = tomllib.loads((Path(__file__).parent / f"examples-{pack}.toml").read_text(encoding="utf-8"))
    return {f"{data['pack']}:{c}": texts for c, texts in data["clauses"].items()}, data["unrelated"]


def load_clauses(pack: str) -> dict[str, str]:
    """Clause ID to wording, for the clauses that have examples."""
    path, _ = resolve_pack(pack)
    prefix = load_pack(path).id
    texts = {f"{prefix}:{c['id']}": c["text"] for c in tomllib.loads(path.read_text(encoding="utf-8"))["clauses"]}
    examples, _ = load_examples(pack)
    return {c: t for c, t in texts.items() if c in examples}


def _centre(vectors: np.ndarray) -> np.ndarray:
    mean = vectors.mean(axis=0)
    return mean / np.linalg.norm(mean)


def rank(
    statements: Sequence[str],
    clauses: dict[str, str],
    examples: dict[str, list[str]],
    unrelated: Sequence[str],
    embed: Embed,
) -> list[list[tuple[str, float]]]:
    """Per statement, up to LIMIT (clause ID, similarity), best first.

    A clause is the average of its wording and its examples. Clauses that are no closer to the statement than the
    average unrelated requirement are left out."""
    ids = list(clauses)
    centres = np.stack([_centre(embed([clauses[c], *examples.get(c, [])])) for c in ids])
    vectors = embed(statements)
    scores = vectors @ centres.T
    floor = vectors @ _centre(embed(unrelated)) if unrelated else np.full(len(vectors), -1.0)
    return [
        [(ids[j], float(row[j])) for j in np.argsort(-row, kind="stable")[:LIMIT] if row[j] > low]
        for row, low in zip(scores, floor)
    ]
