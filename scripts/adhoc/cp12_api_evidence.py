"""Build dated Arabidopsis API evidence receipts for #1623 (2026-12-13).

Inputs are the original UniProt JSON, saved HTTP headers and live PTM registry.
After registry growth, replay uses the frozen registry blob for source line numbers.
The public receipt identifies the native response, existing example and reference
sequence without copying the complete provider entry.
"""

from email.parser import BytesHeaderParser
from io import BytesIO
import json
from pathlib import Path
import subprocess

from dated_pfam_manifest import load_manifest
from verify_plant_carbon_evidence import check, digest, equal_json


TRAIT_ID = "Pfam:PF02672"  # Preserve the original CLI and API default.
REGISTRY_SHA256 = "beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db"
REGISTRY_BLOB = "b7abfb05fa814047be0535ec759e9c4c3e72046b"
CAPTURES, TARGETS = load_manifest()


def receipt_bytes(receipt: dict) -> bytes:
    """Stable, readable JSON encoding used for both the file and its content digest."""
    return (json.dumps(receipt, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def registry_carriers(raw: bytes, proteins: set[str]) -> dict:
    """Require one row per requested accession and retain its exact JSONL digest."""
    found = {}
    for number, line in enumerate(BytesIO(raw), 1):
        row = json.loads(line)
        protein = row["protein_id"]
        if protein in proteins:
            check(protein not in found, f"{protein}: duplicate registry carrier")
            found[protein] = (row, number, digest(line))
    check(found.keys() == proteins, f"missing registry carriers: {sorted(proteins - found.keys())}")
    return found


def _frozen_registry_bytes() -> bytes:
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        ["git", "--no-replace-objects", "-C", str(root), "cat-file", "blob", REGISTRY_BLOB],
        capture_output=True,
    )
    check(result.returncode == 0, f"native replay needs frozen registry blob {REGISTRY_BLOB} from full history")
    return result.stdout


def _receipt_carrier(path: Path, protein: str):
    """Keep the original line number and digest while checking the live carrier (#1880)."""
    live = path.read_bytes()
    current = registry_carriers(live, {protein})[protein]
    if digest(live) == REGISTRY_SHA256:
        return current
    frozen = _frozen_registry_bytes()
    check(digest(frozen) == REGISTRY_SHA256, "frozen registry hash differs")
    original = registry_carriers(frozen, {protein})[protein]
    check(current[2] == original[2], f"{protein}: live registry carrier changed")
    return original


def build_receipt(body: bytes, headers: bytes, registry_path: Path, trait: str = TRAIT_ID) -> dict:
    """Return the one-record receipt after authenticating all three input streams."""
    check(trait in TARGETS, "unknown dated API target")
    target = TARGETS[trait]
    capture = CAPTURES[target.accession]
    check(digest(body) == capture.body_sha256, "unexpected UniProt response body SHA-256")
    check(digest(headers) == capture.headers_sha256, "unexpected UniProt HTTP headers SHA-256")
    status, _, fields = headers.partition(b"\r\n")
    check(status.split() == [b"HTTP/2", b"200"], "expected successful UniProt response")
    parsed = BytesHeaderParser().parsebytes(fields)
    for name, value in {
        "content-type": "application/json",
        "date": capture.http_date,
        "x-uniprot-release": "2026_04",
        "x-uniprot-release-date": "04-November-2026",
    }.items():
        check(parsed.get_all(name) == [value], f"unexpected response header {name}")

    entry = json.loads(body)
    check(entry["primaryAccession"] == capture.accession and entry["entryType"] == "UniProtKB reviewed (Swiss-Prot)",
          f"expected reviewed primary accession {capture.accession}")
    organism, audit, sequence = entry["organism"], entry["entryAudit"], entry["sequence"]
    check(equal_json(organism["taxonId"], 3702) and organism["scientificName"] == "Arabidopsis thaliana",
          "unexpected source organism")
    check(equal_json(audit["entryVersion"], capture.entry_version)
          and equal_json(audit["sequenceVersion"], capture.sequence_version),
          "unexpected source entry or sequence version")
    residues = sequence["value"]
    check(isinstance(residues, str) and equal_json(sequence["length"], capture.length) and len(residues) == capture.length
          and digest(residues.encode("ascii")) == capture.sequence_sha256, "unexpected source sequence")
    family_id = trait.split(":")[1]
    family = [xref for xref in entry["uniProtKBCrossReferences"]
              if xref["database"] == "Pfam" and xref["id"] == family_id]
    check(len(family) == 1, f"expected exactly one Pfam {family_id} cross-reference")

    ref, line, row_hash = _receipt_carrier(registry_path, capture.protein_id)
    expected = {"protein_id": capture.protein_id, "reviewed": True, "taxon_id": "NCBITaxon:3702",
                "uniprot_release": "2026_03", "sequence_version": audit["sequenceVersion"],
                "sequence_length": sequence["length"], "sequence_sha256": capture.sequence_sha256}
    check(equal_json({key: ref.get(key) for key in expected}, expected) and ref["sequence"] == residues,
          "source and frozen registry sequence or identity disagree")

    return {
        "observation": {"trait_id": trait, "protein_id": capture.protein_id, "taxon_id": ref["taxon_id"],
                        "scope": "protein_family_membership", "cross_reference": family[0]},
        "source": {
            "provider": "UniProt Consortium", "dataset": "UniProtKB/Swiss-Prot",
            "url": f"https://rest.uniprot.org/uniprotkb/{capture.accession}.json",
            "catalog_id": f"source:uniprot:{capture.accession}-json",
            "retrieved_at": capture.retrieved_at, "uniprot_release": parsed["x-uniprot-release"],
            "release_date": "2026-11-04", "entry_version": audit["entryVersion"],
            "sequence_version": audit["sequenceVersion"], "sequence_length": sequence["length"],
            "sequence_sha256": capture.sequence_sha256, "body_sha256": capture.body_sha256,
            "headers_sha256": capture.headers_sha256,
            "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        },
        "registry_reference": {**expected, "registry_sha256": REGISTRY_SHA256,
                               "registry_line": line, "registry_row_sha256": row_hash},
        "historical_example": {
            "base_commit": target.base, "record_path": target.path, "record_sha256": target.sha256,
            "trait_id": trait, "protein_id": capture.protein_id, "source": "UNIPROTKB_API",
            "fetched_at": "2026-07-03", "historical_response_verified": False,
        },
    }
