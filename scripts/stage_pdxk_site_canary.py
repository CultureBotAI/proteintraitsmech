"""Stage one verified human PDXK variant/site intersection for issue #1393."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, redirect_stdout
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

from build_ecod_sifts_candidates import AA3_TO_1, file_sha256
import fetch_uniprot_registry as fetch
import ground_uniprot_examples as grounding
from pdxk_candidate import propose
from pdxk_fetch_generation import (
    CAPTURE_DIR,
    _capture_bundle,
    captured_selector,
    install_generation,
    preflight_generation,
)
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


def _record_bytes(value: dict) -> bytes:
    return (grounding._canonical_json(value) + "\n").encode("utf-8")


def _write(path: Path, value: dict) -> None:
    grounding._atomic_bytes(path, _record_bytes(value))


def _run(entry, *flags: str, **options: str | Path | int) -> None:
    argv = list(flags)
    for name, value in options.items():
        argv.extend(["--" + name.replace("_", "-"), str(value)])
    if entry(argv) != 0:
        raise ValueError(f"{entry.__module__} failed")


def _install_bound_input(path: Path, raw: bytes) -> None:
    if path.is_symlink():
        raise ValueError(f"unexpected symlink at {path}")
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError(f"existing input differs from verified replay: {path}")
        return
    grounding._atomic_bytes(path, raw)


def replay_selection(candidate_id: str) -> None:
    """Rerun the selector locally and preserve the exact manifest bound at acquisition."""
    archived = captured_selector()
    historical = json.loads(archived)
    queue = STAGE / "candidates.jsonl"
    with TemporaryDirectory(dir=STAGE) as scratch:
        selected = Path(scratch) / "selected.jsonl"
        manifest = Path(scratch) / "selector.json"
        _run(
            selector.main,
            "--apply",
            queue=queue,
            batch=BATCH,
            batch_id=BATCH,
            max_records=1,
            out=selected,
            manifest_json=manifest,
            manifest_tsv=STAGE / "selector.tsv",
        )
        current = json.loads(manifest.read_bytes())
        # The selector records the queue path as invoked. Verify the current locator,
        # compare the remaining fields and keep the acquisition manifest byte-for-byte.
        if current.pop("queue") != str(queue):
            raise ValueError("selector source ledger differs from the local candidate path")
        historical.pop("queue")
        if grounding._canonical_json(current) != grounding._canonical_json(historical):
            raise ValueError("local selection differs from the captured selector manifest")
        rows = grounding._read_jsonl(selected)
        if len(rows) != 1 or rows[0]["candidate_id"] != candidate_id:
            raise ValueError("selector did not retain the unique PDXK candidate")
        _install_bound_input(STAGE / "selected.jsonl", selected.read_bytes())
        _install_bound_input(STAGE / "selector.json", archived)


def _reference_site_evidence(
    source_root: Path, receipt_root: Path, reference: dict, *, install: bool
) -> dict:
    from pdxk_verified_receipt import (
        build_verified_receipt,
        expected_evidence,
        receipt_bytes,
        receipt_digest,
        receipt_path,
        verify_evidence,
    )

    receipt, mapping = build_verified_receipt(source_root, reference)
    path = receipt_path(receipt_root, receipt_digest(receipt))
    if install:
        # The receipt contains provider-specific shells. In this project keep writable
        # artifacts in the existing private staging locations.
        if path.is_relative_to(ROOT) and not any(
            path.is_relative_to(base)
            for base in (ROOT / ".temp", ROOT / "reports/uniprot-grounding")
        ):
            raise ValueError("choose a private receipt root outside tracked project data")
        _install_bound_input(path, receipt_bytes(receipt))
    evidence = expected_evidence(receipt, mapping)
    verify_evidence(
        evidence, source_root=source_root, receipt_root=receipt_root, reference=reference
    )
    return evidence


def resolve(
    candidate: dict,
    mapping: dict,
    *,
    source_root: Path | None = None,
    receipt_root: Path | None = None,
) -> dict:
    """Use the normal selector, historical UniProt fetch generation, and resolver."""
    replay_selection(candidate["candidate_id"])
    selected = STAGE / "selected.jsonl"
    manifest = STAGE / "selector.json"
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
    _install_bound_input(plan, buffer.getvalue().encode("utf-8"))
    install_generation(STAGE)
    resolver_roots = {}
    portable_evidence = None
    if receipt_root is not None:
        if source_root is None:
            raise ValueError("verified receipt replay requires both roots")
        (fetched,) = grounding._read_jsonl(registry)
        reference = grounding._staged_reference(fetched)
        portable_evidence = _reference_site_evidence(
            source_root, receipt_root, reference, install=True
        )
        resolver_roots = {"pdxk_source_root": source_root, "pdxk_receipt_root": receipt_root}
    resolved = STAGE / "resolved.jsonl"
    proteins = STAGE / "qualified-proteins.jsonl"
    evidence = STAGE / "qualified-evidence.jsonl"
    _run(
        grounding.main,
        "resolve",
        "--replace-staging-outputs",
        **common,
        **resolver_roots,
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
    if portable_evidence is None:
        matches = (
            result["qualification_status"] == "REJECTED"
            and result["reasons"] == [f"invalid:sifts_grounding_evidence:{expected_gate}"]
            and candidate["staging_validation_findings"] == [expected_gate]
            and not qualified_proteins
            and not qualified_evidence
        )
        proof = {}
    else:
        matches = (
            result["qualification_status"] == "QUALIFIED"
            and not result["reasons"]
            and qualified_proteins == [reference]
            and qualified_evidence == [portable_evidence]
            and result["grounding_evidence"] == portable_evidence
            and result["trait_occurrence"]["source_evidence_id"] == portable_evidence["evidence_id"]
        )
        proof = {
            "qualified_evidence_id": portable_evidence["evidence_id"],
            "receipt_sha256": portable_evidence["provider_entry_sha256"],
        }
    if not matches:
        raise ValueError(f"unexpected canary disposition; inspect {resolved}: {result['reasons']}")
    return {
        **proof,
        "candidate_id": result["candidate_id"],
        "mapping_id": mapping["mapping_id"],
        "proposed_evidence_id": candidate["proposed_evidence_id"],
        "semantic_findings": []
        if portable_evidence is not None
        else candidate["staging_validation_findings"],
        "qualification_status": result["qualification_status"],
        "reasons": result["reasons"],
        "resolution_digest": result["resolution_digest"],
        "fetch_receipt_id": json.loads(receipt.read_text())["receipt_id"],
        "crosswalk_sha256": file_sha256(STAGE / "crosswalk.json"),
        "qualified_proteins": len(qualified_proteins),
        "qualified_evidence": len(qualified_evidence),
    }


def _verified_resolution_row(stage: Path, disposition: dict) -> dict:
    (resolved,) = grounding._read_jsonl(stage / "resolved.jsonl")
    if (
        resolved.get("candidate_id") != disposition["candidate_id"]
        or resolved.get("qualification_status") != disposition["qualification_status"]
        or resolved.get("resolution_digest") != grounding._resolution_digest(resolved)
        or resolved["resolution_digest"] != disposition["resolution_digest"]
    ):
        raise ValueError("persisted resolution differs from the PDXK disposition")
    return resolved


def _verify_qualified_stage(
    stage: Path, source_root: Path, receipt_root: Path, disposition: dict, resolved: dict
) -> None:
    fetched = json.loads(_capture_bundle(CAPTURE_DIR)["fetched-protein.jsonl"].raw)
    reference = grounding._staged_reference(fetched)
    expected = _reference_site_evidence(source_root, receipt_root, reference, install=False)
    if (
        grounding._read_jsonl(stage / "qualified-proteins.jsonl") != [reference]
        or grounding._read_jsonl(stage / "qualified-evidence.jsonl") != [expected]
        or resolved.get("grounding_evidence") != expected
        or resolved.get("trait_occurrence", {}).get("source_evidence_id") != expected["evidence_id"]
        or resolved.get("qualification_status") != "QUALIFIED"
        or expected["evidence_id"] != disposition["qualified_evidence_id"]
        or expected["provider_entry_sha256"] != disposition["receipt_sha256"]
    ):
        raise ValueError(
            "persisted qualified staging differs from the verified reference observation"
        )


def verified_review_resolution(
    stage: Path,
    disposition: dict,
    *,
    source_root: Path | None = None,
    receipt_root: Path | None = None,
) -> dict:
    """Read the digest-bound resolution and verify the exact native unadjudicated template."""
    if (source_root is None) != (receipt_root is None):
        raise ValueError("supply both private PDXK roots")
    if source_root is None and disposition.get("qualification_status") == "QUALIFIED":
        raise ValueError("qualified PDXK review requires both private roots")
    resolved = _verified_resolution_row(stage, disposition)
    if source_root is not None:
        _verify_qualified_stage(stage, source_root, receipt_root, disposition, resolved)
    expected_review = grounding.render_review_tsv([resolved], interpro={}).encode("utf-8")
    if (stage / "review.tsv").read_bytes() != expected_review:
        raise ValueError("review template differs from the unadjudicated PDXK resolution")
    return resolved


def _project_crosswalk(directory: Path) -> tuple[dict, dict, dict]:
    reference = read_reference()
    mapping = build_mapping(directory, reference)
    candidate = propose(mapping, STAGE / "mapping.jsonl", reference)
    return mapping, candidate, crosswalk(directory, reference, mapping, candidate)


def _lock_stage(stage: Path, stack: ExitStack) -> int:
    """Create and lock the private stage through direct directory descriptors."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parent = os.open(stage.anchor, flags)
    stack.callback(os.close, parent)
    for component in stage.parts[1:]:
        try:
            child = os.open(component, flags, dir_fd=parent)
        except FileNotFoundError:
            try:
                os.mkdir(component, mode=0o700, dir_fd=parent)
            except FileExistsError:
                pass  # A concurrent stager may have created the directory.
            child = os.open(component, flags, dir_fd=parent)
        stack.callback(os.close, child)
        parent = child
    lock = os.open(
        ".lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=parent
    )
    stack.callback(os.close, lock)
    if not stat.S_ISREG(os.fstat(lock).st_mode):
        raise ValueError("expected a regular PDXK stage lock")
    fcntl.flock(lock, fcntl.LOCK_EX)
    return parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument(
        "--pdxk-receipt-root",
        type=Path,
        help="existing private directory for content-addressed reference-site receipts",
    )
    parser.add_argument("--apply", action="store_true", help="write private staging artifacts")
    parser.add_argument(
        "--fetch",
        action="store_true",
        help="compatibility flag: --apply now replays the retained O00764 generation offline",
    )
    args = parser.parse_args(argv)
    if args.fetch and not args.apply:
        parser.error("--fetch requires --apply")
    try:
        with ExitStack() as stack:
            marker = STAGE / "disposition.json"
            if args.apply:
                stage_fd = _lock_stage(STAGE, stack)
                # Every applied run invalidates the prior disposition before reading its inputs.
                try:
                    os.unlink(marker.name, dir_fd=stage_fd)
                except FileNotFoundError:
                    pass
                preflight_generation(STAGE)
            directory = (
                args.evidence_dir.resolve()
                if args.pdxk_receipt_root is None
                else args.evidence_dir.absolute()
            )
            roots = {}
            if args.pdxk_receipt_root is not None:
                roots = {
                    "source_root": directory,
                    "receipt_root": args.pdxk_receipt_root.absolute(),
                }
            mapping, candidate, joined = _project_crosswalk(directory)
            if not args.apply:
                if roots:
                    fetched = json.loads(_capture_bundle(CAPTURE_DIR)["fetched-protein.jsonl"].raw)
                    proof = _reference_site_evidence(
                        **roots, reference=grounding._staged_reference(fetched), install=False
                    )
                    joined = {
                        **joined,
                        "verified_reference_evidence_id": proof["evidence_id"],
                        "receipt_sha256": proof["provider_entry_sha256"],
                    }
                print(json.dumps(joined, indent=2))
                return 0
            _write(STAGE / "inputs.json", {"evidence_dir": str(directory)})
            _write(STAGE / "mapping.jsonl", mapping)
            _write(STAGE / "candidates.jsonl", candidate)
            _write(STAGE / "crosswalk.json", joined)
            disposition = resolve(candidate, mapping, **roots)
            # The resolver checks its evidence row separately from the staged variant crosswalk.
            _, _, verified = _project_crosswalk(directory)
            staged = (STAGE / "crosswalk.json").read_bytes()
            if staged != _record_bytes(verified):
                raise ValueError("staged crosswalk differs from replay of the pinned sources")
            for key in ("candidate_id", "mapping_id", "proposed_evidence_id"):
                if disposition.get(key) != verified[key]:
                    raise ValueError(f"disposition {key} differs from the verified crosswalk")
            if disposition.get("crosswalk_sha256") != hashlib.sha256(staged).hexdigest():
                raise ValueError("disposition digest differs from the verified crosswalk")
            verified_review_resolution(STAGE, disposition, **roots)
            _write(marker, disposition)
            print(json.dumps(disposition, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
