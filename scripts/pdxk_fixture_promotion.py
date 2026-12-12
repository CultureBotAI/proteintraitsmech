"""Verify native PDXK promotion inputs, owner clearance and fixture isolation."""

from datetime import date
import os
from pathlib import Path

TARGET_RECORDS = {
    "data/traits/structure/metal_site/metal-binding-site.yaml",
    "data/traits/sequence/domain/cdd/pyridoxal-kinase-plays-a-key-role-in-the-synthesis-of-the-active-coenz-cd01173.yaml",
    "data/traits/sequence/family/panther/pyridoxal-kinase-pthr10534.yaml",
}


def verify_review(row: dict, approval: dict, raw: bytes) -> None:
    """Verify the exact native TSV with only the four curator-owned fields supplied."""
    from ground_uniprot_examples import render_review_tsv

    if approval.get("decision") != "APPROVED" or not (approval.get("reviewer") or "").strip():
        raise ValueError("expected explicit approval and reviewer")
    reviewed_at = approval.get("reviewed_at") or ""
    if date.fromisoformat(reviewed_at).isoformat() != reviewed_at:
        raise ValueError("expected an ISO calendar date for the review")
    expected = render_review_tsv([row], interpro={}, approvals={row["candidate_id"]: approval})
    if expected.encode("utf-8") != raw:
        raise ValueError("approved review differs from the native selected resolution")


def check_fixture_destination(args, row):
    """Permit private native writes only in a separate three-record data copy."""
    import ground_uniprot_examples as ground

    root = args.pdxk_fixture_root
    if root is None or args.pdxk_source_root is None or args.pdxk_receipt_root is None:
        raise ValueError("the isolated fixture root and both native proof roots are required")
    root = root.resolve(strict=True)
    if root != Path(__file__).resolve().parents[1] or (root / ".git").exists():
        raise ValueError("native PDXK application requires a separate non-Git fixture checkout")
    traits = root / "data/traits"
    registries = root / "data/grounding"
    outputs = (
        (args.traits, traits),
        (args.durable_protein_registry, ground.DEFAULT_DURABLE_PROTEIN_REGISTRY),
        (args.durable_evidence_registry, ground.DEFAULT_DURABLE_EVIDENCE_REGISTRY),
        (args.durable_qualified_record_bindings, ground.DEFAULT_DURABLE_QUALIFIED_RECORD_BINDINGS),
        (args.durable_membership_registry, ground.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY),
        (args.durable_go_edges, ground.DEFAULT_GO_EDGES),
    )
    if any(path.resolve() != expected for path, expected in outputs):
        raise ValueError("native PDXK fixture destinations must be the canonical local outputs")
    for directory in (traits, registries):
        if directory.resolve() != directory or not directory.is_dir():
            raise ValueError("native PDXK fixture data must be direct directories")
        for proof in (args.pdxk_source_root, args.pdxk_receipt_root):
            if proof.resolve().is_relative_to(directory) or directory.is_relative_to(
                proof.resolve()
            ):
                raise ValueError("native source/receipt roots overlap writable fixture data")
        for base, directories, files in os.walk(directory, followlinks=False):
            for name in directories + files:
                path = Path(base) / name
                if path.is_symlink() or (path.is_file() and path.stat().st_nlink != 1):
                    raise ValueError(
                        "fixture data must be separate copies without filesystem aliases"
                    )
    records = {str(path.relative_to(root)) for path in traits.rglob("*.yaml")}
    if records != TARGET_RECORDS:
        raise ValueError("expected the three installed-state PDXK fixture records")
    stage = root / "reports/uniprot-grounding/pdxk-site-canary"
    if args.resolved.resolve() != stage / "resolved.jsonl":
        raise ValueError("expected the fixture's copied original PDXK stage")
    review = stage / "review.tsv"
    if review.read_bytes() != ground.render_review_tsv([row], interpro={}).encode():
        raise ValueError("the native review template must remain unadjudicated")
    if args.approved.resolve() == review.resolve() or not args.approved.resolve().is_relative_to(
        root
    ):
        raise ValueError("use a separate approved review copy in the fixture")


def verify_registered_redistribution(row):
    """Return the registered approval hash for the cleared native assignment."""
    from pdxk_registered_approvals import REGISTERED_REDISTRIBUTIONS
    from qualifying_resolution import _registered_approval

    release = REGISTERED_REDISTRIBUTIONS.get((row["candidate_id"], row["resolution_digest"]))
    evidence = row["grounding_evidence"]
    if release is None or release["receipt_sha256"] != evidence["provider_entry_sha256"]:
        raise ValueError("no redistribution clearance for this native PDXK assignment")
    registration = _registered_approval(row)
    if registration is None or registration["ledger_sha256"] != release["ledger_sha256"]:
        raise ValueError("redistribution requires the cleared registered scientific approval")
    return registration["ledger_sha256"]


def verify_redistribution(row, approved, approved_sha256):
    from qualifying_resolution import selected_approval_receipt

    if approved_sha256 != verify_registered_redistribution(row):
        raise ValueError("durable PDXK promotion requires the cleared --approved-sha256")
    selected_approval_receipt(approved, approved_sha256, row)


def native_promotion_context(args, selected):
    """Scientific preflight is identical in the project and in the disposable destination."""
    import ground_uniprot_examples as ground
    from pdxk_reference_reuse import native_reference_for
    from pdxk_verified_receipt import PROVIDER_SOURCE_PREFIX
    from qualifying_resolution import verify_selected_resolution_ledger

    if args.pdxk_source_root is None or args.pdxk_receipt_root is None:
        raise ValueError("supply both native PDXK source and receipt roots")
    if len(selected) != 1:
        raise ValueError("native PDXK promotion requires exactly one selected resolution")
    row = selected[0]
    evidence = row.get("grounding_evidence") or {}
    if not str(evidence.get("provider_source", "")).startswith(PROVIDER_SOURCE_PREFIX):
        raise ValueError("expected the original native PDXK evidence")
    native = native_reference_for(evidence)
    original = verify_selected_resolution_ledger(
        args.resolved, evidence=evidence, native_reference=native
    )
    if ground._canonical_json(original) != ground._canonical_json(row):
        raise ValueError("native PDXK selected row differs from the pinned resolver generation")
    if args.pdxk_fixture_root is not None:
        check_fixture_destination(args, row)
    elif args.apply:
        verify_redistribution(row, args.approved, getattr(args, "approved_sha256", None))
    return {
        "pdxk_source_root": args.pdxk_source_root,
        "pdxk_receipt_root": args.pdxk_receipt_root,
        "binding_resolution_ledger": args.resolved,
    }
