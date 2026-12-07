"""Replay the public UniProt Thr148 sodium feature against one deposited 4EN4 contact."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

from build_ecod_sifts_candidates import NAMESPACE, canonical_json
from fetch_uniprot_registry import Target, _entry_reference, entry_fragment_status
from validate_uniprot_grounding import build_grounding_evidence

PROTEIN = "UniProtKB:O00764"
TRAIT = "proteintraitsmech:METAL_BINDING_SITE"
BATCH = "pdxk-public-thr148"
PROVIDER_SOURCE = "data/grounding_snapshots/pdxk-4en4/public-thr148/manifest.json"
PINS_DIR = Path(__file__).resolve().parents[1] / Path(PROVIDER_SOURCE).parent
MANIFEST_SHA256 = "af92bd7ee7b7c35cbe41881a1d7f1677891fc7a04c374919b62bcdaacbe0e850"
CIF_SHA256 = "e7fb86c49656ba60065dc6351397d6acc1e4ea1835bfd25ed3b61659ee7003b1"
SIFTS_SHA256 = "b2aa96ac07335ba0858f2ba344ec0881e4b5be0fdc4b61edd635e4a9c47238a9"
BODY_SHA256 = "a388cc493d9a59e60689496ff29a52bef3afd313f25d93f90aeb426e7aeac6a1"
HEADERS_SHA256 = "1c648924631215d1bd2f6abce7c568dffc89a3f478ce390a99e5d97d95c01cbe"
SEQUENCE_SHA256 = "6fad4e956cc75febf127e2928d5feeb27cb236713cbd2355d98510fc96af235b"


def _pinned(raw: bytes, expected: str, name: str) -> bytes:
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"public PDXK {name} digest mismatch")
    return raw


def _one(rows, description):
    rows = list(rows)
    if len(rows) != 1:
        raise ValueError(f"expected one {description}, observed {len(rows)}")
    return rows[0]


def extract_manifest(captures: Path) -> dict:
    """Project the public fields from the four exact capture bytes, for provenance audits."""
    from Bio.PDB.MMCIF2Dict import MMCIF2Dict

    cif_bytes = _pinned((captures / "4EN4.cif").read_bytes(), CIF_SHA256, "mmCIF")
    cif = MMCIF2Dict(io.StringIO(cif_bytes.decode("ascii")))

    def rows(table):
        prefix = "_" + table + "."
        keys = [key for key in cif if key.startswith(prefix)]
        names = [k.removeprefix(prefix) for k in keys]
        return [
            dict(zip(names, values, strict=True))
            for values in zip(*(cif[k] for k in keys), strict=True)
        ]

    contact = _one((r for r in rows("struct_conn") if r["id"] == "metalc3"), "metalc3")
    atoms = rows("atom_site")
    endpoints = []
    for side in ("ptnr1", "ptnr2"):
        endpoints.append(
            _one(
                (
                    r
                    for r in atoms
                    if all(
                        r[key] == contact[side + "_" + key]
                        for key in (
                            "auth_asym_id",
                            "auth_seq_id",
                            "auth_comp_id",
                            "label_atom_id",
                            "label_asym_id",
                            "label_comp_id",
                            "label_seq_id",
                        )
                    )
                ),
                side + " atom",
            )
        )

    xml = _pinned((captures / "4en4.xml.gz").read_bytes(), SIFTS_SHA256, "SIFTS")
    root = ET.fromstring(gzip.decompress(xml))
    matches = []
    for row in root.iter(NAMESPACE + "residue"):
        refs = row.findall(NAMESPACE + "crossRefDb")
        if any(
            r.get("dbSource") == "PDB" and r.get("dbChainId") == "A" and r.get("dbResNum") == "148"
            for r in refs
        ):
            matches.append(
                {
                    "pdbe": dict(row.attrib),
                    "pdb": _one(
                        (dict(r.attrib) for r in refs if r.get("dbSource") == "PDB"),
                        "PDB cross-reference",
                    ),
                    "uniprot": _one(
                        (dict(r.attrib) for r in refs if r.get("dbSource") == "UniProt"),
                        "UniProt cross-reference",
                    ),
                    "residue_details": [r.text for r in row.findall(NAMESPACE + "residueDetail")],
                }
            )
    body = _pinned((captures / "O00764.json").read_bytes(), BODY_SHA256, "UniProt body")
    headers = _pinned(
        (captures / "uniprot.headers").read_bytes(), HEADERS_SHA256, "UniProt headers"
    )
    safe_names = {"content-type", "content-length", "x-uniprot-release", "x-uniprot-release-date"}
    lines = headers.decode("ascii").splitlines()
    if lines[0].strip() != "HTTP/2 200":
        raise ValueError("expected a successful pinned UniProt response")
    projection = {}
    for name in safe_names:
        projection[name] = _one(
            (
                line.split(":", 1)[1].strip()
                for line in lines
                if line.lower().startswith(name + ":")
            ),
            name,
        )
    if projection["content-length"] != str(len(body)):
        raise ValueError("UniProt body length differs from release response")

    return {
        "version": 1,
        "wwpdb": {
            "url": "https://files.rcsb.org/download/4EN4.cif",
            "raw_sha256": CIF_SHA256,
            "entry": cif["_entry.id"][0],
            "revision": rows("pdbx_audit_revision_history")[-1],
            "struct_conn": contact,
            "atom_site": endpoints,
        },
        "sifts": {
            "url": "https://ftp.ebi.ac.uk/pub/databases/msd/sifts/xml/4en4.xml.gz",
            "raw_sha256": SIFTS_SHA256,
            "entry": root.get("dbAccessionId"),
            "entry_date": root.get("date"),
            "versions": {
                r.get("dbSource"): r.get("dbVersion")
                for r in root.findall(NAMESPACE + "listDB/" + NAMESPACE + "db")
                if r.get("dbSource") in {"PDB", "UniProt"}
            },
            "residue": _one(matches, "SIFTS chain A author residue 148"),
        },
        "uniprot": {
            "url": "https://rest.uniprot.org/uniprotkb/O00764.json",
            "raw_sha256": BODY_SHA256,
            "raw_headers_sha256": HEADERS_SHA256,
            "raw_headers_size_bytes": len(headers),
            "status": 200,
            "response_headers": projection,
            "body_file": "O00764.json.gz",
            "feature_pointer": "/features/9",
        },
    }


def _read(pins_dir):
    raw = _pinned((pins_dir / "manifest.json").read_bytes(), MANIFEST_SHA256, "manifest")
    manifest = json.loads(raw)
    uniprot = manifest["uniprot"]
    body = _pinned(
        gzip.decompress((pins_dir / "O00764.json.gz").read_bytes()), BODY_SHA256, "UniProt body"
    )
    headers = uniprot["response_headers"]
    if (
        uniprot["raw_sha256"] != BODY_SHA256
        or uniprot["raw_headers_sha256"] != HEADERS_SHA256
        or uniprot["status"] != 200
        or headers["content-type"] != "application/json"
        or headers["content-length"] != str(len(body))
        or headers["x-uniprot-release"] != "2026_04"
    ):
        raise ValueError("invalid release-pinned UniProt response")
    return manifest, json.loads(body)


def _reference(entry, release):
    target = Target(PROTEIN, "O00764", (), 312, SEQUENCE_SHA256, release)
    ref, errors = _entry_reference(entry, target, release)
    if (
        errors
        or entry_fragment_status(entry) != (False, None)
        or not ref["reviewed"]
        or ref["taxon_id"] != "NCBITaxon:9606"
        or ref["sequence_version"] != 1
        or ref["sequence"][147:148] != "T"
    ):
        raise ValueError("invalid reviewed human O00764 reference: " + ", ".join(errors))
    return ref


def public_reference(*, pins_dir: Path = PINS_DIR) -> dict:
    manifest, entry = _read(pins_dir)
    return _reference(entry, manifest["uniprot"]["response_headers"]["x-uniprot-release"])


def _verify_contact(manifest):
    wwpdb, sifts = manifest["wwpdb"], manifest["sifts"]
    contact = wwpdb["struct_conn"]
    if (wwpdb["entry"], contact["id"], contact["conn_type_id"], contact["pdbx_dist_value"]) != (
        "4EN4",
        "metalc3",
        "metalc",
        "2.433",
    ):
        raise ValueError("incorrect deposited connection")
    revision = wwpdb["revision"]
    if (revision["major_revision"], revision["minor_revision"]) != ("1", "3"):
        raise ValueError("incorrect 4EN4 revision")
    coords = []
    for side, atom, expected in zip(
        ("ptnr1", "ptnr2"),
        wwpdb["atom_site"],
        (
            ("1169", "A", "148", "THR", "O", "O", "ATOM"),
            ("4892", "A", "402", "NA", "NA", "NA", "HETATM"),
        ),
        strict=True,
    ):
        identity = tuple(
            atom[k]
            for k in (
                "id",
                "auth_asym_id",
                "auth_seq_id",
                "auth_comp_id",
                "auth_atom_id",
                "type_symbol",
                "group_PDB",
            )
        )
        if (
            identity != expected
            or atom["pdbx_PDB_model_num"] != "1"
            or atom["label_alt_id"] != "."
            or atom["pdbx_PDB_ins_code"] != "?"
            or contact["pdbx_" + side + "_PDB_ins_code"] != "?"
            or contact["pdbx_" + side + "_label_alt_id"] != "?"
            or contact[side + "_symmetry"] != "1_555"
            or any(
                atom[k] != contact[side + "_" + k]
                for k in (
                    "auth_asym_id",
                    "auth_seq_id",
                    "auth_comp_id",
                    "label_asym_id",
                    "label_seq_id",
                    "label_comp_id",
                    "label_atom_id",
                )
            )
        ):
            raise ValueError("4EN4 donor or sodium author/label atom address mismatch")
        coords.append([float(atom["Cartn_" + axis]) for axis in "xyz"])
    if round(math.dist(*coords), 3) != float(contact["pdbx_dist_value"]):
        raise ValueError("4EN4 coordinates disagree with the deposited distance")
    r = sifts["residue"]
    if (sifts["entry"], sifts["entry_date"], sifts["versions"]) != (
        "4en4",
        "2026-11-30",
        {"PDB": "48.26", "UniProt": "2026.04"},
    ):
        raise ValueError("incorrect 4EN4 SIFTS provenance")
    if (
        r["pdbe"]
        != {"dbSource": "PDBe", "dbCoordSys": "PDBe", "dbResNum": "148", "dbResName": "THR"}
        or r["pdb"]
        != {
            "dbSource": "PDB",
            "dbCoordSys": "PDBresnum",
            "dbAccessionId": "4en4",
            "dbChainId": "A",
            "dbResNum": "148",
            "dbResName": "THR",
        }
        or r["uniprot"]
        != {
            "dbSource": "UniProt",
            "dbCoordSys": "UniProt",
            "dbAccessionId": "O00764",
            "dbResNum": "148",
            "dbResName": "T",
        }
        or r["residue_details"]
    ):
        raise ValueError("incorrect SIFTS residue identity, author address or observation")


def build_public_site(reference: dict, *, pins_dir: Path = PINS_DIR) -> dict:
    """Verify one native UniProt feature and its matching public structure observation."""
    manifest, entry = _read(pins_dir)
    release = manifest["uniprot"]["response_headers"]["x-uniprot-release"]
    ref = _reference(entry, release)
    if canonical_json(ref) != canonical_json(reference):
        raise ValueError("PDXK public reference differs from the captured UniProt entry")
    _verify_contact(manifest)
    feature = entry["features"][9]
    point = {"value": 148, "modifier": "EXACT"}
    if (
        manifest["uniprot"]["feature_pointer"] != "/features/9"
        or feature["type"] != "Binding site"
        or feature["location"] != {"start": point, "end": point}
        or feature["ligand"] != {"name": "Na(+)", "id": "ChEBI:CHEBI:29101"}
        or {"evidenceCode": "ECO:0007744", "source": "PDB", "id": "4EN4"}
        not in feature["evidences"]
    ):
        raise ValueError("missing exact native O00764 Thr148 sodium feature with 4EN4 support")
    return {"manifest_sha256": MANIFEST_SHA256, **manifest, "reference": ref, "feature": feature}


def public_evidence(reference: dict, *, pins_dir: Path = PINS_DIR) -> dict:
    site = build_public_site(reference, pins_dir=pins_dir)
    occurrence = {
        "trait_id": TRAIT,
        "source_trait_id": TRAIT,
        "protein_id": PROTEIN,
        "mapping_method": "UNIPROT_FEATURE",
        "scope": "LOCALIZED",
        "coordinate_frame": "UNIPROT_CANONICAL",
        "residue_positions": [148],
        "expected_residues": "T",
        "sequence_sha256": reference["sequence_sha256"],
        "evidence_source": "UniProtKB",
        "source_release": reference["uniprot_release"],
    }
    return build_grounding_evidence(
        occurrence,
        provider_kind="UNIPROT",
        provider_source=PROVIDER_SOURCE,
        provider_release=reference["uniprot_release"],
        provider_entry_sha256=site["manifest_sha256"],
    )


def verify_public_evidence(evidence: dict, reference: dict, *, pins_dir: Path = PINS_DIR) -> None:
    if canonical_json(evidence) != canonical_json(public_evidence(reference, pins_dir=pins_dir)):
        raise ValueError("public PDXK evidence differs from the pinned Thr148 observation")


def public_candidate(reference: dict, *, pins_dir: Path = PINS_DIR) -> dict:
    from ground_uniprot_examples import derive_candidate_id
    from validate_uniprot_grounding import OCCURRENCE_EVIDENCE_FIELDS

    evidence = public_evidence(reference, pins_dir=pins_dir)
    occurrence = {k: evidence[k] for k in OCCURRENCE_EVIDENCE_FIELDS if k in evidence}
    candidate = {
        **occurrence,
        "batch": BATCH,
        "source_namespace": "proteintraitsmech",
        "trait_axis": "STRUCTURE",
        "trait_category": "STRUCT_METAL_SITE",
        "record_path": "data/traits/structure/metal_site/metal-binding-site.yaml",
        **{
            k: reference[k]
            for k in ("protein_label", "taxon_id", "taxon_label", "reviewed", "sequence_length")
        },
        "sequence_release": reference["uniprot_release"],
        "evidence_tier": "A",
        "qualification_status": "CANDIDATE_PROTEIN",
        "candidate_status": "LOCATION_VERIFIED",
        "intervals": [{"start": 148, "end": 148}],
        "proposed_evidence_id": evidence["evidence_id"],
        "grounding_evidence": evidence,
        "trait_occurrence": {
            **occurrence,
            "source_evidence_id": evidence["evidence_id"],
            "qualification_status": "LOCATION_VERIFIED",
        },
    }
    candidate["candidate_id"] = derive_candidate_id(candidate)
    return candidate
