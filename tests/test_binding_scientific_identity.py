"""Read-only replay of installed scientific identities and the selected PDXK ledger."""

from collections import Counter
import copy
import hashlib
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ground_uniprot_examples as ground  # noqa: E402
import grounding_registry_layout as layout  # noqa: E402
import pdxk_public_site as public  # noqa: E402
from pdxk_sifts import read_reference  # noqa: E402
from qualifying_resolution import (  # noqa: E402
    REGISTERED_APPROVALS,
    selected_approval_receipt,
    verify_selected_resolution_ledger,
)
import validate_uniprot_grounding as validator  # noqa: E402

DATA = ROOT / "data/grounding"
PANTHER = "ug-evidence:104649c1068f6288a583f9bb8840cb7cc121267c9786ecea9faef74df1489604"
BINDINGS = DATA / "qualified_record_bindings.jsonl.d"
EVIDENCE = DATA / "occurrence_evidence.jsonl.d"


def _row(directory, identifier):
    shard = directory / layout.shard_name(identifier)
    with shard.open() as handle:
        (row,) = (
            value for line in handle if (value := json.loads(line))["evidence_id"] == identifier
        )
    return row


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        ("original", None),
        ("different_candidate_ids", "binding_candidate_identity_mismatch"),
        ("rehashed_intervals", "binding_candidate_identity_mismatch"),
        ("projection_sequence_length", "binding_candidate_projection_mismatch"),
        ("projection_numeric_type", "binding_candidate_projection_mismatch"),
        ("projection_id", "binding_candidate_projection_mismatch"),
    ],
)
def test_installed_panther_binding(tmp_path, mutation, code):
    binding = _row(BINDINGS, PANTHER)
    evidence = _row(EVIDENCE, PANTHER)
    old = read_reference()
    assert (
        binding["candidate_id"]
        == "ug-061e2deda0c3e33b1b2f8112481d969d2897698bc6dcd7b2cc483529a8b92677"
    )
    projection = binding["content_gate_projection"]
    candidate = projection["candidate"]
    if mutation == "different_candidate_ids":
        candidate["candidate_id"] = binding["candidate_id"] = "ug-" + "1" * 64
    elif mutation == "rehashed_intervals":
        assert candidate["intervals"] == [{"start": 2, "end": 306}]
        candidate["intervals"][0]["start"] = 3
        candidate["candidate_id"] = binding["candidate_id"] = ground.derive_candidate_id(
            dict(evidence, uniprot_release=old["uniprot_release"], intervals=candidate["intervals"])
        )
    elif mutation == "projection_sequence_length":
        candidate["sequence_length"] -= 1
    elif mutation == "projection_numeric_type":
        assert candidate["sequence_length"] == 312
        candidate["sequence_length"] = 312.0
    elif mutation == "projection_id":
        candidate["candidate_id"] = "ug-" + "1" * 64
    binding["content_gate_digest"] = ground._value_digest(projection)
    ledger = tmp_path / "binding.jsonl"
    ledger.write_text(ground._canonical_json(binding) + "\n")
    _, findings = validator.load_qualified_record_bindings(
        ledger, {PANTHER: evidence}, registry={old["protein_id"]: old}
    )
    assert [finding.code for finding in findings] == ([] if code is None else [code])
    if mutation in {"original", "projection_numeric_type"}:
        args = (
            {PANTHER: binding},
            {PANTHER: evidence},
            {old["protein_id"]: old},
            ROOT / "data/traits",
        )
        if mutation == "original":
            assert PANTHER in ground._load_bound_durable_records(*args)[2]
        else:
            with pytest.raises(ground.GroundingError, match="tampered .* candidate projection"):
                ground._load_bound_durable_records(*args)
    if mutation == "rehashed_intervals":
        assert "native InterPro provider entry" in findings[0].message


def test_every_installed_candidate_replays():
    """Run this test with -s for the provider and scope breakdown from installed shards."""

    def rows(directory):
        image = layout.read_registry(directory)
        assert image.kind == "sharded" and not image.issues, image.issues
        return {row["evidence_id"]: row for _, _, line in image.lines if (row := json.loads(line))}

    proteins, findings = validator.load_registry(DATA / "protein_registry.jsonl")
    assert not findings
    evidence, bindings = rows(EVIDENCE), rows(BINDINGS)
    assert evidence and evidence.keys() == bindings.keys()
    distribution = Counter()
    for key, item in evidence.items():
        binding = bindings[key]
        candidate = ground._durable_gate_candidate(binding, item, proteins)
        assert candidate == binding["content_gate_projection"]["candidate"], key
        assert candidate["candidate_id"] == binding["candidate_id"], key
        distribution[(item["provider_kind"], item["mapping_method"], item["scope"])] += 1
    print(f"Replayed {len(bindings)} installed candidate identities")
    for (provider, method, scope), count in sorted(distribution.items()):
        print(f"{provider} {method} {scope} {count}")


def test_reused_public_binding_authenticates_original_and_installed_id(tmp_path, monkeypatch):
    native = public.public_reference()
    old = read_reference()
    evidence = public.public_evidence(native)
    selected = verify_selected_resolution_ledger(None, evidence=evidence, native_reference=native)
    effective = dict(selected, uniprot_release=old["uniprot_release"])
    effective["candidate_id"] = ground.derive_candidate_id(effective)
    assert effective["candidate_id"] != selected["candidate_id"]
    effective_projection = ground._content_gate_candidate_projection(effective)
    signed = tmp_path / "automated-fixture.tsv"
    decision = {
        "decision": "APPROVED",
        "reviewer": "AUTOMATED TEST FIXTURE",
        "reviewed_at": "2026-12-06",
        "review_notes": "Sacrificial QA only",
    }
    signed.write_text(
        ground.render_review_tsv(
            [selected], interpro={}, approvals={selected["candidate_id"]: decision}
        )
    )
    sha = hashlib.sha256(signed.read_bytes()).hexdigest()
    receipt = selected_approval_receipt(signed, sha, selected)
    proof = {"binding_approval_ledger": signed, "binding_approval_sha256": sha}
    binding = ground._qualified_record_binding(
        selected_approval=receipt,
        evidence_id=evidence["evidence_id"],
        candidate_id=effective["candidate_id"],
        selected_candidate_id=selected["candidate_id"],
        selected_resolution_digest=selected["resolution_digest"],
        trait_id=public.TRAIT,
        record_path=Path(selected["record_path"]),
        record_sha256=selected["record_sha256"],
        content_gate_projection={"candidate": effective_projection},
    )
    registry = {public.PROTEIN: old}
    with pytest.raises(ground.GroundingError, match="independently pinned approved"):
        ground._durable_gate_candidate(binding, evidence, registry)
    assert (
        ground._durable_gate_candidate(binding, evidence, registry, **proof) == effective_projection
    )
    missing = dict(binding)
    del missing["selected_approval"]
    with pytest.raises(ground.GroundingError, match="authenticated selected approval"):
        ground._durable_gate_candidate(missing, evidence, registry, **proof)
    for field, value in (
        ("decision", "REJECTED"),
        ("reviewer", "forged name"),
        ("reviewed_at", "2026-12-07"),
    ):
        altered = copy.deepcopy(binding)
        altered["selected_approval"]["row"][field] = value
        altered["selected_approval"]["row_sha256"] = ground._value_digest(
            altered["selected_approval"]["row"]
        )
        with pytest.raises(ground.GroundingError, match="authenticated selected approval"):
            ground._durable_gate_candidate(altered, evidence, registry, **proof)
    foreign_resolution = tmp_path / "private-resolution.jsonl"
    foreign_resolution.write_text("unrelated native ledger")
    assert (
        ground._durable_gate_candidate(
            binding, evidence, registry, binding_resolution_ledger=foreign_resolution, **proof
        )
        == effective_projection
    )
    # Mimic a future, separately reviewed registration only inside this test. A normal
    # checkout registered for this exact selected generation then needs no private proof.
    monkeypatch.setitem(
        REGISTERED_APPROVALS,
        (selected["candidate_id"], selected["resolution_digest"]),
        {
            **{k: v for k, v in decision.items() if k != "decision"},
            "ledger_sha256": sha,
        },
    )
    assert ground._durable_gate_candidate(binding, evidence, registry) == effective_projection
    for changes in (
        {"candidate_id": selected["candidate_id"]},
        {"selected_candidate_id": effective["candidate_id"]},
        {"selected_resolution_digest": "0" * 64},
        {"schema_version": 1},
    ):
        with pytest.raises(ground.GroundingError):
            ground._durable_gate_candidate(dict(binding, **changes), evidence, registry)
    forged = dict(selected, record_sha256="a" * 64)
    forged["resolution_digest"] = ground._resolution_digest(forged)
    ledger = tmp_path / "resolved.jsonl"
    ledger.write_text(ground._canonical_json(forged) + "\n")
    forged_binding = dict(binding, selected_resolution_digest=forged["resolution_digest"])
    with pytest.raises(ground.GroundingError, match="verified selected resolution"):
        ground._durable_gate_candidate(
            forged_binding, evidence, registry, binding_resolution_ledger=ledger
        )


def test_missing_sifts_producer_id_cannot_hash_an_absent_field():
    # GroundingEvidence historically omits the native SIFTS producer mapping ID.
    # A self-consistent receipt for a candidate hashed with null cannot replace it.
    from validate_uniprot_grounding import build_grounding_evidence

    reference = read_reference()
    evidence = build_grounding_evidence(
        {
            "protein_id": reference["protein_id"],
            "sequence_sha256": reference["sequence_sha256"],
            "trait_id": "ECOD:TEST",
            "source_trait_id": "ECOD:TEST",
            "mapping_method": "SIFTS_RESIDUE_MAPPING",
            "evidence_source": "ECOD via PDBe SIFTS",
            "source_release": "fixture",
            "scope": "LOCALIZED",
            "coordinate_frame": "UNIPROT_CANONICAL",
            "structure_id": "PDB:4EN4",
            "chain_id": "A",
            "residue_positions": [148],
        },
        provider_kind="SIFTS",
        provider_source="test-mappings.jsonl",
        provider_release="fixture",
        provider_entry_sha256="0" * 64,
    )
    binding = {
        "evidence_id": evidence["evidence_id"],
        "candidate_id": ground.derive_candidate_id(
            dict(evidence, uniprot_release=reference["uniprot_release"])
        ),
        "content_gate_projection": {"candidate": {}},
    }
    with pytest.raises(ground.GroundingError, match="original SIFTS producer mapping ID"):
        ground._durable_gate_candidate(binding, evidence, {reference["protein_id"]: reference})


@pytest.mark.parametrize(
    ("field", "change"),
    [
        ("decision", "REJECTED"),
        ("reviewer", ""),
        ("reviewed_at", "2026-02-31"),
        ("intervals", '[{"start":149,"end":149}]'),
        ("resolution_digest", "0" * 64),
    ],
)
def test_independent_approval_input_must_adjudicate_original_science(tmp_path, field, change):
    import csv

    native = public.public_reference()
    evidence = public.public_evidence(native)
    selected = verify_selected_resolution_ledger(None, evidence=evidence, native_reference=native)
    source = tmp_path / "automated-test-review.tsv"
    decision = {
        "decision": "APPROVED",
        "reviewer": "AUTOMATED TEST FIXTURE",
        "reviewed_at": "2026-12-06",
        "review_notes": "Sacrificial QA only",
    }
    approved = ground.render_review_tsv(
        [selected], interpro={}, approvals={selected["candidate_id"]: decision}
    )
    raw_pin = hashlib.sha256(approved.encode()).hexdigest()
    (row,) = csv.DictReader(approved.splitlines(), delimiter="\t")
    row[field] = change
    with source.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=ground._REVIEW_COLUMNS, delimiter="\t", lineterminator="\n"
        )
        writer.writeheader()
        writer.writerow(row)
    with pytest.raises(ValueError, match="independent pin"):
        selected_approval_receipt(source, raw_pin, selected)
    with pytest.raises(ValueError):
        selected_approval_receipt(source, hashlib.sha256(source.read_bytes()).hexdigest(), selected)
