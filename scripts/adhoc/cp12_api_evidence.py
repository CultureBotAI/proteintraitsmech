"""Build dated Arabidopsis API evidence receipts for #1623 (2026-12-13).

Inputs are the original UniProt JSON, saved HTTP headers and frozen PTM registry.
The public receipt identifies the native response, existing example and reference
sequence without copying the complete provider entry.
"""

from dataclasses import dataclass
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


@dataclass(frozen=True)
class Capture:
    accession: str
    retrieved_at: str
    http_date: str
    entry_version: int
    length: int
    sequence_sha256: str
    body_sha256: str
    headers_sha256: str

    @property
    def protein_id(self):
        return f"UniProtKB:{self.accession}"


@dataclass(frozen=True)
class Target:
    accession: str
    base: str
    path: str
    blob: str
    sha256: str


STARCH_BASE = "d258b44acc4b26a80d39151c0c722a8fd0133b13"
TARGETS = {
    TRAIT_ID: Target("O22914", BASE, RECORD_PATH, "56ab30db44f177aaade96a37f71b0c5f273563b2", BASE_RECORD_SHA256),
    "Pfam:PF13692": Target("F4IAG2", STARCH_BASE, "data/traits/sequence/domain/pfam/glyco-trans-1-4-pf13692.yaml",
                           "a5755b38e2813d589655409c3941255668c38c9a",
                           "b480e61f71ac52d8275b84ab87be0794fa58de4675d004e5338c3ef9a2495ae5"),
    "Pfam:PF16760": Target("F4IAG2", STARCH_BASE, "data/traits/sequence/family/pfam/cbm53-pf16760.yaml",
                           "f30d4137b690bde3ccf3b57b6e142c9aa4ce0529",
                           "fff360a9267532f4cf09e5a6b3fcc0b617a604bff221d7c2e781a77b66361b08"),
}
CAPTURES = {
    "O22914": Capture("O22914", RETRIEVED_AT, "Sun, 13 Dec 2026 08:50:31 GMT", 130, 124,
                      SEQUENCE_SHA256, BODY_SHA256, HEADERS_SHA256),
    "F4IAG2": Capture("F4IAG2", "2026-12-13T09:56:15Z", "Sun, 13 Dec 2026 09:56:15 GMT", 87, 1042,
                      "8a315b15d837278175345940a5433d4f4c4ca452e87fb50104e3675401fe11e9",
                      "51ec71fbea0a4ba67877eed339b8aef2963bae945a0710622ce68ba4d5e92e12",
                      "6c20a137f2c7014569f4dc569e8d894c2d2ea049be79f3f0b1a08ae28d41cd2c"),
}


def receipt_bytes(receipt: dict) -> bytes:
    """Stable, readable JSON encoding used for both the file and its content digest."""
    return (json.dumps(receipt, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")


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
    check(equal_json(audit["entryVersion"], capture.entry_version) and equal_json(audit["sequenceVersion"], 1),
          "unexpected source entry or sequence version")
    residues = sequence["value"]
    check(isinstance(residues, str) and equal_json(sequence["length"], capture.length) and len(residues) == capture.length
          and digest(residues.encode("ascii")) == capture.sequence_sha256, "unexpected source sequence")
    family_id = trait.split(":")[1]
    family = [xref for xref in entry["uniProtKBCrossReferences"]
              if xref["database"] == "Pfam" and xref["id"] == family_id]
    check(len(family) == 1, f"expected exactly one Pfam {family_id} cross-reference")

    indexed = indexed_lines(registry_path, "protein_id", {capture.protein_id}, REGISTRY_SHA256)
    check(capture.protein_id in indexed, f"{capture.protein_id} absent from frozen registry")
    ref, line, row_hash = indexed[capture.protein_id]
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
