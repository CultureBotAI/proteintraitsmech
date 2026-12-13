"""Reconcile one historical Arabidopsis Pfam example using a dated UniProt capture (#1623, 2026-12-13).

Read the original HTTP response and headers, the tracked PTM registry, and the
historical trait record. Emit the public source receipt or a dry-run result.
--apply installs the checked sequence link after the receipt is committed.
"""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import yaml

from cp12_api_evidence import TARGETS, TRAIT_ID, build_receipt, receipt_bytes

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from plant_registry_link_apply import PIN_FIELDS, apply_dated_api_link, render_dated_api_link  # noqa: E402

# The July record is also present in main history when the pilot stack is squashed.
ORIGINAL_BLOB = TARGETS[TRAIT_ID].blob
RECORD_PATH = TARGETS[TRAIT_ID].path
BASE_RECORD_SHA256 = TARGETS[TRAIT_ID].sha256
PROTEIN_ID = f"UniProtKB:{TARGETS[TRAIT_ID].accession}"


def git_blob(root, spec):
    result = subprocess.run(["git", "-C", str(root), "cat-file", "blob", spec], capture_output=True)
    if result.returncode:
        raise ValueError(f"missing required Git object: {spec}")
    return result.stdout


def historical_bytes(root, target):
    before = git_blob(root, target.blob)
    if hashlib.sha256(before).hexdigest() != target.sha256:
        raise ValueError(f"{target.path}: historical record checksum differs")
    # The commit can disappear after squash or be omitted by a shallow checkout.
    # When present it must identify this exact original at the specified path.
    base = subprocess.run(["git", "-C", str(root), "cat-file", "-t", target.base], capture_output=True)
    if base.returncode == 0:
        if base.stdout.strip() != b"commit" or git_blob(root, f"{target.base}:{target.path}") != before:
            raise ValueError(f"{target.path}: historical commit and blob differ")
    return before


def receipt_location(raw):
    # GitHub's blob URL survives branch deletion or squash as long as this
    # receipt is in the tree. The public filename also carries its SHA-256.
    sha256 = hashlib.sha256(raw).hexdigest()
    oid = hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw, usedforsecurity=False).hexdigest()
    return (Path("data/provenance/sequence_observations") / f"{sha256}.json",
            f"https://api.github.com/repos/CultureBotAI/proteintraitsmech/git/blobs/{oid}")


def reconcile(root, receipt, apply, trait=TRAIT_ID):
    target = TARGETS[trait]
    protein = f"UniProtKB:{target.accession}"
    history = receipt["historical_example"]
    observed = receipt["observation"]
    xref = observed["cross_reference"]
    if (history["trait_id"] != trait or history["protein_id"] != protein or history["base_commit"] != target.base
            or history["record_path"] != target.path or history["record_sha256"] != target.sha256
            or observed["trait_id"] != trait or observed["protein_id"] != protein
            or f"{xref['database']}:{xref['id']}" != trait or receipt["registry_reference"]["protein_id"] != protein):
        raise ValueError("verified receipt does not match selected trait, historical record and protein")
    raw = receipt_bytes(receipt)
    relative, citation = receipt_location(raw)
    path = root / target.path
    artifact = root / relative
    if path.resolve() != path or artifact.resolve() != artifact:
        raise ValueError("expected regular repository paths for the record and public receipt")
    if artifact.read_bytes() != raw or git_blob(root, f"HEAD:{relative}") != raw:
        raise ValueError("the public receipt must match the native capture and its committed bytes")
    before = historical_bytes(root, target)
    original, = [e for e in yaml.safe_load(before)["canonical_examples"] if e["protein_id"] == protein]
    if (original["source"] != history["source"] or original["fetched_at"] != history["fetched_at"]
            or original["taxon_id"] != observed["taxon_id"] or original["reviewed"] is not True
            or original["sequence_length"] != receipt["registry_reference"]["sequence_length"]):
        raise ValueError(f"{trait}: verified receipt differs from the historical example")
    pins = {key: receipt["registry_reference"][key] for key in PIN_FIELDS}
    expected = render_dated_api_link(before, trait, protein, pins, citation).encode("utf-8")
    current = path.read_bytes()
    writes = 0
    if current == expected:
        status = "already_linked"
    elif current == before:
        status = "eligible"
        if apply:
            apply_dated_api_link(path, before, trait, protein, pins, citation)
            status, writes = "linked", 1
    else:
        raise ValueError(f"{trait}: current record differs from the frozen original and verified installation")
    if writes and path.read_bytes() != expected:
        raise ValueError(f"{trait}: installed record differs from the verified sequence link")
    return {"trait": trait, "protein": protein, "status": status, "writes": writes,
            "receipt": relative.as_posix(), "citation": citation,
            "sequence_reference": pins, "source_release": receipt["source"]["uniprot_release"],
            "before_sha256": target.sha256, "expected_linked_sha256": hashlib.sha256(expected).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trait", choices=TARGETS, default=TRAIT_ID, help="one historical Pfam trait")
    parser.add_argument("--body", required=True, type=Path, help="original UniProt entry JSON for this trait")
    parser.add_argument("--headers", required=True, type=Path, help="headers from the same HTTP response")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--emit-receipt", action="store_true", help="write the verified public receipt to stdout")
    mode.add_argument("--apply", action="store_true", help="install the one eligible sequence link")
    args = parser.parse_args()
    receipt = build_receipt(args.body.read_bytes(), args.headers.read_bytes(),
                            ROOT / "data/grounding/protein_registry.jsonl", args.trait)
    if args.emit_receipt:
        sys.stdout.buffer.write(receipt_bytes(receipt))
    else:
        print(json.dumps(reconcile(ROOT, receipt, args.apply, args.trait), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
