"""Read-only replay of installed scientific identities and the selected PDXK ledger."""

from collections import Counter
import copy
import csv
import hashlib
import json
import os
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


def _registration(raw):
    (row,) = csv.DictReader(raw.decode().splitlines(), delimiter="\t")
    return {
        **{key: row[key] for key in ("decision", "reviewer", "reviewed_at")},
        "ledger_sha256": hashlib.sha256(raw).hexdigest(),
        "row_sha256": ground._value_digest(row),
    }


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


@pytest.mark.parametrize(("coordinate", "token"), [("start", "1e309"), ("end", "-1e309")])
def test_overflowing_panther_interval_reports_one_row_and_continues(tmp_path, coordinate, token):
    cdd = "ug-evidence:ca35351f3084c4827fc583b5131f23463bac48441b97a1f966b2b0f305999475"
    panther = _row(BINDINGS, PANTHER)
    intact = _row(BINDINGS, cdd)
    projection = panther["content_gate_projection"]
    overflow = json.loads(token)
    projection["candidate"]["intervals"][0][coordinate] = overflow
    panther["content_gate_digest"] = ground._value_digest(projection)
    # Write a JSON number in exponent notation as received from an external ledger.
    first = ground._canonical_json(panther).replace(json.dumps(overflow), token)
    ledger = tmp_path / "bindings.jsonl"
    ledger.write_text(first + "\n" + ground._canonical_json(intact) + "\n")
    reference = read_reference()
    bindings, findings = validator.load_qualified_record_bindings(
        ledger,
        {key: _row(EVIDENCE, key) for key in (PANTHER, cdd)},
        registry={reference["protein_id"]: reference},
    )
    assert [(f.file, f.code) for f in findings] == [
        (f"{ledger}:1", "binding_candidate_identity_mismatch")
    ]
    assert bindings[cdd] == intact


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
    assert set(binding["selected_approval"]) == {"ledger_sha256", "row_sha256"}
    assert "Sacrificial QA only" not in ground._canonical_json(binding)
    for field, value in (
        ("row", {"decision": "APPROVED"}),
        ("review_notes", "private note"),
        ("ledger_sha256", "0" * 64),
        ("row_sha256", "0" * 64),
    ):
        altered = copy.deepcopy(binding)
        altered["selected_approval"][field] = value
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
        _registration(signed.read_bytes()),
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


@pytest.fixture
def registered_public_approval(tmp_path, monkeypatch):
    native = public.public_reference()
    evidence = public.public_evidence(native)
    selected = verify_selected_resolution_ledger(None, evidence=evidence, native_reference=native)
    decision = {
        "decision": "APPROVED",
        "reviewer": "Independent registration test",
        "reviewed_at": "2026-12-06",
        "review_notes": "Test decision",
    }
    raw = ground.render_review_tsv(
        [selected], interpro={}, approvals={selected["candidate_id"]: decision}
    ).encode()
    pin = hashlib.sha256(raw).hexdigest()
    path = tmp_path / "registered-review.tsv"
    path.write_bytes(raw)
    monkeypatch.setitem(
        REGISTERED_APPROVALS,
        (selected["candidate_id"], selected["resolution_digest"]),
        _registration(raw),
    )
    return selected, path, pin


def test_redistribution_binds_native_assignment_and_review(registered_public_approval, monkeypatch):
    from pdxk_fixture_promotion import verify_redistribution
    from pdxk_registered_approvals import REGISTERED_REDISTRIBUTIONS

    # Give the public control a temporary release grant to exercise the gate offline.
    selected, path, pin = registered_public_approval
    key = selected["candidate_id"], selected["resolution_digest"]
    receipt = selected["grounding_evidence"]["provider_entry_sha256"]
    with pytest.raises(ValueError, match="no redistribution clearance"):
        verify_redistribution(selected, path, pin)
    release = {"receipt_sha256": receipt, "ledger_sha256": pin}
    monkeypatch.setitem(REGISTERED_REDISTRIBUTIONS, key, release)
    verify_redistribution(selected, path, pin)

    with pytest.raises(ValueError, match="cleared --approved-sha256"):
        verify_redistribution(selected, path, None)
    with pytest.raises(ValueError, match="cleared --approved-sha256"):
        verify_redistribution(selected, path, "0" * 64)
    monkeypatch.setitem(REGISTERED_REDISTRIBUTIONS, key, dict(release, receipt_sha256="0" * 64))
    with pytest.raises(ValueError, match="no redistribution clearance"):
        verify_redistribution(selected, path, pin)
    monkeypatch.setitem(REGISTERED_REDISTRIBUTIONS, key, release)
    path.write_bytes(path.read_bytes().replace(b"Test decision", b"Changed decision"))
    with pytest.raises(ValueError, match="independent pin"):
        verify_redistribution(selected, path, pin)
    other_approval = dict(REGISTERED_APPROVALS[key], ledger_sha256="0" * 64)
    monkeypatch.setitem(REGISTERED_APPROVALS, key, other_approval)
    with pytest.raises(ValueError, match="registered scientific approval"):
        verify_redistribution(selected, path, pin)
    monkeypatch.delitem(REGISTERED_APPROVALS, key)
    with pytest.raises(ValueError, match="registered scientific approval"):
        verify_redistribution(selected, path, pin)


def test_native_approval_cli_requires_registration(registered_public_approval, monkeypatch, capsys):
    from adhoc import verify_pdxk_native_approval as verifier
    from qualifying_resolution import PUBLIC_RESOLUTION_SHA256

    selected, path, pin = registered_public_approval
    ledger = (ROOT / public.PROVIDER_SOURCE).with_name("resolved.jsonl")
    # Exercise the CLI with a publishable generation and its matching test approval.
    monkeypatch.setattr(verifier, "NATIVE_RESOLUTION_SHA256", PUBLIC_RESOLUTION_SHA256)
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify", "--resolved", str(ledger), "--approved", str(path), "--approved-sha256", pin],
    )
    key = selected["candidate_id"], selected["resolution_digest"]
    assert verifier.main() == 0
    assert json.loads(capsys.readouterr().out) == {
        "candidate_id": key[0],
        "resolution_digest": key[1],
        **REGISTERED_APPROVALS[key],
    }

    monkeypatch.delitem(REGISTERED_APPROVALS, key)
    assert verifier.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Native PDXK approval verification failed.\n"


@pytest.mark.parametrize(
    "problem",
    [
        "absent",
        "wrong hash",
        "missing hash",
        "missing path",
        "changed reviewer",
        "changed candidate",
        "changed resolution",
    ],
)
def test_registration_does_not_hide_bad_explicit_approval(registered_public_approval, problem):
    selected, path, pin = registered_public_approval
    expected = selected_approval_receipt(None, None, selected)
    assert selected_approval_receipt(path, pin, selected) == expected
    if problem == "absent":
        path.unlink()
    elif problem == "wrong hash":
        pin = "0" * 64
    elif problem == "missing hash":
        pin = None
    elif problem == "missing path":
        path = None
    else:
        substitutions = {
            "changed reviewer": (b"Independent registration test", b"A different reviewer"),
            "changed candidate": (selected["candidate_id"].encode(), b"ug-" + b"0" * 64),
            "changed resolution": (selected["resolution_digest"].encode(), b"0" * 64),
        }
        old, new = substitutions[problem]
        raw = path.read_bytes()
        assert old in raw
        raw = raw.replace(old, new)
        path.write_bytes(raw)
        pin = hashlib.sha256(raw).hexdigest()
    with pytest.raises((ValueError, OSError)):
        selected_approval_receipt(path, pin, selected)


@pytest.mark.skipif(
    not os.environ.get("PDXK_NATIVE_SOURCE_ROOT"),
    reason="requires the eight native source captures",
)
def test_mixed_native_and_registered_public_approvals(
    registered_public_approval, tmp_path, monkeypatch
):
    from adhoc import pdxk_installed_preflight as fixture

    public_selected, _, _ = registered_public_approval
    checkout = tmp_path / "native-checkout"
    fixture.prepare_sparse(checkout)
    fixture.restore_selected_target(checkout)
    receipt_root = tmp_path / "native-receipts"
    receipt_root.mkdir()
    source_root = Path(os.environ["PDXK_NATIVE_SOURCE_ROOT"]).resolve()
    result = fixture._cli(
        checkout,
        "stage_pdxk_site_canary.py",
        ["--apply", "--evidence-dir", source_root, "--pdxk-receipt-root", receipt_root],
    )
    assert result.returncode == 0, result.stderr
    native_ledger = checkout / fixture.STAGE / "resolved.jsonl"
    native = json.loads(native_ledger.read_bytes())
    assert native["candidate_id"] != public_selected["candidate_id"]
    decision = {
        "decision": "APPROVED",
        "reviewer": "Independent native fixture",
        "reviewed_at": "2026-12-06",
        "review_notes": "Test decision",
    }
    native_bytes = ground.render_review_tsv(
        [native], interpro={}, approvals={native["candidate_id"]: decision}
    ).encode()
    source = tmp_path / "native-approved.tsv"
    source.write_bytes(native_bytes)
    pin = hashlib.sha256(native_bytes).hexdigest()
    monkeypatch.setitem(
        REGISTERED_APPROVALS,
        (native["candidate_id"], native["resolution_digest"]),
        _registration(native_bytes),
    )
    expected_public = selected_approval_receipt(None, None, public_selected)
    assert selected_approval_receipt(source, pin, native) != expected_public
    assert (
        selected_approval_receipt(source, pin, public_selected, native_ledger=native_ledger)
        == expected_public
    )

    for other in (
        tmp_path / "missing.jsonl",
        ROOT / public.PROVIDER_SOURCE.replace("manifest.json", "resolved.jsonl"),
    ):
        with pytest.raises((OSError, ValueError)):
            selected_approval_receipt(source, pin, public_selected, native_ledger=other)
    with pytest.raises(ValueError):
        selected_approval_receipt(source, pin, public_selected)
    source.write_bytes(
        native_bytes.replace(b"Independent native fixture", b"Different test reviewer")
    )
    with pytest.raises(ValueError, match="registered PDXK decision"):
        selected_approval_receipt(
            source,
            hashlib.sha256(source.read_bytes()).hexdigest(),
            public_selected,
            native_ledger=native_ledger,
        )


def test_note_free_registration_commits_only_verified_hashes(
    registered_public_approval, monkeypatch
):
    selected, path, pin = registered_public_approval
    key = (selected["candidate_id"], selected["resolution_digest"])
    registration = REGISTERED_APPROVALS[key]
    assert set(registration) == {
        "decision",
        "reviewer",
        "reviewed_at",
        "row_sha256",
        "ledger_sha256",
    }
    assert set(selected_approval_receipt(None, None, selected)) == {"row_sha256", "ledger_sha256"}
    assert b"Test decision" in path.read_bytes()
    for altered in (
        dict(registration, decision="REJECTED"),
        dict(registration, reviewer=""),
        dict(registration, reviewed_at="2026-02-31"),
        dict(registration, row_sha256="bad digest"),
        dict(registration, review_notes="raw notes must stay private"),
    ):
        monkeypatch.setitem(REGISTERED_APPROVALS, key, altered)
        with pytest.raises(ValueError):
            selected_approval_receipt(None, None, selected)
    for field, value in (
        ("ledger_sha256", "0" * 64),
        ("row_sha256", "0" * 64),
        ("reviewer", "different reviewer"),
        ("reviewed_at", "2026-12-05"),
    ):
        monkeypatch.setitem(REGISTERED_APPROVALS, key, dict(registration, **{field: value}))
        with pytest.raises(ValueError, match="registered PDXK decision"):
            selected_approval_receipt(path, pin, selected)
    monkeypatch.setitem(REGISTERED_APPROVALS, key, registration)
    for changed in (
        dict(selected, candidate_id="ug-" + "0" * 64),
        dict(selected, resolution_digest="0" * 64),
    ):
        with pytest.raises(ValueError, match="trusted original PDXK resolution"):
            selected_approval_receipt(path, pin, changed)
