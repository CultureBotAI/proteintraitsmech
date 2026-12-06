"""Stage one verified human PDXK variant/site intersection for issue #1393."""

from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import fcntl
import io
import json
from pathlib import Path
import sys

from build_ecod_sifts_candidates import AA3_TO_1, file_sha256
import fetch_uniprot_registry as fetch
import ground_uniprot_examples as grounding
from pdxk_candidate import propose
from pdxk_sifts import PROTEIN, build_mapping, read_reference
from pdxk_variant import read_variant
import select_uniprot_review_batch as selector

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "reports/uniprot-grounding/pdxk-site-canary"
BATCH = "pdxk-site-canary"


def crosswalk(evidence_dir: Path, reference: dict, mapping: dict, candidate: dict) -> dict:
    variant = read_variant(evidence_dir, reference)
    identity = variant["identity"]
    if (
        variant["uniprot_release"] != mapping["uniprot_release"]
        or identity["protein_id"] != mapping["protein_id"]
        or identity["sequence_sha256"] != mapping["sequence_sha256"]
    ):
        raise ValueError("variant and SIFTS canonical references differ")
    position = identity["uniprot_position"]
    matches = [
        r
        for r in mapping["mapped_residues"]
        if r["uniprot_position"] == position
        and r["uniprot_amino_acid"] == identity["reference_amino_acid"]
    ]
    if len(matches) != 1:
        raise ValueError("variant reference residue does not intersect exactly one mapped donor")
    mapped = matches[0]
    contacts = [
        {
            "metal": shell["symbol"],
            "metal_atom_number": shell["metal_atom_number"],
            "metal_residue_number": shell["metal_residue_number"],
            "donor": donor,
        }
        for shell in mapping["metalpdb_site"]["metal_shells"]
        for donor in shell["protein_donors"]
        if (donor["chain"], donor["author_number"], AA3_TO_1[donor["residue"]])
        == (mapped["chain_id"], mapped["author_residue_number"], mapped["source_amino_acid"])
    ]
    if len(contacts) != 1 or (contacts[0]["metal"], contacts[0]["donor"]["atom"]) != ("Na", "O"):
        raise ValueError("expected one native backbone oxygen contact to sodium at Thr148")
    return {
        **variant,
        "trait_id": mapping["trait_id"],
        "candidate_id": candidate["candidate_id"],
        "mapping_id": mapping["mapping_id"],
        "proposed_evidence_id": candidate["proposed_evidence_id"],
        "native_site_id": mapping["metalpdb_site"]["site_id"],
        "structure_id": mapping["structure_id"],
        "mapped_variant_residue": mapped,
        "reference_contact": contacts[0],
    }


def _write(path: Path, value: dict) -> None:
    grounding._atomic_text(path, grounding._canonical_json(value) + "\n")


def _run(entry, *flags: str, **options: str | Path | int) -> None:
    argv = list(flags)
    for name, value in options.items():
        argv.extend(["--" + name.replace("_", "-"), str(value)])
    if entry(argv) != 0:
        raise ValueError(f"{entry.__module__} failed")


def resolve(candidate: dict, mapping: dict, *, fetch_missing: bool) -> dict:
    """Use the same selector, planned UniProt fetch, and resolver as a review batch."""
    selected = STAGE / "selected.jsonl"
    manifest = STAGE / "selector.json"
    _run(
        selector.main,
        "--apply",
        queue=STAGE / "candidates.jsonl",
        batch=BATCH,
        batch_id=BATCH,
        max_records=1,
        out=selected,
        manifest_json=manifest,
        manifest_tsv=STAGE / "selector.tsv",
    )
    rows = grounding._read_jsonl(selected)
    if len(rows) != 1 or rows[0]["candidate_id"] != candidate["candidate_id"]:
        raise ValueError("selector did not retain the unique PDXK candidate")
    registry = STAGE / "fetched-protein.jsonl"
    membership = STAGE / "fetched-memberships.jsonl"
    blocked = STAGE / "fetch-blocked.tsv"
    receipt = STAGE / "fetch-receipt.json"
    plan = STAGE / "request-plan.json"
    release = mapping["uniprot_release"]
    common = {"queue": selected, "batch": BATCH, "selector_manifest": manifest}
    fetch_args = {
        **common,
        "expect_release": release,
        "batch_size": 1,
        "out": registry,
        "membership_out": membership,
        "blocked": blocked,
        "receipt": receipt,
    }
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        _run(fetch.main, **fetch_args)
    grounding._atomic_text(plan, buffer.getvalue())
    previous = json.loads(receipt.read_bytes()) if receipt.is_file() else None
    if previous is None or (
        isinstance(previous, dict) and previous.get("kind") == fetch.PENDING_KIND
    ):
        if not fetch_missing:
            raise ValueError(
                "a complete UniProt receipt is required; use --apply --fetch for O00764"
            )
        _run(fetch.main, "--apply", request_plan=plan, **fetch_args)
    resolved = STAGE / "resolved.jsonl"
    proteins = STAGE / "qualified-proteins.jsonl"
    evidence = STAGE / "qualified-evidence.jsonl"
    _run(
        grounding.main,
        "resolve",
        "--replace-staging-outputs",
        **common,
        expect_uniprot_release=release,
        fetch_request_plan=plan,
        fetch_receipt=receipt,
        registry_blocked=blocked,
        protein_registry=registry,
        membership_registry=membership,
        providers="protein-registry,sifts-mapping",
        sifts_registry=STAGE / "mapping.jsonl",
        out=resolved,
        review=STAGE / "review.tsv",
        registry_out=proteins,
        evidence_out=evidence,
    )
    (result,) = grounding._read_jsonl(resolved)
    if result["candidate_id"] != candidate["candidate_id"] or result["protein_id"] != PROTEIN:
        raise ValueError("resolved candidate identity mismatch")
    qualified_proteins = grounding._read_jsonl(proteins)
    qualified_evidence = grounding._read_jsonl(evidence)
    expected_gate = "metalpdb_provider_receipt_required"
    if (
        result["qualification_status"] != "REJECTED"
        or result["reasons"] != [f"invalid:sifts_grounding_evidence:{expected_gate}"]
        or candidate["staging_validation_findings"] != [expected_gate]
        or qualified_proteins
        or qualified_evidence
    ):
        raise ValueError(f"unexpected canary disposition; inspect {resolved}: {result['reasons']}")
    return {
        "candidate_id": result["candidate_id"],
        "mapping_id": mapping["mapping_id"],
        "proposed_evidence_id": candidate["proposed_evidence_id"],
        "semantic_findings": candidate["staging_validation_findings"],
        "qualification_status": result["qualification_status"],
        "reasons": result["reasons"],
        "resolution_digest": result["resolution_digest"],
        "fetch_receipt_id": json.loads(receipt.read_text())["receipt_id"],
        "crosswalk_sha256": file_sha256(STAGE / "crosswalk.json"),
        "qualified_proteins": len(qualified_proteins),
        "qualified_evidence": len(qualified_evidence),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="write private staging artifacts")
    parser.add_argument(
        "--fetch", action="store_true", help="fetch O00764 for a missing or interrupted generation"
    )
    args = parser.parse_args(argv)
    if args.fetch and not args.apply:
        parser.error("--fetch requires --apply")
    directory = args.evidence_dir.resolve()
    try:
        reference = read_reference()
        mapping = build_mapping(directory, reference)
        candidate = propose(mapping, STAGE / "mapping.jsonl", reference)
        joined = crosswalk(directory, reference, mapping, candidate)
        if not args.apply:
            print(json.dumps(joined, indent=2))
            return 0
        STAGE.mkdir(parents=True, exist_ok=True)
        with (STAGE / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            # Install the disposition last. A partial rerun must not retain a success marker.
            marker = STAGE / "disposition.json"
            marker.unlink(missing_ok=True)
            _write(STAGE / "inputs.json", {"evidence_dir": str(directory)})
            _write(STAGE / "mapping.jsonl", mapping)
            _write(STAGE / "candidates.jsonl", candidate)
            _write(STAGE / "crosswalk.json", joined)
            disposition = resolve(candidate, mapping, fetch_missing=args.fetch)
            _write(marker, disposition)
            print(json.dumps(disposition, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
