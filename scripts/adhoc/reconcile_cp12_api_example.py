"""Reconcile one historical CP12-1 example with a separately dated UniProt capture (#1623, 2026-12-13).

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

from cp12_api_evidence import (
    BASE_RECORD_SHA256, PROTEIN_ID, RECORD_PATH, TRAIT_ID, build_receipt, receipt_bytes,
)

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from plant_registry_link_apply import PIN_FIELDS, apply_dated_api_link, render_dated_api_link  # noqa: E402

# The July record is also present in main history when the pilot stack is squashed.
ORIGINAL_BLOB = "56ab30db44f177aaade96a37f71b0c5f273563b2"


def git_blob(root, spec):
    result = subprocess.run(["git", "-C", str(root), "cat-file", "blob", spec], capture_output=True)
    if result.returncode:
        raise ValueError(f"missing required Git object: {spec}")
    return result.stdout


def receipt_location(raw):
    # GitHub's blob URL survives branch deletion or squash as long as this
    # receipt is in the tree. The public filename also carries its SHA-256.
    sha256 = hashlib.sha256(raw).hexdigest()
    oid = hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw, usedforsecurity=False).hexdigest()
    return (Path("data/provenance/sequence_observations") / f"{sha256}.json",
            f"https://api.github.com/repos/CultureBotAI/proteintraitsmech/git/blobs/{oid}")


def reconcile(root, receipt, apply):
    raw = receipt_bytes(receipt)
    relative, citation = receipt_location(raw)
    path = root / RECORD_PATH
    artifact = root / relative
    if path.resolve() != path or artifact.resolve() != artifact:
        raise ValueError("expected regular repository paths for the record and public receipt")
    if artifact.read_bytes() != raw or git_blob(root, f"HEAD:{relative}") != raw:
        raise ValueError("the public receipt must match the native capture and its committed bytes")
    before = git_blob(root, ORIGINAL_BLOB)
    if hashlib.sha256(before).hexdigest() != BASE_RECORD_SHA256:
        raise ValueError("historical CP12 record checksum differs")
    pins = {key: receipt["registry_reference"][key] for key in PIN_FIELDS}
    expected = render_dated_api_link(before, TRAIT_ID, PROTEIN_ID, pins, citation).encode("utf-8")
    current = path.read_bytes()
    writes = 0
    if current == expected:
        status = "already_linked"
    elif current == before:
        status = "eligible"
        if apply:
            apply_dated_api_link(path, before, TRAIT_ID, PROTEIN_ID, pins, citation)
            status, writes = "linked", 1
    else:
        raise ValueError("current CP12 record differs from the frozen original and verified installation")
    if writes and path.read_bytes() != expected:
        raise ValueError("installed CP12 record differs from the verified sequence link")
    return {"trait": TRAIT_ID, "protein": PROTEIN_ID, "status": status, "writes": writes,
            "receipt": relative.as_posix(), "citation": citation,
            "sequence_reference": pins, "source_release": receipt["source"]["uniprot_release"],
            "before_sha256": BASE_RECORD_SHA256, "expected_linked_sha256": hashlib.sha256(expected).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body", required=True, type=Path, help="original UniProt O22914.json")
    parser.add_argument("--headers", required=True, type=Path, help="headers from the same HTTP response")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--emit-receipt", action="store_true", help="write the verified public receipt to stdout")
    mode.add_argument("--apply", action="store_true", help="install the one eligible sequence link")
    args = parser.parse_args()
    receipt = build_receipt(args.body.read_bytes(), args.headers.read_bytes(),
                            ROOT / "data/grounding/protein_registry.jsonl")
    if args.emit_receipt:
        sys.stdout.buffer.write(receipt_bytes(receipt))
    else:
        print(json.dumps(reconcile(ROOT, receipt, args.apply), sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
