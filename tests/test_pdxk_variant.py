"""An offline, single-disease identity join keeps the asserted variant and reference evidence distinct."""

import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pdxk_variant as case  # noqa: E402


@pytest.fixture
def captures(tmp_path, monkeypatch):
    """Pin synthetic bytes. A changed semantic input gets its own valid fixture digest."""

    def make(
        *,
        hgnc="HGNC:8819",
        amino_acid="T",
        classification="PATHOGENIC",
        header_release="2026_04",
        feature_modifier="EXACT",
    ):
        seq = "A" * 147 + amino_acid + "A" * 2
        reference = {
            "protein_id": "UniProtKB:O00764",
            "taxon_id": "NCBITaxon:9606",
            "taxon_label": "Homo sapiens",
            "reviewed": True,
            "sequence_version": 1,
            "uniprot_release": "2026_03",
            "sequence": seq,
            "sequence_length": len(seq),
            "sequence_sha256": hashlib.sha256(seq.encode()).hexdigest(),
        }
        gene = {"id": "hgnc:8819", "label": "PDXK"}
        disease = {
            "disease_term": {"term": {"id": "MONDO:0032792"}},
            "genetic": [
                {
                    "name": "PDXK",
                    "gene_term": {"term": gene},
                    "variants": [
                        {},
                        {},
                        {},
                        {},
                        {
                            "name": "PDXK c.443C>T p.Thr148Met",
                            "gene": {"term": gene},
                            "type": "missense",
                            "clinical_significance": classification,
                            "evidence": [],
                        },
                    ],
                }
            ],
        }
        entry = {
            "primaryAccession": "O00764",
            "entryType": "UniProtKB reviewed (Swiss-Prot)",
            "proteinDescription": {"recommendedName": {"fullName": {"value": "Pyridoxal kinase"}}},
            "organism": {"taxonId": 9606, "scientificName": "Homo sapiens"},
            "entryAudit": {"sequenceVersion": 1},
            "sequence": {"value": seq, "length": len(seq)},
            "genes": [{"geneName": {"value": "PDXK"}}],
            "uniProtKBCrossReferences": [
                {
                    "database": "HGNC",
                    "id": hgnc,
                    "properties": [{"key": "GeneName", "value": "PDXK"}],
                }
            ],
            "features": [
                {
                    "type": "Binding site",
                    "ligand": {"name": "Na(+)", "id": "ChEBI:CHEBI:29101"},
                    "location": {
                        k: {"value": 148, "modifier": feature_modifier} for k in ("start", "end")
                    },
                    "evidences": [],
                }
            ],
        }
        yaml_bytes = yaml.safe_dump(disease).encode()
        json_bytes = json.dumps(entry).encode()
        header_bytes = (
            f"HTTP/2 200\r\ncontent-type: application/json\r\n"
            f"x-uniprot-release: {header_release}\r\ncontent-length: {len(json_bytes)}\r\n\r\n"
        ).encode()
        for filename, content, pin in [
            ("dismech.yaml", yaml_bytes, "DISMECH_SHA256"),
            ("O00764.json", json_bytes, "UNIPROT_SHA256"),
            ("uniprot.headers", header_bytes, "HEADERS_SHA256"),
        ]:
            (tmp_path / filename).write_bytes(content)
            monkeypatch.setattr(case, pin, hashlib.sha256(content).hexdigest())
        blob = hashlib.sha1(f"blob {len(yaml_bytes)}\0".encode() + yaml_bytes).hexdigest()
        monkeypatch.setattr(case, "DISMECH_BLOB", blob)
        return tmp_path, reference

    return make


def test_exact_disease_gene_protein_join_is_stable(captures):
    directory, registry = captures()
    result = case.read_variant(directory, registry)
    assert result == case.read_variant(directory, registry)
    assert result["dismech_variant"]["clinical_significance"] == "PATHOGENIC"
    assert result["dismech_variant"]["pointer"] == "/genetic/0/variants/4"
    assert result["dismech_variant"]["gene_id"] == "hgnc:8819"
    assert result["identity"]["gene_id"] == "HGNC:8819"
    assert (
        result["identity"]["registry_release"] == "2026_03"
        and result["uniprot_release"] == "2026_04"
    )
    assert result["uniprot_binding_feature"]["pointer"] == "/features/0"
    assert (
        result["identity"]["reference_amino_acid"] == "T"
        and result["identity"]["alternate_amino_acid"] == "M"
    )
    assert result["case_key"].startswith("pdxk-variant:")


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"hgnc": "HGNC:1"}, "HGNC cross-reference"),
        ({"amino_acid": "M"}, "Thr148 disagrees"),
        ({"classification": "BENIGN"}, "source classification mismatch"),
        ({"header_release": "2026_03"}, "response and release"),
        ({"feature_modifier": "UNSURE"}, "exact position 148"),
    ],
)
def test_validly_repinned_disagreements_are_rejected(captures, kwargs, message):
    with pytest.raises(ValueError, match=message):
        case.read_variant(*captures(**kwargs))


def test_stale_registry_rejected_even_for_same_accession(captures):
    directory, registry = captures()
    with pytest.raises(ValueError, match="identity or Thr148 disagrees"):
        case.read_variant(directory, {**registry, "sequence_version": 2})
    with pytest.raises(ValueError, match="sequence_sha256"):
        case.read_variant(directory, {**registry, "sequence_sha256": "0" * 64})


def test_dismech_object_hash_replays_independently(captures, monkeypatch):
    directory, registry = captures()
    monkeypatch.setattr(case, "DISMECH_BLOB", "0" * 40)
    with pytest.raises(ValueError, match="pinned Git blob"):
        case.read_variant(directory, registry)
