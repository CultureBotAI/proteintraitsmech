"""Regression cases for the native M5 control-receipt comparator (#1605 and #1606)."""

import json
from pathlib import Path
import subprocess

import pytest

COMPARATOR = Path(__file__).resolve().parents[1] / "scripts/adhoc/compare_plant_registry_controls.jq"
CONTROL = "InterPro:IPR024680"
PETG = "InterPro:IPR036099"


def replay(tmp_path, trait, mismatch):
    rubisco = {"protein_id": "UniProtKB:P10795", "records": [
        {"trait": CONTROL}, {"trait": "InterPro:IPR036385"}]}
    chloroplast = [{"protein_id": f"carrier-{i}", "release_date": "2026-09-02", "records": [{"trait": t}]}
                   for i, t in enumerate((PETG, "InterPro:IPR036062", "InterPro:IPR036863",
                                          "InterPro:IPR037267", "InterPro:IPR037271"))]
    all_rows = []
    for receipt in [rubisco, *chloroplast]:
        for association in receipt["records"]:
            single = {**receipt, "release_date": "2026-09-02", "records": [association]}
            all_rows.append({"trait_id": association["trait"], "status": "already_linked",
                             "protein_id": receipt["protein_id"], "legacy_receipt": single})
    rows = all_rows if trait == "all" else [r for r in all_rows if r["trait_id"] == trait]
    if mismatch == "unknown":
        rows = [{"trait_id": trait, "status": "already_linked"}]
    elif mismatch == "missing":
        del rows[0]["legacy_receipt"]
    elif mismatch == "carrier":
        rows[0]["protein_id"] = "another carrier"
    elif mismatch == "date":
        rows[0]["legacy_receipt"]["release_date"] = "2026-09-03"
    elif mismatch == "extra":
        rows[0]["legacy_receipt"]["unexpected"] = 1
    old1, old2 = tmp_path / "rubisco.json", tmp_path / "chloroplast.json"
    old1.write_text(json.dumps(rubisco))
    old2.write_text(json.dumps(chloroplast))
    return subprocess.run(["jq", "-e", "--slurpfile", "rubisco", str(old1),
                           "--slurpfile", "chloroplast", str(old2), "--arg", "control", trait,
                           "-f", str(COMPARATOR)], input=json.dumps({"rows": rows}),
                          capture_output=True, text=True)


@pytest.mark.parametrize("trait", [CONTROL, PETG, "all"])
def test_original_and_later_receipts(tmp_path, trait):
    result = replay(tmp_path, trait, "")
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(("trait", "mismatch"), [
    ("InterPro:unknown", "unknown"), (PETG, "missing"), (CONTROL, "carrier"),
    (CONTROL, "date"), (CONTROL, "extra"),
])
def test_mismatched_receipts_fail(tmp_path, trait, mismatch):
    assert replay(tmp_path, trait, mismatch).returncode != 0
