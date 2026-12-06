"""Verify the single DisMech PDXK variant against its exact human UniProt entry."""

import hashlib
import json
from email.parser import BytesParser
from pathlib import Path

import yaml

from fetch_uniprot_registry import Target, _entry_reference
from pdxk_metalpdb import read_pinned


DISMECH_COMMIT = "b59041c85843a7bdde1591dbf31dd37608d4e714"
DISMECH_PATH = (
    "kb/disorders/Neuropathy_Hereditary_Motor_And_Sensory_Type_VIc_With_Optic_Atrophy.yaml"
)
DISMECH_URL = (
    f"https://raw.githubusercontent.com/monarch-initiative/dismech/{DISMECH_COMMIT}/{DISMECH_PATH}"
)
DISMECH_SHA256 = "cbf51693624ae23ec9ff62d2d7e98f36c705120594e112e3ff3dc17f9ac3a647"
DISMECH_BLOB = "615f397336c785b43345caf2a4a650e797492b86"
UNIPROT_URL = "https://rest.uniprot.org/uniprotkb/O00764.json"
UNIPROT_SHA256 = "a388cc493d9a59e60689496ff29a52bef3afd313f25d93f90aeb426e7aeac6a1"
HEADERS_SHA256 = "1c648924631215d1bd2f6abce7c568dffc89a3f478ce390a99e5d97d95c01cbe"


def _dismech_variant(raw: bytes) -> dict:
    # Git's object hash includes the type and byte length, independently of our raw-file digest.
    if hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() != DISMECH_BLOB:
        raise ValueError("DisMech bytes do not match the pinned Git blob")
    disorder = yaml.safe_load(raw)
    gene = disorder["genetic"][0]
    variant = gene["variants"][4]
    disease_id = disorder["disease_term"]["term"]["id"]
    gene_id = gene["gene_term"]["term"]["id"]
    variant_gene = variant["gene"]["term"]
    if (
        disease_id != "MONDO:0032792"
        or gene_id != "hgnc:8819"
        or gene["name"] != "PDXK"
        or variant_gene != {"id": gene_id, "label": "PDXK"}
        or variant["name"] != "PDXK c.443C>T p.Thr148Met"
        or variant["type"] != "missense"
        or variant["clinical_significance"] != "PATHOGENIC"
    ):
        raise ValueError("DisMech variant, gene, disease or source classification mismatch")
    _, coding_hgvs, protein_hgvs = variant["name"].split()
    return {
        "pointer": "/genetic/0/variants/4",
        "name": variant["name"],
        "disease_id": disease_id,
        "gene_id": gene_id,
        "gene_symbol": gene["name"],
        "variant_type": variant["type"],
        "clinical_significance": variant["clinical_significance"],
        "coding_hgvs": coding_hgvs,
        "protein_hgvs": protein_hgvs,
        "evidence": [
            {k: item[k] for k in ("reference", "supports", "evidence_source")}
            for item in variant["evidence"]
        ],
    }


def _release(headers: bytes, body: bytes) -> str:
    status, head = headers.split(b"\n", 1)
    metadata = BytesParser().parsebytes(head)
    if (
        status.split()[1:2] != [b"200"]
        or metadata.get_all("x-uniprot-release") != ["2026_04"]
        or metadata.get_content_type() != "application/json"
        or metadata.get("content-length") != str(len(body))
    ):
        raise ValueError(
            "UniProt HTTP capture lacks the pinned successful JSON response and release"
        )
    return metadata["x-uniprot-release"]


def _binding_feature(entry: dict) -> dict:
    matches = []
    for index, feature in enumerate(entry["features"]):
        location = feature["location"]
        if (
            feature["type"] == "Binding site"
            and location
            == {
                "start": {"value": 148, "modifier": "EXACT"},
                "end": {"value": 148, "modifier": "EXACT"},
            }
            and feature.get("ligand", {}).get("id") == "ChEBI:CHEBI:29101"
        ):
            matches.append(
                {
                    "pointer": f"/features/{index}",
                    "type": feature["type"],
                    "location": location,
                    "ligand": feature["ligand"],
                    "evidences": feature["evidences"],
                }
            )
    if len(matches) != 1:
        raise ValueError("expected one native UniProt sodium binding feature at exact position 148")
    return matches[0]


def read_variant(evidence_dir: Path, reference: dict) -> dict:
    """Join the pinned disease assertion to a checksummed canonical protein and reference Thr."""
    raw, disease_source = read_pinned(evidence_dir / "dismech.yaml", DISMECH_URL, DISMECH_SHA256)
    variant = _dismech_variant(raw)
    body, protein_source = read_pinned(evidence_dir / "O00764.json", UNIPROT_URL, UNIPROT_SHA256)
    headers, header_source = read_pinned(
        evidence_dir / "uniprot.headers", UNIPROT_URL, HEADERS_SHA256
    )
    release = _release(headers, body)
    entry = json.loads(body)
    target = Target(
        "UniProtKB:O00764",
        "O00764",
        (),
        reference["sequence_length"],
        reference["sequence_sha256"],
        release,
    )
    observed, failures = _entry_reference(entry, target, release)
    if failures:
        raise ValueError("UniProt reference validation failed: " + ", ".join(failures))
    identity_fields = (
        "protein_id",
        "sequence",
        "sequence_sha256",
        "sequence_length",
        "sequence_version",
        "reviewed",
        "taxon_id",
        "taxon_label",
    )
    if (
        entry["sequence"]["value"] != reference["sequence"]
        or any(reference.get(k) != observed[k] for k in identity_fields)
        or not observed["reviewed"]
        or observed["taxon_id"] != "NCBITaxon:9606"
        or observed["sequence"][147:148] != "T"
    ):
        raise ValueError(
            "UniProt identity or Thr148 disagrees with the reviewed human registry anchor"
        )
    gene_id = variant["gene_id"].upper()
    xrefs = [
        (i, x)
        for i, x in enumerate(entry["uniProtKBCrossReferences"])
        if x["database"] == "HGNC" and x["id"] == gene_id
    ]
    names = [g["geneName"]["value"] for g in entry["genes"] if "geneName" in g]
    if (
        len(xrefs) != 1
        or names != [variant["gene_symbol"]]
        or {"key": "GeneName", "value": variant["gene_symbol"]} not in xrefs[0][1]["properties"]
    ):
        raise ValueError("DisMech gene does not match the official UniProt HGNC cross-reference")
    key_fields = [
        variant["disease_id"],
        gene_id,
        observed["protein_id"],
        observed["sequence_sha256"],
        variant["protein_hgvs"],
    ]
    case_digest = hashlib.sha256(json.dumps(key_fields, separators=(",", ":")).encode()).hexdigest()
    return {
        "case_key": "pdxk-variant:" + case_digest,
        "uniprot_release": release,
        "dismech_variant": variant,
        "uniprot_binding_feature": _binding_feature(entry),
        "identity": {
            **{k: observed[k] for k in identity_fields if k != "sequence"},
            "gene_id": gene_id,
            "gene_symbol": variant["gene_symbol"],
            "hgnc_xref_pointer": f"/uniProtKBCrossReferences/{xrefs[0][0]}",
            "registry_release": reference["uniprot_release"],
            "coding_hgvs": variant["coding_hgvs"],
            "protein_hgvs": variant["protein_hgvs"],
            "reference_amino_acid": "T",
            "uniprot_position": 148,
            "alternate_amino_acid": "M",
        },
        "artifacts": {
            "dismech": {
                **disease_source,
                "commit": DISMECH_COMMIT,
                "git_blob": DISMECH_BLOB,
                "path": DISMECH_PATH,
            },
            "uniprot": protein_source,
            "uniprot_response_headers": header_source,
        },
    }
