"""Checks for the read-only Swiss-Prot coverage census."""

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import audit_example_mappings as audit  # noqa: E402


def test_flat_file_identifier_boundaries_and_evidence_limits():
    raw = b"""ID   SAMPLE
DE            EC=1.2.3.4 {ECO:0000000};
DE            EC=1.2.3.-;
CC   -!- CATALYTIC ACTIVITY:
CC       Reaction=example;
CC         Xref=Rhea:RHEA:12345, Rhea:RHEA-COMP:4567;
CC         Evidence={ECO:0000269|PubMed:12345};
CC       PhysiologicalDirection=left-to-right; Xref=Rhea:RHEA:12346;
CC   -!- CATALYTIC ACTIVITY:
CC       Reaction=other; Xref=Rhea:RHEA:33333; Evidence={ECO:0000250};
CC   -!- CATALYTIC ACTIVITY: [Isoform 2]:
CC       Reaction=another; Xref=Rhea:RHEA:67890;
DR   Gene3D; G3DSA:1.2.3.4; Description; 1.
DR   GO; GO:0000001; F:example; ND:Mock.
DR   GO; GO:0000002; P:example; IDA:Mock.
DR   GO; GO:0000003; P:example; IEA:Mock.
DR   ComplexPortal; CPX-1; -.
DR   Pfam; PF00001; Label; 2.
DR   Pfam; PF00001; Label; 1.
DR   Other; PF00002; -.
"""
    direct, tagged = audit.direct_ids(raw)
    assert direct == {
        "EC:1.2.3.4", "RHEA:12345", "CATH:1.2.3.4", "GO:0000002",
        "ComplexPortal:CPX-1", "Pfam:PF00001", "RHEA:33333", "GO:0000003",
    }
    assert tagged == {"RHEA:12345", "GO:0000002"}


def test_example_and_trait_denominators_are_distinct():
    ex = {"protein_id": "UniProtKB:P12345", "sequence": "ABC"}
    record = {"identifier": "T:1", "canonical_examples": [ex, ex]}
    traits, examples, gaps, _, _ = audit.inventory([("f", record)], {})
    assert traits["WITHOUT_COORDINATES"] == 1 and examples["WITHOUT_COORDINATES"] == 2
    assert not gaps
    with pytest.raises(ValueError, match="duplicate"):
        audit.inventory([("f", record), ("g", record)], {})


@pytest.mark.parametrize("flag", ["Fragment", "Fragments"])
def test_fragment_only_alias_is_not_a_secondary_lead(flag):
    raw = b"ID   EXAMPLE\nAC   P12345; P12346;\n"
    fragment = raw + f"DE   Flags: {flag};\n".encode()
    gaps = {"T:1": "other_accession"}
    existing = {"UniProtKB:P12346": [("T:1", 3, "NCBITaxon:1", False)]}

    def counts(rows):
        result = audit.mapping_counts(rows, gaps, existing, {}, set())
        assert result["reviewed_entries"] == len(rows)
        return result["groups"]["other_accession"]["secondary_lead"]

    assert counts([raw]) == 1
    assert counts([fragment]) == 0
    assert counts([fragment, raw.replace(b"P12345", b"P12347")]) == 1
    assert counts([raw, fragment.replace(b"P12345; P12346", b"P12346")]) == 0


def test_hits_on_another_carrier_cannot_verify_an_existing_example():
    raw = b"""ID   EXAMPLE
AC   P12345; P12347;
DT   01-JAN-2000, sequence version 3.
OX   NCBI_TaxID=1;
DR   Pfam; PF00001; Label; 2.
DR   Pfam; PF00002; Label; 1.
DR   Pfam; PF00004; Label; 1.
SQ   SEQUENCE
     ACD
"""
    pid = "UniProtKB:P12345"
    ref = {"sequence_sha256": audit.digest(b"ACD"), "sequence_version": 3,
           "taxon_id": "NCBITaxon:1", "sequence_length": 3,
           "reviewed": True, "uniprot_release": audit.RELEASE}
    class LookupOnly(dict):
        def __iter__(self):
            raise AssertionError("do not scan the gap dictionary per protein")

    gaps = LookupOnly({"Pfam:PF00001": "registry", "Pfam:PF00002": "empty",
                       "Pfam:PF00003": "other_accession", "Pfam:PF00004": "registry"})
    existing = {
        pid: [("Pfam:PF00001", 3, "NCBITaxon:1", True)],
        "UniProtKB:P12346": [("Pfam:PF00004", 3, "NCBITaxon:1", True)],
        "UniProtKB:P12347": [("Pfam:PF00003", 3, "NCBITaxon:1", False)],
    }
    fragment = raw.replace(b"P12345", b"P12346").replace(b"\nDT", b"\nDE   Flags: Fragments;\nDT")

    def groups(reference):
        return audit.mapping_counts([raw, fragment], gaps, existing, {pid: reference},
                                    {"Pfam:PF00002"})["groups"]

    counts = groups(ref)
    assert counts["registry"]["direct"] == 2
    assert counts["registry"]["same_example"] == counts["registry"]["same_reference"] == 1
    assert counts["registry"]["also_stored"] == 1
    assert counts["registry"]["same_reference_protein_scope"] == 0
    assert counts["empty"]["pairs"] == counts["empty"]["direct_registry_protein_scope"] == 1
    assert counts["other_accession"]["secondary_lead"] == 1
    assert counts["other_accession"]["primary"] == 0
    for field, value in (("taxon_id", "NCBITaxon:2"), ("sequence_version", 4),
                         ("sequence_sha256", "a" * 64), ("uniprot_release", "2025_01")):
        assert not groups({**ref, field: value})["registry"]["same_reference"]


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("code_on_registry_protein", [False, True])
def test_function_codes_must_be_on_the_matching_protein(reverse, code_on_registry_protein):
    """#1998. Two proteins share the terms. Only one agrees with the registry."""
    def entry(accession, accepted):
        eco, go_code = ("0000269", "IDA") if accepted else ("0000250", "IEA")
        return f"""ID   EXAMPLE
AC   {accession};
DT   01-JAN-2000, sequence version 3.
OX   NCBI_TaxID=1;
CC   -!- CATALYTIC ACTIVITY:
CC       Reaction=test; Xref=Rhea:RHEA:12345;
CC         Evidence={{ECO:{eco}}};
DR   GO; GO:0000002; P:example; {go_code}:Mock.
SQ   SEQUENCE
     ACD
""".encode()

    pid = "UniProtKB:P12345"
    registry = {pid: {"sequence_sha256": audit.digest(b"ACD"), "sequence_version": 3,
                      "taxon_id": "NCBITaxon:1", "sequence_length": 3,
                      "reviewed": True, "uniprot_release": audit.RELEASE}}
    rows = [entry("P12345", code_on_registry_protein), entry("P12346", not code_on_registry_protein)]
    if reverse:
        rows.reverse()
    gaps = {"RHEA:12345": "empty", "GO:0000002": "registry"}
    existing = {pid: [("GO:0000002", 3, "NCBITaxon:1", False)] * 2}
    counts = audit.mapping_counts(rows, gaps, existing, registry, set(gaps))["groups"]
    for group in ("empty", "registry"):
        assert counts[group]["pairs"] == 2
        assert counts[group]["explicit_code"] == counts[group]["direct_registry"] == 1
        assert counts[group]["explicit_code_registry"] == int(code_on_registry_protein)
    assert counts["registry"]["same_reference"] == 1
    assert counts["registry"]["same_example_code"] == int(code_on_registry_protein)
    assert counts["registry"]["same_reference_code"] == int(code_on_registry_protein)
