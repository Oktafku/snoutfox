"""The text-embedding model all-MiniLM-L6-v2, run with numpy only. This module reads two local files and has no
network code: the user puts the files in place, and their SHA-256 is checked on every load.

A user can name an embedding function of their own instead (`load_own`)."""

from __future__ import annotations

import hashlib
import importlib
import json
import math
import sys
import unicodedata
from pathlib import Path

import numpy as np

REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
SOURCE = f"https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/resolve/{REVISION}/"
FILES = {
    "model.safetensors": "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db",
    "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3",
}
SHA256 = FILES["model.safetensors"]
DEFAULT_DIR = Path.home() / ".cache" / "snoutfox-suggest" / REVISION[:12]
LAYERS, HEADS, MAX_TOKENS = 6, 12, 256


class ModelError(RuntimeError):
    pass


def read_checked(directory: Path) -> dict[str, bytes]:
    data = {}
    for name, expected in FILES.items():
        if not (directory / name).is_file():
            urls = "\n".join(f"  {SOURCE}{f}" for f in FILES)
            raise ModelError(f"no {name} in {directory}. Download these files yourself and copy them there:\n{urls}")
        data[name] = (directory / name).read_bytes()
        if hashlib.sha256(data[name]).hexdigest() != expected:
            raise ModelError(f"{directory / name} is not the expected file (SHA-256 differs)")
    return data


def read_tensors(data: bytes) -> dict[str, np.ndarray]:
    """safetensors: 8-byte header length, JSON header, raw little-endian values."""
    start = 8 + int.from_bytes(data[:8], "little")
    header = json.loads(data[8:start])
    return {
        name: np.frombuffer(data[start + t["data_offsets"][0] : start + t["data_offsets"][1]], "<f4").reshape(
            t["shape"]
        )
        for name, t in header.items()
        if name != "__metadata__" and t["dtype"] == "F32"
    }


def words(text: str) -> list[str]:
    """BERT's uncased word split: lower case, no accents, every punctuation mark on its own."""
    out = []
    for char in unicodedata.normalize("NFD", "".join(c.lower() for c in text)):
        kind = unicodedata.category(char)
        if char.isspace():
            out.append(" ")
        elif kind[0] == "P" or (char.isascii() and not char.isalnum() and char.isprintable()) or _is_cjk(char):
            out.append(f" {char} ")
        elif kind != "Mn" and kind[0] != "C" and char != "\ufffd":
            out.append(char)
    return "".join(out).split()


def _is_cjk(char: str) -> bool:
    return "\u3400" <= char <= "\u4dbf" or "\u4e00" <= char <= "\u9fff" or "\uf900" <= char <= "\ufaff"


def token_ids(text: str, vocab: dict[str, int]) -> list[int]:
    """WordPiece: the longest known piece first; a word with an unknown piece becomes [UNK]."""
    ids = []
    for word in words(text):
        pieces, start = [], 0
        while start < len(word) and len(word) <= 100:
            for end in range(len(word), start, -1):
                piece = ("##" if start else "") + word[start:end]
                if piece in vocab:
                    break
            else:
                break
            pieces.append(vocab[piece])
            start = end
        ids += pieces if start == len(word) else [vocab["[UNK]"]]
    return [vocab["[CLS]"], *ids[: MAX_TOKENS - 2], vocab["[SEP]"]]


def _gelu(x: np.ndarray) -> np.ndarray:
    # x * normal CDF, with erf from Abramowitz and Stegun 7.1.26 (error below 1.5e-7)
    z = np.abs(x) / math.sqrt(2)
    t = 1 / (1 + 0.3275911 * z)
    poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))))
    return x * 0.5 * (1 + np.sign(x) * (1 - poly * np.exp(-z * z)))


def _encode(ids: list[int], w: dict[str, np.ndarray]) -> np.ndarray:
    """One BERT forward pass; the mean of the last layer, scaled to unit length."""

    def dense(x, name):
        return x @ w[f"{name}.weight"].T + w[f"{name}.bias"]

    def norm(x, name):
        centred = x - x.mean(axis=-1, keepdims=True)
        scale = np.sqrt((centred**2).mean(axis=-1, keepdims=True) + 1e-12)
        return centred / scale * w[f"{name}.weight"] + w[f"{name}.bias"]

    def heads(x):
        return x.reshape(len(ids), HEADS, -1).transpose(1, 0, 2)

    e = "embeddings"
    x = w[f"{e}.word_embeddings.weight"][ids] + w[f"{e}.position_embeddings.weight"][: len(ids)]
    x = norm(x + w[f"{e}.token_type_embeddings.weight"][0], f"{e}.LayerNorm")
    for n in range(LAYERS):
        layer = f"encoder.layer.{n}"
        q, k, v = (heads(dense(x, f"{layer}.attention.self.{part}")) for part in ("query", "key", "value"))
        scores = q @ k.transpose(0, 2, 1) / math.sqrt(q.shape[-1])
        scores = np.exp(scores - scores.max(axis=-1, keepdims=True))
        mixed = (scores / scores.sum(axis=-1, keepdims=True) @ v).transpose(1, 0, 2).reshape(x.shape)
        x = norm(x + dense(mixed, f"{layer}.attention.output.dense"), f"{layer}.attention.output.LayerNorm")
        inner = _gelu(dense(x, f"{layer}.intermediate.dense"))
        x = norm(x + dense(inner, f"{layer}.output.dense"), f"{layer}.output.LayerNorm")
    mean = x.mean(axis=0)
    return mean / np.linalg.norm(mean)


def load(directory: Path):
    """Return embed(texts) -> one unit-length row per text."""
    data = read_checked(directory)
    weights = read_tensors(data["model.safetensors"])
    vocab = {token: i for i, token in enumerate(data["vocab.txt"].decode("utf-8").splitlines())}
    return lambda texts: np.stack([_encode(token_ids(t, vocab), weights) for t in texts])


def load_own(spec: str):
    """The user's function, as `module:function`: takes a list of texts, returns one list of numbers per text."""
    module, _, function = spec.partition(":")
    if not module or not function:
        raise ModelError(f"--embedder must be module:function, got {spec!r}")
    sys.path.insert(0, str(Path.cwd()))
    try:
        own = getattr(importlib.import_module(module), function)
    except (ImportError, AttributeError) as e:
        raise ModelError(f"cannot load {spec}: {e}") from e

    def embed(texts):
        returned = own(list(texts))
        try:
            rows = np.asarray(returned, dtype=float)
        except ValueError:
            rows = np.empty(0)
        if rows.ndim != 2 or len(rows) != len(texts):
            raise ModelError(f"{spec} must return one row per text, all of the same length")
        lengths = np.linalg.norm(rows, axis=1, keepdims=True)
        if not np.isfinite(lengths).all() or not lengths.all():
            raise ModelError(f"{spec} returned a row that is not finite or is all zero")
        return rows / lengths

    return embed
