"""Find the pieces (requirements, tests, notes) whose wording is closest to a clause. A person decides."""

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


def closest(
    clauses: dict[str, str],
    pieces: Sequence[str],
    loose: Sequence[bool],
    examples: dict[str, list[str]],
    unrelated: Sequence[str],
    embed: Embed,
) -> dict[str, list[tuple[int, float]]]:
    """Per clause, up to LIMIT (index into pieces, similarity), best first.

    A clause is the average of its wording and its examples. A piece is left out where it is closer to the average
    unrelated requirement than to the clause. Loose pieces (test names, notes) are short and many, so they must also
    have the clause among their two closest, and be closer to it than any unrelated example is to any clause."""
    if not pieces:
        return {c: [] for c in clauses}
    centres = np.stack([_centre(embed([text, *examples.get(c, [])])) for c, text in clauses.items()])
    vectors, others = embed(pieces), embed(unrelated)
    scores = vectors @ centres.T
    offered = scores > (vectors @ _centre(others))[:, None]
    second_best = np.sort(scores, axis=1)[:, -2:].min(axis=1, keepdims=True)
    offered &= ~np.asarray(loose)[:, None] | ((scores >= second_best) & (scores > (others @ centres.T).max()))
    return {
        c: [(int(i), float(scores[i, j])) for i in np.argsort(-scores[:, j], kind="stable") if offered[i, j]][:LIMIT]
        for j, c in enumerate(clauses)
    }
