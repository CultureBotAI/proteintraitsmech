"""Stage one verified human PDXK variant/site intersection for issue #1393."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, redirect_stdout
import fcntl
import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from build_ecod_sifts_candidates import AA3_TO_1, file_sha256
import fetch_uniprot_registry as fetch
import ground_uniprot_examples as grounding
from pdxk_candidate import propose
from pdxk_fetch_generation import captured_selector, install_generation, preflight_generation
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


def resolve(candidate: dict, mapping: dict) -> dict:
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


def _project_crosswalk(directory: Path) -> tuple[dict, dict, dict]:
    reference = read_reference()
    mapping = build_mapping(directory, reference)
    candidate = propose(mapping, STAGE / "mapping.jsonl", reference)
    return mapping, candidate, crosswalk(directory, reference, mapping, candidate)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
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
                STAGE.mkdir(parents=True, exist_ok=True)
                lock = stack.enter_context((STAGE / ".lock").open("a"))
                fcntl.flock(lock, fcntl.LOCK_EX)
                # Every applied run invalidates the prior disposition before reading its inputs.
                marker.unlink(missing_ok=True)
                preflight_generation(STAGE)
            directory = args.evidence_dir.resolve()
            mapping, candidate, joined = _project_crosswalk(directory)
            if not args.apply:
                print(json.dumps(joined, indent=2))
                return 0
            _write(STAGE / "inputs.json", {"evidence_dir": str(directory)})
            _write(STAGE / "mapping.jsonl", mapping)
            _write(STAGE / "candidates.jsonl", candidate)
            _write(STAGE / "crosswalk.json", joined)
            disposition = resolve(candidate, mapping)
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
            _write(marker, disposition)
            print(json.dumps(disposition, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
