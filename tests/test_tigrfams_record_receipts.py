"""Check the preimage and retry behavior for licence-only changes to record pins (#1445)."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import grounding_registry_layout as layout
from adhoc.tigrfams_record_receipts import checked_pin, plan_receipts, sha256


@pytest.fixture
def coverage_case(tmp_path):
    identifier = "NCBIfam:TIGR01060"
    path = "data/traits/function/protein_family/ncbifam/enolase.yaml"
    old = f"identifier: {identifier}\nlicense: US Government public domain\n"
    new = f"identifier: {identifier}\nlicense: CC-BY-SA-4.0\nsource_attribution: TIGRFAMs\n"
    cross = tmp_path / "data/cross_mech"
    cross.mkdir(parents=True)
    inventory = json.dumps({"ptm_examples": [{"trait_id": identifier, "record_path": path}]}) + "\n"
    (cross / "protein_inventory.jsonl").write_text(inventory)
    coverage = {
        "artifact_sha256": {"protein_inventory.jsonl": sha256(inventory)},
        "record_sha256": {path: sha256(old), "other.yaml": "a" * 64},
    }
    manifest = cross / "coverage.json"
    manifest.write_text(json.dumps(coverage))
    bindings = tmp_path / "data/grounding/qualified_record_bindings.jsonl.d"
    bindings.mkdir(parents=True)
    (bindings / "manifest.json").write_text(layout.build_manifest_text({}))
    return path, identifier, old, new, manifest


@pytest.mark.parametrize(("record_installed", "receipt_installed"), [
    (False, False), (True, False), (False, True), (True, True),
], ids=["initial", "records-first", "receipts-first", "complete"])
def test_coverage_can_resume_after_either_interruption(
    tmp_path, coverage_case, record_installed, receipt_installed
):
    path, identifier, old, new, manifest = coverage_case
    expected = json.loads(manifest.read_text())
    expected["record_sha256"][path] = sha256(new)
    if receipt_installed:
        manifest.write_text(json.dumps(expected))
    live = new if record_installed else old
    updates, coverage_count, binding_count = plan_receipts(tmp_path, {path: (identifier, live, old, new)})
    if receipt_installed:
        assert (updates, coverage_count, binding_count) == ({}, 0, 0)
    else:
        assert (coverage_count, binding_count) == (1, 0)
        assert set(updates) == {manifest}
        assert json.loads(updates[manifest]) == expected


@pytest.mark.parametrize(("stored", "live", "original", "corrected"), [
    ("unrelated", "old", "old", "new"),
    ("unrelated", "new", "old", "new"),
    ("new", "unrelated", "old", "new"),
    ("unrelated", "unrelated", "old", "new"),
    ("new", "old with another edit", "old with another edit", "new with another edit"),
])
def test_hash_cannot_rebind_unrelated_content(stored, live, original, corrected):
    with pytest.raises(ValueError, match="stale record_sha256"):
        checked_pin(sha256(stored), live, original, corrected, "record")


def test_receipts_first_retry_still_verifies_the_registry_manifest(tmp_path, coverage_case):
    path, identifier, old, new, manifest = coverage_case
    coverage = json.loads(manifest.read_text())
    coverage["record_sha256"][path] = sha256(new)
    manifest.write_text(json.dumps(coverage))
    (tmp_path / "data/grounding/qualified_record_bindings.jsonl.d/manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="verified sharded registry"):
        plan_receipts(tmp_path, {path: (identifier, old, old, new)})


def test_missing_inventory_pin_is_rejected(tmp_path, coverage_case):
    path, identifier, old, new, manifest = coverage_case
    coverage = json.loads(manifest.read_text())
    del coverage["record_sha256"][path]
    manifest.write_text(json.dumps(coverage))
    with pytest.raises(ValueError, match="published example paths"):
        plan_receipts(tmp_path, {path: (identifier, old, old, new)})
