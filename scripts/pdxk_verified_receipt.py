"""Replay the private, content-addressed proof of the reference human PDXK metal site."""

from __future__ import annotations

from collections import defaultdict
import hashlib
import io
import json
import math
from pathlib import Path
import re
from typing import NamedTuple

from build_ecod_sifts_candidates import AA3_TO_1, canonical_json
from fetch_uniprot_registry import _protein_label, entry_fragment_status
from pdxk_metalpdb import read_pinned
from pdxk_sifts import build_mapping
from pdxk_variant import UNIPROT_SHA256, UNIPROT_URL, read_variant
from validate_uniprot_grounding import build_grounding_evidence, validate_protein_reference


PROVIDER_SOURCE_PREFIX = "urn:proteintraitsmech:metalpdb-sifts-receipt:sha256:"
ARCHIVE_URL = "https://files.rcsb.org/download/4EN4."
CIF_SHA256 = "e7fb86c49656ba60065dc6351397d6acc1e4ea1835bfd25ed3b61659ee7003b1"
PDB_SHA256 = "f34d4b4c4cb9849298fccad2f946079d4c34cacc6d39b05db0c1c8eb5c7bf23e"
SOURCE_FILES = (
    "4en4_2.json",
    "metalpdb-summary.html",
    "4en4.xml.gz",
    "O00764.json",
    "dismech.yaml",
    "uniprot.headers",
    "4EN4.cif",
    "4EN4.pdb",
)


def receipt_bytes(receipt: dict) -> bytes:
    return (canonical_json(receipt) + "\n").encode("ascii")


def receipt_digest(receipt: dict) -> str:
    return hashlib.sha256(receipt_bytes(receipt)).hexdigest()


def _directory(path: Path) -> Path:
    path = Path(path).absolute()
    if ".." in path.parts or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError(f"expected a direct directory path without symlinks: {path}")
    if not path.is_dir():
        raise ValueError(f"missing replay directory: {path}")
    return path


def receipt_path(receipt_root: Path, digest: str) -> Path:
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid MetalPDB receipt SHA-256")
    path = _directory(receipt_root) / (digest + ".json")
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("MetalPDB receipt must be a regular file")
    return path


class Address(NamedTuple):
    chain: str
    author_number: int
    insertion_code: str
    residue: str
    atom: str


def _insertion(text: str) -> str:
    return "" if text in (".", "?") else text


def _cif_rows(cif: dict, table: str, columns: str):
    names = columns.split()
    for values in zip(*(cif[f"_{table}.{name}"] for name in names), strict=True):
        yield dict(zip(names, values, strict=True))


def _deposition(source_root: Path, mapping: dict) -> dict:
    # Atom serials in legacy PDB and atom_site.id in mmCIF are different namespaces.
    try:
        from Bio.PDB.MMCIF2Dict import MMCIF2Dict
    except ImportError as exc:
        raise ValueError("PDXK deposition replay requires the project's molecular extra") from exc

    cif_raw, cif_source = read_pinned(source_root / "4EN4.cif", ARCHIVE_URL + "cif", CIF_SHA256)
    pdb_raw, pdb_source = read_pinned(source_root / "4EN4.pdb", ARCHIVE_URL + "pdb", PDB_SHA256)
    cif = MMCIF2Dict(io.StringIO(cif_raw.decode("ascii")))
    lines = pdb_raw.decode("ascii").splitlines()
    if cif["_entry.id"] != ["4EN4"] or lines[0][:6] != "HEADER" or lines[0][62:66] != "4EN4":
        raise ValueError("depositions disagree on the PDB accession")
    by_serial = {}
    for line in lines:
        if line[:6] in ("ATOM  ", "HETATM"):
            serial = int(line[6:11])
            if serial in by_serial:
                raise ValueError("ambiguous legacy PDB atom serial")
            by_serial[serial] = (
                Address(
                    line[21],
                    int(line[22:26]),
                    line[26].strip(),
                    line[17:20].strip(),
                    line[12:16].strip(),
                ),
                line[76:78].strip(),
                line[16].strip(),
                tuple(float(line[i : i + 8]) for i in (30, 38, 46)),
            )
    by_address = defaultdict(list)
    for row in _cif_rows(
        cif,
        "atom_site",
        "id type_symbol auth_asym_id auth_seq_id pdbx_PDB_ins_code auth_comp_id auth_atom_id "
        "label_atom_id label_alt_id pdbx_PDB_model_num Cartn_x Cartn_y Cartn_z",
    ):
        address = Address(
            row["auth_asym_id"],
            int(row["auth_seq_id"]),
            _insertion(row["pdbx_PDB_ins_code"]),
            row["auth_comp_id"],
            row["auth_atom_id"],
        )
        by_address[address].append(row)

    def atom(serial: int, element: str):
        address, symbol, alternate, coordinates = by_serial[serial]
        matches = by_address[address]
        if len(matches) != 1:
            raise ValueError("missing or ambiguous mmCIF atom for the legacy PDB address")
        row = matches[0]
        if (
            symbol != element.upper()
            or row["type_symbol"] != symbol
            or alternate
            or row["label_alt_id"] != "."
            or row["pdbx_PDB_model_num"] != "1"
            or row["label_atom_id"] != address.atom
            or tuple(float(row["Cartn_" + axis]) for axis in "xyz") != coordinates
        ):
            raise ValueError("PDB and mmCIF atom identity, model or coordinates differ")
        return (
            address,
            coordinates,
            {
                **address._asdict(),
                "element": symbol,
                "legacy_pdb_serial": serial,
                "mmcif_atom_site_id": row["id"],
                "model": row["pdbx_PDB_model_num"],
            },
        )

    # Only seek connections for the atoms MetalPDB assigned. Other archive contacts
    # are not provider membership. Join unordered endpoints in the asymmetric unit.
    columns = "id conn_type_id pdbx_dist_value"
    for side in ("ptnr1", "ptnr2"):
        columns += (
            f" {side}_auth_asym_id {side}_auth_seq_id {side}_auth_comp_id "
            f"{side}_label_atom_id pdbx_{side}_PDB_ins_code {side}_symmetry "
            f"pdbx_{side}_label_alt_id"
        )
    connections = defaultdict(list)
    for row in _cif_rows(cif, "struct_conn", columns):
        if row["conn_type_id"] != "metalc":
            continue
        endpoints = []
        for side in ("ptnr1", "ptnr2"):
            if row[side + "_symmetry"] != "1_555" or row["pdbx_" + side + "_label_alt_id"] not in (
                ".",
                "?",
            ):
                break
            endpoints.append(
                Address(
                    row[side + "_auth_asym_id"],
                    int(row[side + "_auth_seq_id"]),
                    _insertion(row["pdbx_" + side + "_PDB_ins_code"]),
                    row[side + "_auth_comp_id"],
                    row[side + "_label_atom_id"],
                )
            )
        if len(endpoints) == 2:
            connections[frozenset(endpoints)].append(row)

    sifts = {(r["chain_id"], r["author_residue_number"]): r for r in mapping["mapped_residues"]}
    shells = []
    for shell in mapping["metalpdb_site"]["metal_shells"]:
        symbol = shell["symbol"]
        metal, xyz, center = atom(shell["metal_atom_number"], symbol)
        if (
            metal.author_number != shell["metal_residue_number"]
            or metal.residue != symbol.upper()
            or metal.atom != symbol.upper()
        ):
            raise ValueError("MetalPDB centre disagrees with the deposited ion")
        contacts = []
        for group in ("protein_donors", "nonprotein_donors"):
            for donor in shell[group]:
                address, donor_xyz, atom_id = atom(donor["atom_number"], donor["element"])
                if (address.chain, address.author_number, address.residue, address.atom) != (
                    donor["chain"],
                    donor["author_number"],
                    donor["residue"],
                    donor["atom"],
                ):
                    raise ValueError("MetalPDB donor disagrees with the deposited atom")
                if group == "protein_donors":
                    residue = sifts[(address.chain, address.author_number)]
                    if (
                        residue["author_insertion_code"] != address.insertion_code
                        or AA3_TO_1[address.residue] != residue["source_amino_acid"]
                    ):
                        raise ValueError("deposited donor residue disagrees with SIFTS")
                distance = math.dist(xyz, donor_xyz)
                if not math.isclose(distance, donor["distance_angstrom"], abs_tol=1e-5, rel_tol=0):
                    raise ValueError("MetalPDB donor distance disagrees with deposited coordinates")
                links = connections[frozenset((metal, address))]
                if len(links) != 1:
                    raise ValueError(
                        "expected one deposited 4EN4 connection for the assigned donor"
                    )
                link = links[0]
                # The deposited struct_conn distances for 4EN4 have three decimal places.
                if round(distance, 3) != float(link["pdbx_dist_value"]):
                    raise ValueError(
                        "mmCIF connection distance differs from the deposited coordinates"
                    )
                contacts.append(
                    {
                        "group": group,
                        "atom": atom_id,
                        "struct_conn_id": link["id"],
                        "pdbx_dist_value": link["pdbx_dist_value"],
                    }
                )
        shells.append({"ion": center, "contacts": contacts})
    return {
        "pdb_id": "4EN4",
        "mmcif": cif_source,
        "legacy_pdb": pdb_source,
        "metal_centres": shells,
    }


def build_verified_receipt(source_root: Path, reference: dict) -> tuple[dict, dict]:
    """Reconstruct a proof of wild-type coordination using only eight pinned source files."""
    directory = _directory(source_root)
    for name in SOURCE_FILES:
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"missing or indirect private PDXK source: {name}")
    failures = validate_protein_reference(
        reference, path=directory / "O00764.json", line=1, fetch_staging=True
    )
    if failures:
        raise ValueError("invalid PDXK ProteinReference: " + ", ".join(f.code for f in failures))
    try:
        variant = read_variant(directory, reference)
        mapping = build_mapping(directory, reference)
        if (
            reference["uniprot_release"] != variant["uniprot_release"]
            or reference["uniprot_release"] != mapping["sifts_uniprot_release"]
        ):
            raise ValueError(
                "ProteinReference release differs from the captured UniProt/SIFTS release"
            )
        raw, _ = read_pinned(directory / "O00764.json", UNIPROT_URL, UNIPROT_SHA256)
        entry = json.loads(raw)
        if (
            _protein_label(entry) != reference["protein_label"]
            or reference.get("fragment", False)
            or entry_fragment_status(entry) != (False, None)
        ):
            raise ValueError("ProteinReference label or fragment status disagrees with UniProt")
        archive = _deposition(directory, mapping)
        identity = variant["identity"]
        observed = [
            r
            for r in mapping["mapped_residues"]
            if r["uniprot_position"] == identity["uniprot_position"]
        ]
        if (
            len(observed) != 1
            or observed[0]["uniprot_amino_acid"] != identity["reference_amino_acid"]
        ):
            raise ValueError(
                "variant reference identity does not coincide with a mapped protein donor"
            )
        contacts = [
            (shell["symbol"], donor["atom"])
            for shell in mapping["metalpdb_site"]["metal_shells"]
            for donor in shell["protein_donors"]
            if (donor["chain"], donor["author_number"])
            == (observed[0]["chain_id"], observed[0]["author_residue_number"])
        ]
        if contacts != [("Na", "O")]:
            raise ValueError(
                "the reference Thr148 backbone oxygen lacks its unique native sodium contact"
            )
        return {
            "kind": "PDXK_METALPDB_SIFTS_RECEIPT",
            "schema_version": 1,
            "observation_scope": "CANONICAL_REFERENCE_PROTEIN",
            "protein_reference": {k: v for k, v in reference.items() if k != "fragment"},
            "mapping": mapping,
            "deposition": archive,
            "variant_context": variant,
        }, mapping
    except (OSError, KeyError, IndexError, TypeError) as exc:
        raise ValueError(f"cannot replay the PDXK native sources: {exc}") from exc


def expected_evidence(receipt: dict, mapping: dict) -> dict:
    """Construct the exact localized reference observation bound to the portable receipt."""
    if canonical_json(mapping) != canonical_json(receipt["mapping"]):
        raise ValueError("PDXK mapping differs from the receipt")
    digest = receipt_digest(receipt)
    occurrence = {
        **{
            key: mapping[key]
            for key in (
                "trait_id",
                "protein_id",
                "residue_positions",
                "expected_residues",
                "sequence_sha256",
                "structure_id",
                "chain_id",
                "mapping_completeness",
                "source_residue_count",
                "mapped_residue_count",
            )
        },
        "source_trait_id": mapping["trait_id"],
        "scope": "LOCALIZED",
        "coordinate_frame": "UNIPROT_CANONICAL",
        "mapping_method": "SIFTS_RESIDUE_MAPPING",
        "evidence_source": "MetalPDB",
        "source_release": mapping["metalpdb_site"]["capture_id"],
    }
    return build_grounding_evidence(
        occurrence,
        provider_kind="SIFTS",
        provider_source=PROVIDER_SOURCE_PREFIX + digest,
        provider_release=f"SIFTS {mapping['sifts_entry_date']}; UniProt {mapping['sifts_uniprot_release']}",
        provider_entry_sha256=digest,
    )


def verify_evidence(
    evidence: dict, *, source_root: Path, receipt_root: Path, reference: dict
) -> None:
    """Accept exactly the receipt and evidence regenerated from the caller's private roots."""
    if not isinstance(evidence, dict):
        raise ValueError("expected a MetalPDB evidence object")
    digest = evidence.get("provider_entry_sha256")
    path = receipt_path(receipt_root, digest)
    if evidence.get("provider_source") != PROVIDER_SOURCE_PREFIX + digest:
        raise ValueError("MetalPDB evidence does not name its exact provider receipt")
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ValueError("missing or unreadable private MetalPDB receipt") from exc
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("private MetalPDB receipt digest mismatch")
    receipt, mapping = build_verified_receipt(source_root, reference)
    if raw != receipt_bytes(receipt):
        raise ValueError("private MetalPDB receipt differs from native replay")
    if canonical_json(evidence) != canonical_json(expected_evidence(receipt, mapping)):
        raise ValueError("MetalPDB evidence differs from the verified reference observation")
