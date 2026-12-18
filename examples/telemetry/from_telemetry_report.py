"""Convert a vehicle-telemetry-evidence report (JSON) into a results file for `snoutfox check`.

The telemetry repo measures each requirement on real VED data; this keeps its measured values, commit and data
window, and leaves the judging to the engine.
Usage: python examples/telemetry/from_telemetry_report.py REPORT.json OUT.json
"""

import json
import sys
from pathlib import Path

from snoutfox.results import ResultsWriter


def convert(report_path: Path, out_path: Path) -> Path:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    ctx = report["context"]
    release = ctx["current_window"].replace(" to ", "_")
    if ctx.get("fault"):
        release += f"-fault-{ctx['fault']}"
    writer = ResultsWriter(release=release, commit=ctx.get("commit"))
    for r in report["results"]:
        req = r["requirement"]
        writer.add(
            req["id"],
            req["metric"],
            r["measured"],
            source=f"vehicle-telemetry-evidence {ctx.get('commit')}: {r['detail']}",
        )
    return writer.write(out_path)


if __name__ == "__main__":
    print(f"wrote {convert(Path(sys.argv[1]), Path(sys.argv[2]))}")
