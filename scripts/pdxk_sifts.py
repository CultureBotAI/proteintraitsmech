"""Replay the provider-assigned protein-donor positions of the human PDXK site in PDB 4EN4."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
import hashlib
import json
from pathlib import Path

from build_ecod_sifts_candidates import (
    AA3_TO_1,
    SiftsResidue,
    _manifest_entry,
    canonical_json,
    load_sifts_xml,
    mapping_entry_sha256,
)
from pdxk_metalpdb import read_metalpdb
from validate_uniprot_grounding import validate_protein_reference

PROTEIN = "UniProtKB:O00764"
REGISTRY = Path(__file__).resolve().parents[1] / "data/grounding/protein_registry.jsonl"


SIFTS_SHA256 = "b2aa96ac07335ba0858f2ba344ec0881e4b5be0fdc4b61edd635e4a9c47238a9"
HISTORICAL_SIFTS = (
    Path(__file__).resolve().parents[1]
    / "data/grounding_snapshots/pdxk-4en4/sifts-2026-11-30/4en4.xml.gz"
)


def map_protein_donors(
    xml_path: Path,
    reference: dict,
    protein_donors: Iterable[tuple[str, int, str | None, str]],
) -> dict:
    """Map every supplied MetalPDB protein donor through its own SIFTS cross-reference.

    The API supplies author numbers without an insertion-code field. Such a number
    must identify exactly one SIFTS residue on the named author chain.
    """
    entry = load_sifts_xml(xml_path, expected_sha256=SIFTS_SHA256)
    if entry.pdb_id != "4en4" or not entry.pdb_version:
        raise ValueError("expected a versioned 4EN4 PDB entry")
    if reference["protein_id"] != "UniProtKB:O00764":
        raise ValueError("expected the O00764 ProteinReference")

    chain = [residue for residue in entry.residues if residue.chain == "A"]
    # SIFTS and the registry can cite different UniProt releases. Chain A contains
    # a UniProt cross-reference for every reference position, even the two N-terminal
    # residues absent from the deposited coordinates. Compare the complete sequence.
    if any(
        residue.ambiguous
        or residue.uniprot_accession != "O00764"
        or not residue.uniprot_position
        or not residue.uniprot_amino_acid
        for residue in chain
    ):
        raise ValueError("ambiguous, missing or wrong-accession SIFTS mapping for 4EN4 A")
    chain.sort(key=lambda residue: residue.uniprot_position)
    expected_positions = list(range(1, reference["sequence_length"] + 1))
    if [residue.uniprot_position for residue in chain] != expected_positions:
        raise ValueError("SIFTS chain A does not cover each O00764 sequence position exactly once")
    sequence = "".join(residue.uniprot_amino_acid for residue in chain)
    sequence_digest = hashlib.sha256(sequence.encode("ascii")).hexdigest()
    if sequence != reference["sequence"] or sequence_digest != reference["sequence_sha256"]:
        raise ValueError("SIFTS O00764 sequence differs from the registry or its checksum")

    by_author_number: dict[int, list[SiftsResidue]] = defaultdict(list)
    for residue in chain:
        if residue.native is not None:
            by_author_number[residue.native.number].append(residue)

    mapped = []
    for donor_chain, number, insertion_code, amino_acid in protein_donors:
        if donor_chain != "A":
            raise ValueError(f"unexpected donor chain {donor_chain!r} for 4en4_2")
        matches = by_author_number.get(number, [])
        if insertion_code is not None:
            matches = [
                residue for residue in matches if residue.native.insertion_code == insertion_code
            ]
        if len(matches) != 1:
            raise ValueError(
                f"missing or ambiguous SIFTS donor at A:{number}, insertion {insertion_code!r}"
            )
        residue = matches[0]
        if (
            residue.not_observed
            or residue.pdb_amino_acid != amino_acid
            or residue.uniprot_amino_acid != amino_acid
        ):
            raise ValueError(f"unobserved or mismatched SIFTS donor at A:{residue.native.text()}")
        mapped.append(
            {
                "chain_id": residue.chain,
                "author_residue_number": number,
                "author_insertion_code": residue.native.insertion_code,
                "source_amino_acid": amino_acid,
                "pdb_amino_acid": residue.pdb_amino_acid,
                "pdbe_sequence_position": residue.pdbe_position,
                "protein_id": reference["protein_id"],
                "uniprot_position": residue.uniprot_position,
                "uniprot_amino_acid": residue.uniprot_amino_acid,
            }
        )
    mapped.sort(key=lambda row: row["uniprot_position"])
    positions = [row["uniprot_position"] for row in mapped]
    if not positions or len(positions) != len(set(positions)):
        raise ValueError("expected a nonempty set of distinct protein donor residues")
    return {
        "sifts_snapshot": {
            **_manifest_entry(entry, path=xml_path),
            "request_method": "GET",
            "pdb_version": entry.pdb_version,
            "rights_url": entry.rights_url,
        },
        "protein_id": reference["protein_id"],
        "protein_reference_release": reference["uniprot_release"],
        "sequence_sha256": sequence_digest,
        "sifts_sequence_length": len(sequence),
        "mapping_completeness": "COMPLETE",
        "source_residue_count": len(mapped),
        "mapped_residue_count": len(mapped),
        "mapped_residues": mapped,
        "residue_positions": positions,
        "expected_residues": "".join(row["uniprot_amino_acid"] for row in mapped),
    }


def read_reference() -> dict:
    with REGISTRY.open(encoding="utf-8") as handle:
        matches = [
            (line, row)
            for line, raw in enumerate(handle, 1)
            if (row := json.loads(raw))["protein_id"] == PROTEIN
        ]
    if len(matches) != 1:
        raise ValueError(f"expected one {PROTEIN} in {REGISTRY}")
    line, row = matches[0]
    findings = validate_protein_reference(row, path=REGISTRY, line=line)
    if findings:
        raise ValueError(f"invalid {PROTEIN} anchor: {[finding.code for finding in findings]}")
    return row


def build_mapping(evidence_dir: Path, reference: dict) -> dict:
    site = read_metalpdb(evidence_dir / "4en4_2.json", evidence_dir / "metalpdb-summary.html")
    residues = {
        (d["chain"], d["author_number"], None, AA3_TO_1[d["residue"]])
        for shell in site["metal_shells"]
        for d in shell["protein_donors"]
    }
    mapped = map_protein_donors(evidence_dir / "4en4.xml.gz", reference, sorted(residues))
    snapshot = mapped["sifts_snapshot"]
    row = {
        **mapped,
        "kind": "metalpdb_pdxk_sifts_mapping",
        "trait_id": "proteintraitsmech:METAL_BINDING_SITE",
        "structure_id": "PDB:4en4",
        "chain_id": "A",
        "metalpdb_site": site,
        "sifts_entry_date": snapshot["sifts_entry_date"],
        "sifts_uniprot_release": snapshot["sifts_uniprot_release"],
        "uniprot_release": snapshot["sifts_uniprot_release"],
    }
    row["mapping_id"] = "metalpdb-sifts-mapping:" + mapping_entry_sha256(row)
    return row


def located_source_root(locator_path: Path) -> Path:
    locator = json.loads(locator_path.read_bytes())
    if not isinstance(locator, dict) or not isinstance(locator.get("evidence_dir"), str):
        raise ValueError("invalid PDXK evidence directory locator")
    return Path(locator["evidence_dir"])


def load_mapping_registry(path: Path, *, source_root: Path | None = None) -> dict[str, dict]:
    """Replay the source bytes even when the supplied row has a consistent self-hash."""
    # A single JSON object is also a one-row JSONL ledger. Extra rows are invalid JSON.
    supplied = json.loads(path.read_bytes())
    if source_root is None:
        source_root = located_source_root(path.with_name("inputs.json"))
    expected = build_mapping(source_root, read_reference())
    if canonical_json(supplied) != canonical_json(expected):
        raise ValueError("PDXK mapping differs from replay of the pinned sources")
    return {expected["mapping_id"]: expected}
