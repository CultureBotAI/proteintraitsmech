"""Tests for the pinned CP12 source receipt, #1623, 2026-12-13."""

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import cp12_api_evidence as cp12  # noqa: E402


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    residues = "A" * 124
    sequence_sha = cp12.digest(residues.encode("ascii"))
    entry = {
        "primaryAccession": "O22914", "entryType": "UniProtKB reviewed (Swiss-Prot)",
        "organism": {"taxonId": 3702, "scientificName": "Arabidopsis thaliana"},
        "entryAudit": {"entryVersion": 130, "sequenceVersion": 1},
        "sequence": {"length": 124, "value": residues},
        "uniProtKBCrossReferences": [{"database": "Pfam", "id": "PF02672"}],
    }
    body = json.dumps(entry).encode()
    headers = (b"HTTP/2 200 \r\ncontent-type: application/json\r\n"
               b"date: Sun, 13 Dec 2026 08:50:31 GMT\r\nx-uniprot-release: 2026_04\r\n"
               b"x-uniprot-release-date: 04-November-2026\r\n\r\n")
    row = {"protein_id": cp12.PROTEIN_ID, "reviewed": True, "taxon_id": "NCBITaxon:3702",
           "uniprot_release": "2026_03", "sequence_version": 1, "sequence_length": len(residues),
           "sequence": residues, "sequence_sha256": sequence_sha}
    registry = tmp_path / "protein_registry.jsonl"
    registry.write_bytes(json.dumps(row).encode() + b"\n")
    for key, value in {"BODY_SHA256": cp12.digest(body), "HEADERS_SHA256": cp12.digest(headers),
                       "SEQUENCE_SHA256": sequence_sha, "REGISTRY_SHA256": cp12.digest(registry.read_bytes())}.items():
        monkeypatch.setattr(cp12, key, value)
    return body, headers, registry


def test_receipt_identifies_the_three_distinct_records(inputs):
    receipt = cp12.build_receipt(*inputs)
    assert receipt["historical_example"]["fetched_at"] == "2026-07-03"
    assert receipt["historical_example"]["historical_response_verified"] is False
    assert receipt["source"]["uniprot_release"] == "2026_04"
    assert receipt["source"]["retrieved_at"] == "2026-12-13T08:50:31Z"
    assert receipt["registry_reference"]["uniprot_release"] == "2026_03"
    assert receipt["observation"]["cross_reference"] == {"database": "Pfam", "id": "PF02672"}
    saved = cp12.receipt_bytes(receipt)
    assert cp12.receipt_bytes(json.loads(saved)) == saved
    assert (b"A" * 124) not in saved


@pytest.mark.parametrize("target", ["body", "headers", "registry"])
def test_hashes_cover_raw_bytes(inputs, target):
    body, headers, registry = inputs
    if target == "body":
        body += b"\n"
    elif target == "headers":
        headers += b"\r\n"
    else:
        registry.write_bytes(registry.read_bytes() + b'{"protein_id":"unselected"}\n')
    with pytest.raises(ValueError, match="SHA-256|hash differs"):
        cp12.build_receipt(body, headers, registry)


@pytest.mark.parametrize(("keys", "value", "reason"), [
    (("primaryAccession",), "O22915", "primary accession"),
    (("entryType",), "UniProtKB unreviewed (TrEMBL)", "reviewed primary"),
    (("organism", "taxonId"), "3702", "source organism"),
    (("entryAudit", "sequenceVersion"), True, "source entry or sequence version"),
    (("sequence", "value"), "B" * 124, "source sequence"),
    (("uniProtKBCrossReferences",), [{"database": "Other", "id": "PF02672"}], "Pfam PF02672"),
])
def test_source_facts_must_match_even_with_matching_file_hashes(inputs, monkeypatch, keys, value, reason):
    body, headers, registry = inputs
    entry = json.loads(body)
    parent = entry if len(keys) == 1 else entry[keys[0]]
    parent[keys[-1]] = value
    body = json.dumps(entry).encode()
    monkeypatch.setattr(cp12, "BODY_SHA256", cp12.digest(body))
    with pytest.raises(ValueError, match=reason):
        cp12.build_receipt(body, headers, registry)


def test_conflicting_or_repeated_release_header_rejected(inputs, monkeypatch):
    body, headers, registry = inputs
    headers = headers.replace(b"x-uniprot-release: ", b"x-uniprot-release: 2026_03\r\nx-uniprot-release: ")
    monkeypatch.setattr(cp12, "HEADERS_SHA256", cp12.digest(headers))
    with pytest.raises(ValueError, match="header x-uniprot-release"):
        cp12.build_receipt(body, headers, registry)


@pytest.mark.parametrize(("field", "value"), [
    ("uniprot_release", "2026_04"), ("reviewed", 1),
    ("sequence", "G" * 124), ("sequence_sha256", "0" * 64),
])
def test_registry_must_match_residues_release_and_identity(inputs, monkeypatch, field, value):
    body, headers, registry = inputs
    row = json.loads(registry.read_bytes())
    row[field] = value
    data = json.dumps(row).encode() + b"\n"
    registry.write_bytes(data)
    monkeypatch.setattr(cp12, "REGISTRY_SHA256", cp12.digest(data))
    with pytest.raises(ValueError, match="registry sequence or identity"):
        cp12.build_receipt(body, headers, registry)
