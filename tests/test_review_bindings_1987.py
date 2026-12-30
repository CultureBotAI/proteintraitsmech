"""#1990, 2026-12-30. Synthetic inspection metadata for the private jq formatter.

The native saver checks physical files. These fixtures isolate the formatter's
checks on the inspection JSON, target positions and declared input digests.
"""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess

import pytest


FORMATTER = Path(__file__).resolve().parents[1] / "scripts/adhoc/review_bindings_1987.jq"
pytestmark = pytest.mark.skipif(not shutil.which("jq"), reason="formatter uses jq")


@pytest.mark.parametrize("change", [
    "none", "wrong_position", "wrong_target", "other_source", "log", "list", "duplicate", "missing",
])
def test_exact_binding(tmp_path, change):
    pins = {
        "pins/inventory.json": "96db100b49893cddddd5f9dce09c12dd2936a7ac23f523d5d6373fa15f422508",
        "pins/priority.json": "eea2227583d5dee62b56d3884c17853d3cd823f9931bbcfb388caeac191d766a",
        "pins/comparison.json": "d77423d5ec7702b206e785c1aff092dc759559e5f94ab33eea00b067c4fa6a70",
        "pins/decisions.json": "062ab713e2c67e1bb8788112fc6b45c9731681fd9efab0a4957fd004297a4562",
        "Pfam-control/strict.tsv": "b184ed5450b968070bb6c75648407e388f41a1eaf7017890723cf560999fc3f7",
        "Pfam-control/grounding.tsv": "c6f7ceeb2c34880abf5c1553bf466322c45f166825d78e91d993b098d37ea2c9",
        "Pfam-control/graphs.log": "51851b62af2cd94e7b71619a7dd54f099611ed942944c3bd3f6b5fea4a3ae5a5",
        "Pfam-control/targets.json": "721fe31fec40d7aff6df7ea911f66f5f8d672f5eabb21e6bae7570cf1cc3af09",
    }
    if change in ("log", "list"):
        name = "graphs.log" if change == "log" else "targets.json"
        pins["Pfam-control/" + name] = "0" * 64
    inputs = [dict(path=".temp/" + k, sha256=v, role="context") for k, v in pins.items()]
    inputs.append(dict(path="one.yaml", sha256="f" * 64, role="target"))
    targets = [dict(path="one.yaml", target_id="example", selector="canonical_examples[0] one plant")]
    original = tmp_path / "positions.json"
    original.write_text(json.dumps(dict(targets=targets)))
    if change == "wrong_position":
        targets[0]["selector"] = "canonical_examples[1] one plant"
    if change == "wrong_target":
        inputs[-1]["path"] = "other.yaml"
    if change == "duplicate":
        inputs.append(deepcopy(inputs[0]))
    if change == "missing":
        inputs.pop()
    source = dict(git_revision="3c17229e591f6ec8beaf43ab8633ade45e6719e7", inputs=inputs)
    payload = dict(status="inspection_only", repository="fixture", source=source, targets=targets)
    result = subprocess.run([
        "jq", "-e", "--arg", "db", "InterPro" if change == "other_source" else "Pfam",
        "--arg", "phase", "control", "--arg", "start", "2026-12-30T00:00:00Z",
        "--arg", "finish", "2026-12-30T00:00:01Z", "--slurpfile", "positions", str(original),
        "-f", str(FORMATTER),
    ], input=json.dumps(payload), text=True, capture_output=True)
    if change == "none":
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["targets"] == targets
    else:
        assert result.returncode and "review inputs changed" in result.stderr
