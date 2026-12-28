"""PTM #1955 and #1956, 2026-12-28. Verify the aggregate join with synthetic receipts."""

import json
from pathlib import Path
import shutil
import subprocess

import pytest

FILTER = Path(__file__).resolve().parents[1] / "scripts/adhoc/check_registry_round_20261228.jq"
BASE = "cc1aeae667ecb61096c04082c27e85dffc1f8261"
pytestmark = pytest.mark.skipif(not shutil.which("jq"), reason="jq required for receipt checks")


def receipts():
    gaps = [{"trait_id": f"example:{i}"} for i in range(48094)]
    context = dict(stage="batch", base=BASE, writes=0, promotions=0, rows=[])
    new = dict(stage="batch", writes=0, promotions=0, approvals=0, traits_checked=103, rows=[], skipped=[])
    for i in range(73):
        match = dict(number=1, protein_id=f"test{i}", profile=True, stored=True)
        gaps[i].update(path=str(i), blob=str(i), matches=[match])
        pins = dict(sequence_version=1, sequence_sha256="a" * 64, uniprot_release="2026_03")
        row = dict(trait_id=gaps[i]["trait_id"], blob=str(i), record_path=str(i), protein_id=match["protein_id"],
                   example_number=1, record_sha256="b"*64, reversed_sha256="b"*64, projected_sha256="c"*64,
                   full_byte_reversal=True, qualification="LEGACY_UNVERIFIED", unchanged_siblings=1,
                   coordinate_claims=0, added_fields=pins.copy(), prior={"strict": 0},
                   projected={"strict": 1, "qualified": 0}, taxon_id="test")
        if i < 23:
            context["rows"].append(dict(row, identity=pins, disposition="identity_only", function_verified=False))
        else:
            new["rows"].append(dict(row, **pins, position=i-22))
    for rank in [14, 15]:
        context["rows"].append(dict(trait_id=f"held:{rank}", disposition="outside_stored_cap",
                                    snapshot=dict(issues=["outside_stored_cap"], cap=12, classification_rank=rank)))
    new["skipped"] = [dict(trait_id=f"skip:{i}", position=i) for i in range(51, 104)]
    return dict(inventory_only=True, stage="full", base=BASE, rows=gaps), context, new


@pytest.mark.parametrize("mutation", ["none", "repeat", "position", "hashes", "pin", "cap", "null"])
def test_join(mutation):
    index, context, new = receipts()
    if mutation == "repeat":
        new["skipped"].append(new["skipped"][0])
    elif mutation == "position":
        new["skipped"][0]["position"] = 50
    elif mutation == "hashes":
        for key in ("record_sha256", "reversed_sha256"):
            del new["rows"][0][key]
    elif mutation == "pin":
        context["rows"][0]["added_fields"]["sequence_version"] = 2
    elif mutation == "cap":
        context["rows"][-1]["snapshot"]["classification_rank"] = 12
    elif mutation == "null":
        new["rows"][0]["sequence_sha256"] = new["rows"][0]["added_fields"]["sequence_sha256"] = None
    result = subprocess.run(["jq", "-e", "-s", "-f", str(FILTER)], capture_output=True, text=True,
                            input="\n".join(json.dumps(r) for r in (index, context, new)))
    if mutation == "none":
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout)["identity_previews"] == 73
    else:
        assert result.returncode != 0 and not result.stdout
        assert "wrong scope" in result.stderr or "invalid projection" in result.stderr
