"""Read the pinned MetalPDB site and database-update page for the human PDXK canary."""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import date
from pathlib import Path

from build_ecod_sifts_candidates import AA3_TO_1

SITE_URL = "https://metalpdb.cerm.unifi.it/api?query=site:4en4_2"
SITE_SHA256 = "fb5c5b0b5f531ebcd58e58ce2a3a7d9d451767ec813434a51aa415b4e7129018"
SUMMARY_URL = "https://metalpdb.cerm.unifi.it/getSummary"
SUMMARY_SHA256 = "348344d3a106402c519f5f3e7fb42ca1bdbf2bc3b6d92e0dcdd040067d78d6a2"
PROTEIN_CONTACTS = {
    "Mg": {("A", 118, "ASP", "OD2")},
    "Na": {("A", 148, "THR", "O"), ("A", 186, "THR", "OG1")},
}


def read_pinned(path: Path, url: str, expected: str) -> tuple[bytes, dict]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected:
        raise ValueError(f"{path}: sha256 {digest} differs from the pinned bytes for {url}")
    return raw, {"url": url, "method": "GET", "sha256": digest, "size_bytes": len(raw)}


def _positive_int(value: object) -> bool:
    return type(value) is int and value > 0


def _shell(metal: dict) -> dict:
    protein = []
    nonprotein = []
    serials = set()
    numeric_keys = ("residue_pdb_number", "atom_pdb_number", "coordination")
    if not all(_positive_int(metal[key]) for key in numeric_keys):
        raise ValueError("invalid metal identifiers or coordination number")
    for ligand in metal["ligands"]:
        residue = ligand["residue"]
        if (
            ligand["chain"] != "A"
            or not _positive_int(ligand["residue_pdb_number"])
            or not ligand["donors"]
        ):
            raise ValueError("incomplete 4en4_2 ligand address or donors")
        if residue in AA3_TO_1:
            donors = protein
        elif residue in {"ATP", "HOH", "MPD"}:
            donors = nonprotein
        else:
            raise ValueError(f"unclassified ligand {residue!r} in MetalPDB 4en4_2")
        for donor in ligand["donors"]:
            serial, distance = donor["atom_pdb_number"], donor["distance"]
            if (
                not _positive_int(serial)
                or serial in serials
                or not donor["atom"]
                or donor["symbol"] != "O"
                or type(distance) not in (int, float)
                or not math.isfinite(distance)
                or distance <= 0
            ):
                raise ValueError("invalid or duplicated 4en4_2 donor atom")
            serials.add(serial)
            donors.append(
                {
                    "chain": ligand["chain"],
                    "author_number": ligand["residue_pdb_number"],
                    "residue": residue,
                    "atom": donor["atom"],
                    "atom_number": donor["atom_pdb_number"],
                    "element": donor["symbol"],
                    "distance_angstrom": donor["distance"],
                }
            )
    if metal["coordination"] != len(protein) + len(nonprotein):
        raise ValueError(f"incomplete {metal['symbol']} coordination shell in MetalPDB 4en4_2")
    contacts = {(d["chain"], d["author_number"], d["residue"], d["atom"]) for d in protein}
    if contacts != PROTEIN_CONTACTS.get(metal["symbol"]) or len(contacts) != len(protein):
        raise ValueError(
            f"unexpected protein donor membership in {metal['symbol']} shell of 4en4_2"
        )
    return {
        "symbol": metal["symbol"],
        "metal_residue_number": metal["residue_pdb_number"],
        "metal_atom_number": metal["atom_pdb_number"],
        "coordination_number": metal["coordination"],
        "geometry": metal["geometry"],
        "protein_donors": protein,
        "nonprotein_donors": nonprotein,
    }


def read_metalpdb(site_path: Path, summary_path: Path) -> dict:
    """Bind a single site and its atom-level shells to their two independent inputs."""
    raw, site_artifact = read_pinned(site_path, SITE_URL, SITE_SHA256)
    summary, summary_artifact = read_pinned(summary_path, SUMMARY_URL, SUMMARY_SHA256)
    updates = re.findall(rb"Last database update:\s*<b>(\d{4}-\d{2}-\d{2})</b>", summary)
    if len(updates) != 1:
        raise ValueError("expected one Last database update on the pinned MetalPDB summary")
    release = date.fromisoformat(updates[0].decode("ascii")).isoformat()
    sites = json.loads(raw)
    if not isinstance(sites, list) or len(sites) != 1:
        raise ValueError("expected one site in the pinned MetalPDB response")
    site = sites[0]
    if (site["site"], site["pdb"], site["uniprot"], site["site_type"], site["organism"]) != (
        "4en4_2",
        "4en4",
        "O00764",
        "Dinuclear",
        "Homo sapiens",
    ):
        raise ValueError("MetalPDB response does not identify the human 4en4_2 site on O00764")
    shells = [_shell(metal) for metal in site["metals"]]
    if sorted(shell["symbol"] for shell in shells) != ["Mg", "Na"]:
        raise ValueError("expected distinct Mg and Na shells in MetalPDB 4en4_2")
    return {
        "site_id": site["site"],
        "pdb_id": site["pdb"],
        "protein_id": "UniProtKB:" + site["uniprot"],
        "site_type": site["site_type"],
        "source_release": release,
        "release_basis": "getSummary Last database update",
        "artifacts": {"site": site_artifact, "summary": summary_artifact},
        "metal_shells": shells,
    }
