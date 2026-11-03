"""Build the web app's comparison fixture from one Stage 0 run.

Usage, from the repository root (after `python -m simulation.stage0`):
    python apps/web/scripts/make_stage0_fixture.py runs/stage0/<run_id>

Copies the numbers as they are; nothing is rounded, filled in or invented.
The shape is a web-side draft until the comparison contract (issue #6) is agreed.
"""

import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "public" / "fixtures" / "stage0-two-routes.json"


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main(run_dir: Path) -> None:
    manifest = read(run_dir / "manifest.json")
    comparison = read(run_dir / "comparison.json")
    scenarios = []
    for spec in manifest["parameters"]["scenarios"]:
        result = read(run_dir / spec["key"] / "result.json")
        scenarios.append({
            "key": result["scenario"],
            "label": result["label"],
            "closed_edges": result["closed_edges"],
            "quality": result["quality"],
            "teleports": result["teleports"],
            "metrics": result["metrics"],
        })

    fixture = {
        "draft": "web-side draft until the comparison contract (#6) is agreed",
        "data_level": manifest["data_level"],
        "network": "two-routes: synthetic test network, not Burgas",
        "source": {
            "run_id": manifest["run_id"],
            "created_at": manifest["created_at"],
            "engine_version": manifest["engine_version"],
            "application_revision": manifest["application_revision"],
        },
        "scenarios": scenarios,
        "comparisons": [{
            "base": comparison["base"],
            "variant": comparison["variant"],
            "groups": comparison["groups"],
        }],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(fixture, indent=2, ensure_ascii=False) + "\n"
    OUT.write_text(text, encoding="utf-8", newline="\n")  # same bytes on Windows and Linux
    # Relative path: a Windows console may not be able to print a Cyrillic folder name.
    print(f"wrote apps/web/public/fixtures/{OUT.name}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
