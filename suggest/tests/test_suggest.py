"""The model is replaced by a word-count embedder, so these tests need no download."""

import csv
import hashlib
import io
import os
import sys
import tarfile
import types

import numpy as np
import pytest
from snoutfox_suggest import cli, model
from snoutfox_suggest.suggest import load_clauses, load_examples, rank

WORDS = ["encrypt", "login", "log", "speed"]


def embed(texts):
    v = np.array([[t.lower().count(w) for w in WORDS] for t in texts], dtype=float) + 1e-3
    return v / np.linalg.norm(v, axis=1, keepdims=True)


CLAUSES = {"x:enc": "encrypt data", "x:auth": "login control"}


def test_best_matching_clause_comes_first():
    [found] = rank(["Encrypt the backup"], CLAUSES, {}, ["speed of the fan"], embed)
    assert found[0][0] == "x:enc"


def test_examples_help_when_the_clause_text_shares_no_words():
    clauses = {"x:enc": "encrypt data", "x:rec": "speed"}
    [found] = rank(["Write a log"], clauses, {"x:rec": ["log", "log it"]}, [], embed)
    assert found[0][0] == "x:rec"


def test_requirement_closer_to_the_unrelated_examples_gets_no_suggestion():
    assert rank(["Speed is 5 m/s"], CLAUSES, {}, ["speed of the fan"], embed) == [[]]


def test_at_most_three_suggestions():
    clauses = {f"x:{i}": "encrypt data" for i in range(5)}
    [found] = rank(["encrypt"], clauses, {}, ["speed"], embed)
    assert len(found) == 3


def test_cra_examples_name_only_clauses_in_the_pack():
    clauses = load_clauses("cra")
    examples, unrelated = load_examples("cra")
    assert set(examples) == set(clauses)
    assert unrelated


def test_cra_covers_annex_i_points_and_not_the_intro_or_annex_vii():
    ids = set(load_clauses("cra"))
    assert len(ids) == 21
    assert "cra:annex1.p1.2" not in ids and "cra:annex7.6" not in ids


@pytest.fixture
def requirements(tmp_path):
    p = tmp_path / "r.csv"
    p.write_text(
        "id,statement,impact,likelihood,change,clauses\n"
        "R1,Encrypt the backup and encrypt the disk,1,1,1,cra:annex1.p1.2e\n"
        "R2,The speed is 5,1,1,1,\n"
    )
    return p


def run(requirements, tmp_path, monkeypatch):
    monkeypatch.setattr(model, "load", lambda directory: embed)
    out = tmp_path / "review.csv"
    code = cli.main(["--requirements", str(requirements), "--out", str(out)])
    return code, out


def test_review_file_leaves_every_decision_to_a_person(requirements, tmp_path, monkeypatch):
    before = requirements.read_bytes()
    code, out = run(requirements, tmp_path, monkeypatch)
    rows = list(csv.DictReader(out.open(encoding="utf-8")))
    assert code == 0
    assert requirements.read_bytes() == before
    assert {r["requirement"] for r in rows} == {"R1", "R2"}
    assert all(r["decision"] == "" for r in rows)
    assert all("A person must accept or reject each one" in r["notice"] for r in rows)
    assert all(r["model_sha256"] == model.SHA256 for r in rows)
    e = next(r for r in rows if r["suggested_clause"] == "cra:annex1.p1.2e")
    assert e["already_mapped"] == "yes" and "confidentiality" in e["clause_text"]


def test_no_suggestion_does_not_read_as_no_clause(requirements, tmp_path, monkeypatch):
    _, out = run(requirements, tmp_path, monkeypatch)
    [r2] = [r for r in csv.DictReader(out.open(encoding="utf-8")) if r["requirement"] == "R2"]
    assert r2["suggested_clause"] == ""
    assert "does not mean that no clause fits" in r2["clause_text"]


def test_existing_review_file_is_not_overwritten(requirements, tmp_path, monkeypatch):
    (tmp_path / "review.csv").write_text("my decisions")
    code, out = run(requirements, tmp_path, monkeypatch)
    assert code == 2 and out.read_text() == "my decisions"


def test_missing_model_is_explained_and_nothing_is_downloaded(requirements, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(model.urllib.request, "urlopen", lambda *a, **k: pytest.fail("network used"))
    args = ["--requirements", str(requirements), "--out", str(tmp_path / "o.csv"), "--model-dir", str(tmp_path / "m")]
    assert cli.main(args) == 2
    assert "--download-model" in capsys.readouterr().err


def archive():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for name in model.FILES:
            t.addfile(tarfile.TarInfo(f"onnx/{name}"), io.BytesIO())
    return buf.getvalue()


def test_download_with_wrong_hash_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(model.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(archive()))
    with pytest.raises(model.ModelError):
        model.download(tmp_path / "m")
    assert not (tmp_path / "m").exists()


def test_download_with_right_hash_is_unpacked(tmp_path, monkeypatch):
    data = archive()
    monkeypatch.setattr(model, "SHA256", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(model.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(data))
    model.download(tmp_path / "m")
    assert {p.name for p in (tmp_path / "m").iterdir()} == set(model.FILES)


def test_runtime_telemetry_is_off_before_the_runtime_is_imported(tmp_path, monkeypatch):
    for name in model.FILES:
        (tmp_path / name).touch()
    seen = []

    class Runtime(types.ModuleType):
        def __getattr__(self, name):
            seen.append(os.environ.get("ORT_DISABLE_TELEMETRY"))
            raise RuntimeError("stop here")

    monkeypatch.delenv("ORT_DISABLE_TELEMETRY", raising=False)
    monkeypatch.setitem(sys.modules, "onnxruntime", Runtime("onnxruntime"))
    monkeypatch.setitem(sys.modules, "tokenizers", types.SimpleNamespace(Tokenizer=FakeTokenizer))
    with pytest.raises(RuntimeError, match="stop here"):
        model.load(tmp_path)
    assert seen == ["1"]


class FakeTokenizer:
    @staticmethod
    def from_file(path):
        return types.SimpleNamespace(enable_truncation=lambda n: None, enable_padding=lambda: None)
