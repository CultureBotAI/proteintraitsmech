"""Tests for the pinned CP12 source receipt, #1623, 2026-12-13."""

from dataclasses import replace
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import cp12_api_evidence as cp12  # noqa: E402


@pytest.fixture
def inputs(tmp_path, monkeypatch, request):
    accession = getattr(request, "param", "O22914")
    capture = cp12.CAPTURES[accession]
    residues = "A" * capture.length
    sequence_sha = cp12.digest(residues.encode("ascii"))
    cross_refs = [{"database": "Pfam", "id": "PF02672"}]
    if accession == "F4IAG2":
        cross_refs = [{"database": "Pfam", "id": family, "properties": [{"key": "MatchStatus", "value": value}]}
                      for family, value in (("PF13692", "1"), ("PF16760", "3"))]
    entry = {
        "primaryAccession": accession, "entryType": "UniProtKB reviewed (Swiss-Prot)",
        "organism": {"taxonId": 3702, "scientificName": "Arabidopsis thaliana"},
        "entryAudit": {"entryVersion": capture.entry_version, "sequenceVersion": 1},
        "sequence": {"length": capture.length, "value": residues},
        "uniProtKBCrossReferences": cross_refs,
    }
    body = json.dumps(entry).encode()
    headers = (f"HTTP/2 200 \r\ncontent-type: application/json\r\ndate: {capture.http_date}\r\n"
               "x-uniprot-release: 2026_04\r\nx-uniprot-release-date: 04-November-2026\r\n\r\n").encode()
    row = {"protein_id": capture.protein_id, "reviewed": True, "taxon_id": "NCBITaxon:3702",
           "uniprot_release": "2026_03", "sequence_version": 1, "sequence_length": len(residues),
           "sequence": residues, "sequence_sha256": sequence_sha}
    registry = tmp_path / "protein_registry.jsonl"
    registry.write_bytes(json.dumps(row).encode() + b"\n")
    monkeypatch.setitem(cp12.CAPTURES, accession, replace(capture, body_sha256=cp12.digest(body),
                        headers_sha256=cp12.digest(headers), sequence_sha256=sequence_sha))
    monkeypatch.setattr(cp12, "REGISTRY_SHA256", cp12.digest(registry.read_bytes()))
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
def test_hashes_cover_raw_bytes(inputs, target, monkeypatch):
    body, headers, registry = inputs
    if target == "body":
        body += b"\n"
    elif target == "headers":
        headers += b"\r\n"
    else:
        registry.write_bytes(registry.read_bytes() + b'{"protein_id":"unselected"}\n')
        # An unrelated addition is legal only in the live registry.
        monkeypatch.setattr(cp12, "_frozen_registry_bytes", registry.read_bytes)
    with pytest.raises(ValueError, match="SHA-256|hash differs"):
        cp12.build_receipt(body, headers, registry)


def test_registry_growth_keeps_the_exact_historical_receipt(inputs, monkeypatch):
    body, headers, registry = inputs
    original = registry.read_bytes()
    first = cp12.receipt_bytes(cp12.build_receipt(*inputs))
    monkeypatch.setattr(cp12, "_frozen_registry_bytes", lambda: original)
    unrelated = dict(json.loads(original), protein_id="UniProtKB:O22915")
    registry.write_bytes(json.dumps(unrelated).encode() + b"\n" + original)
    live = cp12.registry_carriers(registry.read_bytes(), {"UniProtKB:O22914"})
    assert live["UniProtKB:O22914"][1] == 2
    replay = cp12.build_receipt(body, headers, registry)
    assert replay["registry_reference"]["registry_line"] == 1
    assert cp12.receipt_bytes(replay) == first


@pytest.mark.parametrize(("mutation", "reason"), [
    ("missing", "missing registry carriers"),
    ("duplicate", "duplicate registry carrier"),
    ("changed", "live registry carrier changed"),
])
def test_live_registry_must_keep_one_exact_carrier(inputs, monkeypatch, mutation, reason):
    _, _, registry = inputs
    original = registry.read_bytes()
    monkeypatch.setattr(cp12, "_frozen_registry_bytes", lambda: original)
    if mutation == "missing":
        registry.write_bytes(b"")
    elif mutation == "duplicate":
        registry.write_bytes(original * 2)
    else:
        # Even metadata that the native source comparison does not use is pinned.
        changed = dict(json.loads(original), protein_label="changed")
        registry.write_bytes(json.dumps(changed).encode() + b"\n")
    with pytest.raises(ValueError, match=reason):
        cp12.build_receipt(*inputs)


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
    monkeypatch.setitem(cp12.CAPTURES, "O22914", replace(cp12.CAPTURES["O22914"], body_sha256=cp12.digest(body)))
    with pytest.raises(ValueError, match=reason):
        cp12.build_receipt(body, headers, registry)


def test_conflicting_or_repeated_release_header_rejected(inputs, monkeypatch):
    body, headers, registry = inputs
    headers = headers.replace(b"x-uniprot-release: ", b"x-uniprot-release: 2026_03\r\nx-uniprot-release: ")
    monkeypatch.setitem(cp12.CAPTURES, "O22914", replace(cp12.CAPTURES["O22914"], headers_sha256=cp12.digest(headers)))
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


@pytest.mark.parametrize("inputs", ["F4IAG2"], indirect=True)
def test_two_traits_from_one_response_keep_separate_originals_and_memberships(inputs, monkeypatch, tmp_path):
    import reconcile_cp12_api_example as cli

    body, headers, registry = inputs
    traits = ("Pfam:PF13692", "Pfam:PF16760")
    receipts = [cp12.build_receipt(body, headers, registry, trait) for trait in traits]
    first, second = receipts
    assert first["source"] == second["source"]
    assert first["source"]["retrieved_at"] == "2026-12-13T09:56:15Z"
    assert first["source"]["catalog_id"] == "source:uniprot:F4IAG2-json"
    assert first["registry_reference"] == second["registry_reference"]
    assert first["historical_example"]["record_sha256"] != second["historical_example"]["record_sha256"]
    with pytest.raises(ValueError, match="does not match selected trait"):
        cli.reconcile(tmp_path, first, apply=True, trait="Pfam:PF16760")
    for receipt, trait, match_status in zip(receipts, traits, ("1", "3")):
        history = receipt["historical_example"]
        assert history["trait_id"] == trait and history["fetched_at"] == "2026-07-03"
        assert history["protein_id"] == "UniProtKB:F4IAG2"
        assert receipt["observation"] == {
            "trait_id": trait, "protein_id": "UniProtKB:F4IAG2", "taxon_id": "NCBITaxon:3702",
            "scope": "protein_family_membership",
            "cross_reference": {"database": "Pfam", "id": trait.split(":")[1],
                                "properties": [{"key": "MatchStatus", "value": match_status}]},
        }
    entry = json.loads(body)
    entry["uniProtKBCrossReferences"].pop()
    body = json.dumps(entry).encode()
    monkeypatch.setitem(cp12.CAPTURES, "F4IAG2", replace(cp12.CAPTURES["F4IAG2"], body_sha256=cp12.digest(body)))
    with pytest.raises(ValueError, match="PF16760 cross-reference"):
        cp12.build_receipt(body, headers, registry, "Pfam:PF16760")
    with pytest.raises(ValueError, match="body SHA-256"):
        cp12.build_receipt(body, headers, registry, "Pfam:PF02672")
