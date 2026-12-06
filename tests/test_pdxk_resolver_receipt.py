"""The exact PDXK receipt can discharge the held proposal at resolution time."""

import json
import os
from pathlib import Path
import shutil
import sys

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import ground_uniprot_examples as ground  # noqa: E402
import pdxk_fetch_generation as generation  # noqa: E402
import stage_pdxk_site_canary as canary  # noqa: E402


@pytest.mark.parametrize(
    "flags,message",
    [
        (["--pdxk-source-root", "."], "must be supplied together"),
        (["--pdxk-receipt-root", "."], "must be supplied together"),
        (["--pdxk-source-root", ".", "--pdxk-receipt-root", "."], "exact verified UniProt REST"),
    ],
)
def test_explicit_roots_cannot_qualify_an_unreceipted_registry(tmp_path, flags, message):
    args = ground._parser().parse_args(
        [
            "resolve",
            "--queue",
            str(tmp_path / "queue.jsonl"),
            "--batch",
            "pdxk-site-canary",
            "--providers",
            "sifts-mapping",
            "--allow-unreceipted-inputs",
            *flags,
        ]
    )
    with pytest.raises(ground.GroundingError, match=message):
        ground._provider_context(args, [])


@pytest.mark.skipif(
    not os.environ.get("PDXK_NATIVE_SOURCE_ROOT"), reason="pinned private PDXK inputs required"
)
def test_native_resolver_projects_verified_reference_site_after_relocation(tmp_path, monkeypatch):
    from pdxk_verified_receipt import (
        build_verified_receipt,
        receipt_bytes,
        receipt_digest,
        receipt_path,
    )

    raw = Path(os.environ["PDXK_NATIVE_SOURCE_ROOT"]).resolve()
    root = tmp_path.resolve()
    staging = root / generation.STAGE_PATH
    staging.mkdir(parents=True)
    # Reproduce the original candidate and selection, independently verifying the
    # complete captured REST generation against their bytes in a clean checkout.
    monkeypatch.setattr(canary, "STAGE", staging)
    monkeypatch.setattr(generation.fetch, "REPO_ROOT", root)
    monkeypatch.setattr(generation.fetch, "DEFAULT_OUT_DIR", root / "reports/uniprot-grounding")
    anchor = canary.read_reference()
    mapping = canary.build_mapping(raw, anchor)
    proposed = canary.propose(mapping, REPO / generation.STAGE_PATH / "mapping.jsonl", anchor)
    canary._write(staging / "candidates.jsonl", proposed)
    canary.replay_selection(proposed["candidate_id"])
    shutil.copyfile(generation.CAPTURE_DIR / generation.PLAN, staging / generation.PLAN)
    generation.install_generation(staging)
    fetched = json.loads((staging / "fetched-protein.jsonl").read_bytes())
    receipt_root = root / "relocated-receipts"
    receipt_root.mkdir()
    receipt, _ = build_verified_receipt(raw, ground._staged_reference(fetched))
    receipt_file = receipt_path(receipt_root, receipt_digest(receipt))
    receipt_file.write_bytes(receipt_bytes(receipt))
    moved = root / "relocated-mapping.jsonl"
    canary._write(moved, mapping)
    args = ground._parser().parse_args(
        [
            "resolve",
            "--queue",
            str(staging / "selected.jsonl"),
            "--batch",
            canary.BATCH,
            "--providers",
            "protein-registry,sifts-mapping",
            "--sifts-registry",
            str(moved),
            "--fetch-receipt",
            str(staging / "fetch-receipt.json"),
            "--fetch-request-plan",
            str(staging / generation.PLAN),
            "--selector-manifest",
            str(staging / "selector.json"),
            "--registry-blocked",
            str(staging / "fetch-blocked.tsv"),
            "--protein-registry",
            str(staging / "fetched-protein.jsonl"),
            "--membership-registry",
            str(staging / "fetched-memberships.jsonl"),
            "--pdxk-source-root",
            str(raw),
            "--pdxk-receipt-root",
            str(receipt_root),
            "--expect-uniprot-release",
            "2026_04",
            "--replace-staging-outputs",
            "--out",
            str(staging / "resolved.jsonl"),
            "--review",
            str(staging / "review.tsv"),
            "--evidence-out",
            str(staging / "evidence.jsonl"),
            "--registry-out",
            str(staging / "protein.jsonl"),
        ]
    )
    assert ground.resolve(args) == 0
    row = json.loads(args.out.read_bytes())
    qualified = json.loads(args.evidence_out.read_bytes())
    assert row["qualification_status"] == "QUALIFIED" and row["reasons"] == []
    assert row["candidate_id"] == proposed["candidate_id"]
    assert row["grounding_evidence"] == qualified
    assert qualified["evidence_id"] == row["trait_occurrence"]["source_evidence_id"]
    assert (
        qualified["evidence_id"] != row["proposed_evidence_id"] == proposed["proposed_evidence_id"]
    )
    assert qualified["provider_entry_sha256"] == receipt_digest(receipt)
    assert qualified["expected_residues"] == mapping["expected_residues"]
    assert qualified["residue_positions"] == mapping["residue_positions"]
    variant_index = qualified["residue_positions"].index(148)
    assert qualified["expected_residues"][variant_index] == "T"
    staged_reference = json.loads(args.registry_out.read_bytes())
    assert staged_reference["uniprot_release"] == "2026_04"
    previous = {anchor["protein_id"]: anchor}
    current = {staged_reference["protein_id"]: staged_reference}
    assert anchor["uniprot_release"] == "2026_03"
    assert ground._same_protein_reference_except_release(anchor, staged_reference)
    with pytest.raises(ground.GroundingError, match="conflict: durable ProteinReference"):
        ground._merge_protein_reference_rows(previous, current, [row])
    with pytest.raises(ground.GroundingError, match="ProteinReference changed uniprot_release"):
        ground._selected_rows_for_merged_protein_references([row], current, previous)
    assert json.loads(args.out.read_bytes()) == row
    args.replace_staging_outputs = False
    assert ground.resolve(args) == 0
    assert json.loads(args.out.read_bytes()) == row

    # The selection is bound by the real REST receipt, including the native
    # provider and the wild-type residue at the disease allele's position.
    selected_bytes = args.queue.read_bytes()
    alternate = list(qualified["expected_residues"])
    alternate[variant_index] = "M"
    for field, forged in (
        ("evidence_source", "UniProtKB"),
        ("expected_residues", "".join(alternate)),
    ):
        changed = json.loads(selected_bytes)
        changed[field] = forged
        canary._write(args.queue, changed)
        with pytest.raises(ground.GroundingError, match="invalid UniProt fetch receipt"):
            ground.resolve(args)
        assert json.loads(args.evidence_out.read_bytes()) == qualified
    args.queue.write_bytes(selected_bytes)

    # An authentic proposal with a changed persisted receipt remains unqualified.
    args.replace_staging_outputs = True
    receipt_file.write_bytes(b"{}\n")
    assert ground.resolve(args) == 0
    rejected = json.loads(args.out.read_bytes())
    assert rejected["qualification_status"] == "REJECTED"
    assert "grounding_evidence" not in rejected and not args.evidence_out.read_bytes()
    assert rejected["reasons"]
