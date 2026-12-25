import importlib.util
import json
from pathlib import Path

from snoutfox.cli import main

ROOT = Path(__file__).resolve().parents[1]
TEL = ROOT / "examples/telemetry"
REAL = TEL / "real"
spec = importlib.util.spec_from_file_location("conv", TEL / "from_telemetry_report.py")
conv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(conv)


def check(results, out, previous=None):
    args = [
        "check",
        "--requirements",
        str(TEL / "requirements.csv"),
        "--results",
        str(results),
        "--junit",
        str(REAL / "junit.xml"),
        "--pack",
        str(ROOT / "src/snoutfox/packs/example-ai-act.toml"),
        "--report-dir",
        str(out),
    ]
    return main(args + (["--previous", str(previous)] if previous else []))


def test_converted_files_match_committed(tmp_path):
    for name in ("clean", "speed-mph"):
        out = conv.convert(REAL / f"telemetry-report-{name}.json", tmp_path / f"{name}.json")
        got, want = (
            json.loads(out.read_text(encoding="utf-8")),
            json.loads((REAL / f"results-{name}.json").read_text(encoding="utf-8")),
        )
        got.pop("generated_at"), want.pop("generated_at")
        assert got == want


def test_clean_run_passes_then_fault_shows_the_regression(tmp_path):
    assert check(REAL / "results-clean.json", tmp_path) == 0
    clean = json.loads((tmp_path / "evidence-2017-11-08_2017-11-14.json").read_text(encoding="utf-8"))
    assert clean["summary"]["fail"] == 0
    code = check(REAL / "results-speed-mph.json", tmp_path, previous=tmp_path / "evidence-2017-11-08_2017-11-14.json")
    assert code == 1
    rep = json.loads((tmp_path / "evidence-2017-11-08_2017-11-14-fault-speed-mph.json").read_text(encoding="utf-8"))
    assert rep["gaps"] == ["REQ-MON-02"]
    assert {"id": "REQ-MON-02"}.items() <= next(c for c in rep["diff"]["changed"]).items()
