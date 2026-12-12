"""Check the preimage and retry behavior for licence-only changes to record pins (#1445)."""

import json
import sys
from pathlib import Path

import pytest
from test_validate_uniprot_grounding import qualified_binding_fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import grounding_registry_layout as layout
import repair_tigrfams_attribution as repair
from adhoc.tigrfams_record_receipts import (
    binding_preimage, checked_pin, plan_receipts, preserve_binding_preimage, sha256,
    verify_partial_install,
)


def write_coverage_case(tmp_path, path, identifier, pinned_text):
    cross = tmp_path / "data/cross_mech"
    cross.mkdir(parents=True)
    inventory = json.dumps({"ptm_examples": [{"trait_id": identifier, "record_path": path}]}) + "\n"
    (cross / "protein_inventory.jsonl").write_text(inventory)
    coverage = {
        "artifact_sha256": {"protein_inventory.jsonl": sha256(inventory)},
        "record_sha256": {path: sha256(pinned_text), "other.yaml": "a" * 64},
    }
    manifest = cross / "coverage.json"
    manifest.write_text(json.dumps(coverage))
    bindings = tmp_path / "data/grounding/qualified_record_bindings.jsonl.d"
    bindings.mkdir(parents=True)
    (bindings / "manifest.json").write_text(layout.build_manifest_text({}))
    return manifest


@pytest.fixture
def coverage_case(tmp_path):
    identifier = "NCBIfam:TIGR01060"
    path = "data/traits/function/protein_family/ncbifam/enolase.yaml"
    old = f"identifier: {identifier}\nlicense: US Government public domain\n"
    new = f"identifier: {identifier}\nlicense: CC-BY-SA-4.0\nsource_attribution: TIGRFAMs\n"
    manifest = write_coverage_case(tmp_path, path, identifier, old)
    return path, identifier, old, new, manifest


@pytest.mark.parametrize(("live_state", "receipt_state", "accepted"), [
    ("cc0", "cc0", True),
    ("corrected", "cc0", True),
    ("corrected", "blanket", True),
    ("cc0", "corrected", True),
    ("cc0", "blanket", False),
    ("blanket", "cc0", False),
    ("corrected", "other", False),
])
def test_pfam_credit_only_repair_uses_exact_receipt_preimages(
    tmp_path, monkeypatch, live_state, receipt_state, accepted,
):
    identifier = "NCBIfam:NF023289"
    path = "data/traits/sequence/domain/ncbifam/curated.yaml"
    target = tmp_path / path
    target.parent.mkdir(parents=True)
    prior = (
        f"identifier: {identifier}\nlabel: Curated family label\ndefinition: Curated definition.\n"
        "trait_axis: SEQUENCE\ntrait_category: SEQ_DOMAIN\nterm_kind: CLASS\nmapping_status: SEEDED\n"
        "license: CC0-1.0\n# Preserve the exact curator note and evidence.\n"
        "evidence:\n- reference: DOI:10.1093/nar/27.23.4598\n"
    )
    table = tmp_path / "pgap.tsv"
    table.write_text("#ncbi_accession\tsource\tsource_identifier\nNF023289.7\tEBI-EMBL\tPF11861.14\n")
    monkeypatch.setattr(repair, "ROOT", tmp_path)
    monkeypatch.setattr(repair, "SNAPSHOT_SHA256", sha256(table.read_text()))
    label, credit = repair.historical_pfam_terms(table)["NF023289"]
    corrected = prior.replace(label + "\n", label + "\n" + credit + "\n")
    states = {
        "cc0": prior,
        "blanket": prior.replace(label, repair.OLD_LICENSE),
        "corrected": corrected,
        "other": prior.replace("Curated definition.", "Other definition."),
    }
    target.write_text(states[live_state])
    manifest = write_coverage_case(tmp_path, path, identifier, states[receipt_state])
    before = manifest.read_bytes()
    args = ["repair", "--cohort", "pfam", "--pgap-tsv", str(table)]
    monkeypatch.setattr(sys, "argv", [*args, "--apply"])
    if not accepted:
        with pytest.raises(SystemExit) as stopped:
            repair.main()
        assert stopped.value.code == 1
        assert target.read_text() == states[live_state] and manifest.read_bytes() == before
        return
    assert repair.main() == 0
    assert target.read_bytes() == corrected.encode()
    assert json.loads(manifest.read_text())["record_sha256"][path] == sha256(corrected)
    monkeypatch.setattr(sys, "argv", [*args, "--check"])
    assert repair.main() == 0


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
    updates, coverage_count, binding_count = plan_receipts(tmp_path, {path: (identifier, live, (old,), new)})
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
        checked_pin(sha256(stored), live, (original,), corrected, "record")


def test_receipts_first_retry_still_verifies_the_registry_manifest(tmp_path, coverage_case):
    path, identifier, old, new, manifest = coverage_case
    coverage = json.loads(manifest.read_text())
    coverage["record_sha256"][path] = sha256(new)
    manifest.write_text(json.dumps(coverage))
    (tmp_path / "data/grounding/qualified_record_bindings.jsonl.d/manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="verified sharded registry"):
        plan_receipts(tmp_path, {path: (identifier, old, (old,), new)})


def test_missing_inventory_pin_is_rejected(tmp_path, coverage_case):
    path, identifier, old, new, manifest = coverage_case
    coverage = json.loads(manifest.read_text())
    del coverage["record_sha256"][path]
    manifest.write_text(json.dumps(coverage))
    with pytest.raises(ValueError, match="published example paths"):
        plan_receipts(tmp_path, {path: (identifier, old, (old,), new)})


@pytest.mark.parametrize("changed_field", ["record_path", "trait_id"])
def test_published_example_must_identify_selected_trait_at_its_current_path(
    tmp_path, coverage_case, changed_field
):
    path, identifier, old, new, _ = coverage_case
    if changed_field == "record_path":
        path = "data/traits/function/protein_family/ncbifam/renamed.yaml"
    else:
        identifier = "NCBIfam:TIGR99999"
    with pytest.raises(ValueError, match="published example identity"):
        plan_receipts(tmp_path, {path: (identifier, old, (old,), new)})


@pytest.fixture
def sharded_qualified_case(tmp_path):
    fixture = qualified_binding_fixture(tmp_path)
    root = fixture["repo"]
    grounding = root / "data/grounding"
    fixture["binding_path"].unlink()
    for name, row in (("qualified_record_bindings", fixture["binding"]),
                      ("occurrence_evidence", fixture["evidence"])):
        registry = grounding / f"{name}.jsonl.d"
        registry.mkdir()
        for target, payload in layout.plan_sharded_write(registry, layout.canonical_line(row)):
            target.write_bytes(payload)
    cross = root / "data/cross_mech"
    cross.mkdir()
    (cross / "protein_inventory.jsonl").write_bytes(b"")
    (cross / "coverage.json").write_text(json.dumps({
        "record_sha256": {}, "artifact_sha256": {"protein_inventory.jsonl": sha256("")},
    }))
    return fixture


@pytest.mark.parametrize("root_kind", ["relative", "symlink"])
def test_binding_for_noncanonical_root_uses_the_prospective_yaml(tmp_path, monkeypatch, root_kind,
                                                                 sharded_qualified_case):
    fixture = sharded_qualified_case
    root = fixture["repo"]
    if root_kind == "relative":
        monkeypatch.chdir(root)
        supplied_root = Path(".")
    else:
        supplied_root = tmp_path / "alias"
        supplied_root.symlink_to(root, target_is_directory=True)
    old = fixture["record_text"]
    new = old + "license: CC-BY-SA-4.0\n"
    binding = fixture["binding"]
    selected = {binding["record_path"]: (binding["trait_id"], old, (old,), new)}
    updates, coverage_count, binding_count = plan_receipts(supplied_root, selected)
    assert (coverage_count, binding_count) == (0, 1)
    assert json.loads(next(iter(updates.values())))["record_sha256"] == sha256(new)
    assert fixture["trait_path"].read_text() == old


def test_outstanding_coverage_and_binding_pins_must_have_one_original(sharded_qualified_case):
    fixture = sharded_qualified_case
    root, first = fixture["repo"], fixture["record_text"]
    binding = fixture["binding"]
    path, identifier = binding["record_path"], binding["trait_id"]
    second = first + "license: CC0-1.0\n"
    target = second + "source_attribution: Pfam family credit\n"
    fixture["trait_path"].write_text(target)
    cross = root / "data/cross_mech"
    inventory = json.dumps({"ptm_examples": [{"trait_id": identifier, "record_path": path}]}) + "\n"
    (cross / "protein_inventory.jsonl").write_text(inventory)
    (cross / "coverage.json").write_text(json.dumps({
        "record_sha256": {path: sha256(second)}, "artifact_sha256": {"protein_inventory.jsonl": sha256(inventory)},
    }))
    selected = {path: (identifier, target, (first, second), target)}
    with pytest.raises(ValueError, match="receipts disagree"):
        plan_receipts(root, selected)


def test_repair_uses_verified_snapshots_when_inputs_are_replaced(tmp_path, coverage_case, monkeypatch):
    path, identifier, old, new, manifest = coverage_case
    table = tmp_path / "hmm_PGAP.tsv"
    table_text = "#ncbi_accession\tsource\nTIGR01060.2\tJCVI\n"
    table.write_text(table_text)
    monkeypatch.setattr(repair, "SNAPSHOT_SHA256", sha256(table_text))
    inventory = manifest.with_name("protein_inventory.jsonl")
    replacements = {
        table: table.with_suffix(".next"),
        inventory: inventory.with_suffix(".next"),
    }
    replacements[table].write_text(table_text.replace("TIGR01060", "TIGR99999"))
    replacements[inventory].write_text('{"ptm_examples": []}\n')
    original_open = Path.open

    def open_then_refresh(source, *args, **kwargs):
        handle = original_open(source, *args, **kwargs)
        if source in replacements:
            replacements.pop(source).replace(source)
        return handle

    monkeypatch.setattr(Path, "open", open_then_refresh)
    assert repair.historical_accessions(table) == {"TIGR01060"}
    updates, coverage_count, _ = plan_receipts(tmp_path, {path: (identifier, old, (old,), new)})
    assert coverage_count == 1
    assert json.loads(updates[manifest])["record_sha256"][path] == sha256(new)
    assert not replacements


def test_torn_shard_install_must_match_verified_preimage_and_intended_update(tmp_path):
    bindings = tmp_path / "qualified_record_bindings.jsonl.d"
    bindings.mkdir()
    rows = [{"evidence_id": "ug-evidence:" + digit * 64, "record_sha256": "a" * 64}
            for digit in ("1", "2")]
    before = "".join(layout.canonical_line(row) for row in rows)
    for target, payload in layout.plan_sharded_write(bindings, before):
        target.write_bytes(payload)
    finder_metadata = bindings / ".DS_Store"
    finder_metadata.write_bytes(b"Finder")
    preserve_binding_preimage(tmp_path, bindings)
    for row in rows:
        row["record_sha256"] = "b" * 64
    after = "".join(layout.canonical_line(row) for row in rows)
    first, payload = layout.plan_sharded_write(bindings, after)[0]
    first.write_bytes(payload)  # stop before the next shard or the manifest
    original = binding_preimage(tmp_path, bindings)
    assert original.path != bindings
    assert original.logical_sha256 == sha256(before)
    assert not (original.path / finder_metadata.name).exists()
    assert verify_partial_install(bindings, original.path, after) == 1
    assert finder_metadata.read_bytes() == b"Finder"
    unexpected = bindings / "unrecognized"
    unexpected.touch()
    with pytest.raises(ValueError, match="shard set changed"):
        verify_partial_install(bindings, original.path, after)
    unexpected.unlink()
    first.write_bytes(payload.replace(b"b" * 64, b"c" * 64))
    with pytest.raises(ValueError, match="differs from both"):
        verify_partial_install(bindings, original.path, after)
