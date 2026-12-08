"""Selected and effective public PDXK identities remain bound to their actual releases."""

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ground_uniprot_examples as ground  # noqa: E402
import pdxk_public_site as public  # noqa: E402
from pdxk_sifts import read_reference  # noqa: E402
from qualifying_resolution import verify_selected_resolution_ledger  # noqa: E402
from validate_uniprot_grounding import validate_grounding_evidence  # noqa: E402


@pytest.fixture
def resolution(tmp_path, monkeypatch):
    native = public.public_reference()
    original = verify_selected_resolution_ledger(
        public.PINS_DIR / "resolved.jsonl",
        evidence=public.public_evidence(native),
        native_reference=native,
    )
    checkout = tmp_path / "checkout"
    target = checkout / original["record_path"]
    target.parent.mkdir(parents=True)
    target.write_text(original["record_preimage"])
    monkeypatch.setattr(ground, "REPO_ROOT", checkout)
    monkeypatch.setattr(ground, "DEFAULT_TRAITS", checkout / "data/traits")
    queue = tmp_path / "selected.jsonl"
    queue.write_text(ground._canonical_json(public.public_candidate(native)) + "\n")
    args = [
        "resolve",
        "--providers",
        "pdxk-public-site",
        "--batch",
        public.BATCH,
        "--queue",
        str(queue),
        "--out",
        str(tmp_path / "resolved.jsonl"),
        "--review",
        str(tmp_path / "review.tsv"),
        "--evidence-out",
        str(tmp_path / "evidence.jsonl"),
        "--registry-out",
        str(tmp_path / "proteins.jsonl"),
        "--fail-on-rejected",
        "--replace-staging-outputs",
    ]
    assert ground.main(args) == 0
    ledger = tmp_path / "resolved.jsonl"
    return args, native, json.loads(ledger.read_bytes()), ledger


def test_reproducing_original_ledger_uses_the_preinstallation_trait(resolution):
    args, native, original, ledger = resolution
    target = ground.REPO_ROOT / original["record_path"]
    frozen = ledger.read_bytes()
    record = yaml.safe_load(target.read_bytes())
    record.setdefault("canonical_examples", []).append(ground._authoritative_example(original))
    target.write_text(yaml.safe_dump(record, sort_keys=False))
    assert ground.main(args) == 0
    later = json.loads(ledger.read_bytes())
    assert later["candidate_id"] == original["candidate_id"]
    assert later["resolution_digest"] != original["resolution_digest"]
    with pytest.raises(ValueError, match="ledger SHA-256"):
        verify_selected_resolution_ledger(
            ledger, evidence=original["grounding_evidence"], native_reference=native
        )
    target.write_text(original["record_preimage"])
    assert ground.main(args) == 0
    assert ledger.read_bytes() == frozen


def test_normal_resolution_and_persisted_release_reuse(resolution):
    args, native, row, ledger = resolution
    staged = ledger.parent
    assert row["qualification_status"] == "QUALIFIED"
    assert row["candidate_id"] == public.public_candidate(native)["candidate_id"]
    assert json.loads((staged / "proteins.jsonl").read_bytes()) == native
    evidence = json.loads((staged / "evidence.jsonl").read_bytes())
    assert evidence == public.public_evidence(native)
    old = read_reference()
    current, installed = {public.PROTEIN: native}, {public.PROTEIN: old}
    proof = {"binding_resolution_ledger": ledger}
    assert ground._merge_protein_reference_rows(installed, current, [row], **proof) == installed
    (effective,) = ground._selected_rows_for_merged_protein_references(
        [row], current, installed, **proof
    )
    assert effective["candidate_id"] != row["candidate_id"] == effective["selected_candidate_id"]
    assert effective["selected_resolution_digest"] == row["resolution_digest"]
    assert effective["resolution_digest"] == ground._resolution_digest(effective)
    assert effective["candidate_id"] == ground.derive_candidate_id(effective)
    assert effective["protein_reference_sha256"] == ground._value_digest(old)
    assert effective["uniprot_release"] == old["uniprot_release"] == "2026_03"
    assert effective["grounding_evidence"] == evidence and evidence["source_release"] == "2026_04"
    assert not validate_grounding_evidence(evidence, path=ledger, line=1, reference=old)
    assert not validate_grounding_evidence(evidence, path=ledger, line=1, reference=native)
    assert not ground._verify_provider_evidence(row, SimpleNamespace(resolved=ledger), {})
    stale = dict(row, provider_evidence=[])
    assert ground._verify_provider_evidence(stale, SimpleNamespace(resolved=ledger), {})
    before = {p: p.read_bytes() for p in staged.iterdir() if p.is_file()}
    assert ground.main(args) == 0
    assert {p: p.read_bytes() for p in staged.iterdir() if p.is_file()} == before


def test_replay_rejects_foreign_queue_receipt_or_ledger(resolution):
    args, native, row, ledger = resolution
    queue = ledger.parent / "selected.jsonl"
    original = ledger.read_bytes()
    assert ground.main([*args, "--allow-unreceipted-inputs"]) == 2
    assert ground.main([*args, "--fetch-receipt", str(ledger)]) == 2
    altered = dict(public.public_candidate(native), reviewed=1)
    queue.write_text(json.dumps(altered) + "\n")
    assert ground.main(args) == 2
    assert ledger.read_bytes() == original
    foreign = ledger.parent / "foreign.jsonl"
    foreign.write_bytes(original + b"\n")
    old = read_reference()
    with pytest.raises(ground.GroundingError, match="resolution ledger"):
        ground._selected_rows_for_merged_protein_references(
            [row],
            {public.PROTEIN: native},
            {public.PROTEIN: old},
            binding_resolution_ledger=foreign,
        )
    with pytest.raises(ground.GroundingError, match="resolution"):
        ground._merge_protein_reference_rows(
            {public.PROTEIN: old},
            {public.PROTEIN: native},
            [dict(row, evidence_tier="B")],
            binding_resolution_ledger=ledger,
        )


@pytest.mark.parametrize(
    "change",
    [
        {"reviewed": 1},
        {"taxon_label": "other"},
        {"sequence_version": 2},
        {"uniprot_release": "2026_02"},
        {"protein_label": "another label"},
    ],
)
def test_public_feature_rejects_untrusted_reference(change):
    native = public.public_reference()
    bad = dict(read_reference(), **change)
    findings = validate_grounding_evidence(
        public.public_evidence(native), path=Path("evidence"), line=1, reference=bad
    )
    assert "pdxk_public_evidence_mismatch" in {f.code for f in findings}


@pytest.mark.parametrize(
    "change",
    [
        {"mapping_method": "INTERPRO_MATCH"},
        {"residue_positions": [149]},
        {"expected_residues": "M"},
        {"source_release": "2026_03"},
        {"source_trait_id": "other:feature"},
        {"provider_source": "unverified", "evidence_source": "other"},
        {"protein_id": "UniProtKB:P12345"},
    ],
)
def test_public_feature_rejects_relabelled_or_edited_evidence(change):
    native = public.public_reference()
    forged = dict(public.public_evidence(native), **change)
    findings = validate_grounding_evidence(forged, path=Path("evidence"), line=1, reference=native)
    assert "pdxk_public_evidence_mismatch" in {f.code for f in findings}


def test_released_native_evidence_authenticates_original_selection_and_clearance(
    tmp_path, monkeypatch
):
    from pdxk_registered_approvals import REGISTERED_APPROVALS, REGISTERED_REDISTRIBUTIONS
    from qualifying_resolution import (
        NATIVE_RESOLUTION_SHA256,
        RELEASED_NATIVE_RESOLUTION,
        _pinned_resolution,
    )

    selected = _pinned_resolution(RELEASED_NATIVE_RESOLUTION, NATIVE_RESOLUTION_SHA256)
    evidence = selected["grounding_evidence"]
    reference = read_reference()
    key = selected["candidate_id"], selected["resolution_digest"]

    def codes(row=evidence, effective=reference, **inputs):
        return {
            f.code
            for f in validate_grounding_evidence(
                row, reference=effective, path=RELEASED_NATIVE_RESOLUTION, line=1, **inputs
            )
        }

    assert not codes()
    expected = "metalpdb_provider_receipt_required"
    for forged in ({"residue_positions": [149]}, {"provider_entry_sha256": "0" * 64}):
        assert expected in codes(dict(evidence, **forged))
    assert expected in codes(effective=dict(reference, taxon_label="unverified"))
    assert expected in codes(effective=dict(reference, uniprot_release="2026_04"))
    wrong = tmp_path / "wrong.jsonl"
    wrong.write_bytes(RELEASED_NATIVE_RESOLUTION.read_bytes() + b"\n")
    assert expected in codes(binding_resolution_ledger=wrong)
    assert expected in codes(pdxk_source_root=tmp_path)
    assert expected in codes(pdxk_receipt_root=tmp_path)
    assert expected in codes(
        pdxk_source_root=tmp_path,
        pdxk_receipt_root=tmp_path,
        binding_resolution_ledger=RELEASED_NATIVE_RESOLUTION,
    )
    for register in (REGISTERED_APPROVALS, REGISTERED_REDISTRIBUTIONS):
        with monkeypatch.context() as context:
            context.delitem(register, key)
            assert expected in codes()


def test_evidence_reader_uses_only_the_paired_or_explicit_protein_registry(tmp_path, monkeypatch):
    import validate_uniprot_grounding as validator
    from qualifying_resolution import RELEASED_NATIVE_RESOLUTION

    evidence = json.loads(RELEASED_NATIVE_RESOLUTION.read_bytes())["grounding_evidence"]
    installed = tmp_path / "evidence.jsonl"
    installed.write_text(json.dumps(evidence) + "\n")
    proteins = tmp_path / "proteins.jsonl"
    proteins.write_text(json.dumps(read_reference()) + "\n")
    monkeypatch.setattr(validator, "DEFAULT_EVIDENCE_REGISTRY", installed)
    monkeypatch.setattr(validator, "DEFAULT_REGISTRY", proteins)
    assert validator.load_evidence_registry(installed) == ({evidence["evidence_id"]: evidence}, [])

    other = tmp_path / "other" / installed.name
    other.parent.mkdir()
    other.write_bytes(installed.read_bytes())
    for rows, findings in (
        validator.load_evidence_registry(installed, registry={}),
        validator.load_evidence_registry(other),
    ):
        assert rows == {}
        assert {finding.code for finding in findings} == {"metalpdb_provider_receipt_required"}
