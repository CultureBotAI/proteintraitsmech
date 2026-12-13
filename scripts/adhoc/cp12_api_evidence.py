"""Build the dated CP12-1 evidence receipt for #1623 (2026-12-13).

Inputs are the original UniProt JSON, saved HTTP headers and frozen PTM registry.
The public receipt identifies the native response, existing example and reference
sequence without copying the complete provider entry.
"""

from email.parser import BytesHeaderParser
import json
from pathlib import Path

from verify_plant_carbon_evidence import check, digest, equal_json, indexed_lines


BASE = "052b53558a0208ebdf4ccb12d3af3b2c64eb6b0b"
RECORD_PATH = "data/traits/sequence/family/pfam/cp12-pf02672.yaml"
BASE_RECORD_SHA256 = "0da6851b8d4e25740e6089cacfe9d9e4c6a060c58ecef78439bc89ecc9923f8f"
TRAIT_ID = "Pfam:PF02672"
PROTEIN_ID = "UniProtKB:O22914"
BODY_SHA256 = "d406531f5690a2dd007aad58922f492d3c1a9e1d7703647fd791d20e18f0eb21"
HEADERS_SHA256 = "f21c13328a5996530e60a29ab87488796fac2deabf263ea1b06d1f5fab180e2c"
REGISTRY_SHA256 = "beca7bd5768ef4727a42bb0e33eeb288dfc835feb00a44041bb2196a96f3d4db"
SEQUENCE_SHA256 = "cb2395b2914b1f523645f4c0d3c7c24e3d9d52a98c8fcc26860f62503cf53533"
# Acquisition time recorded with the original HTTP transfer, independently of the HTTP Date.
RETRIEVED_AT = "2026-12-13T08:50:31Z"


def receipt_bytes(receipt: dict) -> bytes:
    """Stable, readable JSON encoding used for both the file and its content digest."""
    return (json.dumps(receipt, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


def build_receipt(body: bytes, headers: bytes, registry_path: Path) -> dict:
    """Return the one-record receipt after authenticating all three input streams."""
    check(digest(body) == BODY_SHA256, "unexpected UniProt response body SHA-256")
    check(digest(headers) == HEADERS_SHA256, "unexpected UniProt HTTP headers SHA-256")
    status, _, fields = headers.partition(b"\r\n")
    check(status.split() == [b"HTTP/2", b"200"], "expected successful UniProt response")
    parsed = BytesHeaderParser().parsebytes(fields)
    for name, value in {
        "content-type": "application/json",
        "date": "Sun, 13 Dec 2026 08:50:31 GMT",
        "x-uniprot-release": "2026_04",
        "x-uniprot-release-date": "04-November-2026",
    }.items():
        check(parsed.get_all(name) == [value], f"unexpected response header {name}")

    entry = json.loads(body)
    check(entry["primaryAccession"] == "O22914" and entry["entryType"] == "UniProtKB reviewed (Swiss-Prot)",
          "expected reviewed primary accession O22914")
    organism, audit, sequence = entry["organism"], entry["entryAudit"], entry["sequence"]
    check(equal_json(organism["taxonId"], 3702) and organism["scientificName"] == "Arabidopsis thaliana",
          "unexpected source organism")
    check(equal_json(audit["entryVersion"], 130) and equal_json(audit["sequenceVersion"], 1),
          "unexpected source entry or sequence version")
    residues = sequence["value"]
    check(isinstance(residues, str) and equal_json(sequence["length"], 124) and len(residues) == 124
          and digest(residues.encode("ascii")) == SEQUENCE_SHA256, "unexpected source sequence")
    family = [xref for xref in entry["uniProtKBCrossReferences"]
              if xref["database"] == "Pfam" and xref["id"] == "PF02672"]
    check(len(family) == 1, "expected exactly one Pfam PF02672 cross-reference")

    indexed = indexed_lines(registry_path, "protein_id", {PROTEIN_ID}, REGISTRY_SHA256)
    check(PROTEIN_ID in indexed, "CP12-1 absent from frozen registry")
    ref, line, row_hash = indexed[PROTEIN_ID]
    expected = {"protein_id": PROTEIN_ID, "reviewed": True, "taxon_id": "NCBITaxon:3702",
                "uniprot_release": "2026_03", "sequence_version": audit["sequenceVersion"],
                "sequence_length": sequence["length"], "sequence_sha256": SEQUENCE_SHA256}
    check(equal_json({key: ref.get(key) for key in expected}, expected) and ref["sequence"] == residues,
          "source and frozen registry sequence or identity disagree")

    return {
        "observation": {"trait_id": TRAIT_ID, "protein_id": PROTEIN_ID, "taxon_id": ref["taxon_id"],
                        "scope": "protein_family_membership", "cross_reference": family[0]},
        "source": {
            "provider": "UniProt Consortium", "dataset": "UniProtKB/Swiss-Prot",
            "url": "https://rest.uniprot.org/uniprotkb/O22914.json", "catalog_id": "source:uniprot:O22914-json",
            "retrieved_at": RETRIEVED_AT, "uniprot_release": parsed["x-uniprot-release"],
            "release_date": "2026-11-04", "entry_version": audit["entryVersion"],
            "sequence_version": audit["sequenceVersion"], "sequence_length": sequence["length"],
            "sequence_sha256": SEQUENCE_SHA256, "body_sha256": BODY_SHA256, "headers_sha256": HEADERS_SHA256,
            "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
        },
        "registry_reference": {**expected, "registry_sha256": REGISTRY_SHA256,
                               "registry_line": line, "registry_row_sha256": row_hash},
        "historical_example": {
            "base_commit": BASE, "record_path": RECORD_PATH, "record_sha256": BASE_RECORD_SHA256,
            "trait_id": TRAIT_ID, "protein_id": PROTEIN_ID, "source": "UNIPROTKB_API",
            "fetched_at": "2026-07-03", "historical_response_verified": False,
        },
    }
