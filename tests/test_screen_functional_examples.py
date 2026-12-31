"""Regression checks for the #1997 follow-up discovery screen."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import screen_functional_examples as screen  # noqa: E402


def test_strict_evidence_is_local_to_one_assertion():
    raw = b"""ID   SAMPLE
CC   -!- CATALYTIC ACTIVITY:
CC       Reaction=first; Xref=Rhea:RHEA:12345;
CC         Evidence={ECO:0000305|PubMed:12, ECO:0000269|PubMed:34};
CC       PhysiologicalDirection=left-to-right; Xref=Rhea:RHEA:12346;
CC         Evidence={ECO:0000269|PubMed:56};
CC   -!- CATALYTIC ACTIVITY:
CC       Reaction=second; Xref=Rhea:RHEA:67890;
CC       PhysiologicalDirection=right-to-left;
CC         Evidence={ECO:0000269|PubMed:78};
CC   -!- CATALYTIC ACTIVITY: [Isoform 2]:
CC       Reaction=other; Xref=Rhea:RHEA:56789; Evidence={ECO:0000269|PubMed:90};
DR   GO; GO:0000001; F:term; IDA:Mock.
DR   GO; GO:0000002; F:other; TAS:Mock.
DR   GO; GO:0000003; F:other; IDA:.
"""
    assert screen.direct_support(raw) == {
        "RHEA:12345": ["ECO:0000269|PubMed:34"], "GO:0000001": ["IDA:Mock"],
    }


@pytest.mark.parametrize("change", [
    b"Xref=Rhea:RHEA:12345, Rhea:RHEA:22222; Evidence={ECO:0000269|PubMed:12};",
    b"Xref=Rhea:RHEA:12345; Evidence={ECO:0000269|other:34};",
    b"Xref=Rhea:RHEA:12345; Evidence={ECO:0000304|PubMed:12};",
    b"Xref=Rhea:RHEA:12345; Reaction=b; Evidence={ECO:0000269|PubMed:12};",
])
def test_ambiguous_or_insufficient_reaction(change):
    raw = b"ID   X\nCC   -!- CATALYTIC ACTIVITY:\nCC       Reaction=a; " + change
    assert not screen.direct_support(raw)


@pytest.mark.parametrize("fields", [
    b"Reaction=; Xref=Rhea:RHEA:12345;",
    b"Reaction=  ; Xref=Rhea:RHEA:12345;",
    b"Reaction=a; Note=other, Rhea:RHEA:12345;",
    b"Reaction=a; Xref=ChEBI:CHEBI:1234; Xref=Rhea:RHEA:12345;",
])
def test_malformed_master_is_not_a_direct_assertion(fields):
    raw = b"ID   X\nCC   -!- CATALYTIC ACTIVITY:\nCC       " + fields
    assert not screen.direct_support(raw + b" Evidence={ECO:0000269|PubMed:12};")


def test_altered_control_fails_before_replay():
    with pytest.raises(ValueError, match="control assertions"):
        screen.check_control([{"trait": "GO:0047746"}] * 2)


def test_release_conflict_diagnostic_rejects_other_reference_drift():
    ref = {"protein_label": "one", "uniprot_release": screen.RELEASE}
    later = {**ref, "uniprot_release": screen.LATER}
    screen.check_release_change(ref, later)
    for change in ({"protein_label": "two"}, {"uniprot_release": screen.RELEASE}):
        with pytest.raises(ValueError, match="release-only"):
            screen.check_release_change(ref, {**later, **change})


def test_legacy_and_reservations_never_mix_proteins():
    ref = {"protein_id": "UniProtKB:P12345", "sequence_length": 5, "taxon_id": "NCBITaxon:1",
           "protein_label": "example"}
    example = {**ref, "reviewed": True, "source": "SWISSPROT_PROFILE"}
    tid = "GO:0000001"
    rec = {"identifier": tid, "trait_axis": "FUNCTION", "label": "sample",
           "definition": "An example for this test.", "canonical_examples": [example]}
    empty = (set(), set())

    def outcome(items, reserved=empty):
        return screen.hold(tid, {**rec, "canonical_examples": items}, ref, ["IDA:Mock"], reserved)

    assert outcome([example]) == "screened"
    assert outcome([example], ({tid}, set())) == "reserved"
    assert outcome([example], (set(), {ref["protein_id"]})) == "reserved"
    assert outcome([example, example]) == "ambiguous_example"
    for key in ("protein_id", "taxon_id", "sequence_length"):
        assert not screen.specific_examples({"canonical_examples": [{**example, key: "other"}]}, ref)
    for key in ("sequence_version", "protein_label", "uniprot_release", "qualification_status"):
        assert outcome([{**example, key: "other"}]) == "legacy_metadata"


def test_summary_mixed_dispositions_and_reservations():
    def pair(tid, num, status):
        return {"source": "GO", "taxon": screen.TAXON, "trait": tid,
                "protein": str(num), "disposition": status}

    counts = screen.summary([pair("GO:1", 1, "reserved"), pair("GO:1", 2, "screened"),
                             pair("GO:2", 2, "screened"), pair("GO:3", 1, "reserved"),
                             pair("GO:4", 3, "outside_strict_evidence")])["GO"]
    assert counts["traits"] == 4 and counts["pairs"] == 5
    assert counts["screened_traits"] == 2 and counts["screened_proteins"] == 1
    assert counts["reserved_only"] == 1


def test_existing_protein_is_never_borrowed_for_another_go_example(monkeypatch):
    raw = b"ID   X\nAC   P12345;\nDR   GO; GO:0000001; F:term; IDA:Test.\n"
    ref = {"protein_id": "UniProtKB:P12345", "sequence_length": 3, "taxon_id": "NCBITaxon:1"}
    refs = {ref["protein_id"]: ref}
    rec = {"canonical_examples": [{**ref, "protein_id": "UniProtKB:P99999"}]}
    inputs = ([raw], refs, {"GO:0000001": ("f", rec)}, ({"GO:0000001"}, set()))
    monkeypatch.setattr(screen.audit, "registry_agrees", lambda *args: True)
    assert screen.collect_pairs(*inputs) == ([], 1)
    rec["canonical_examples"].append(ref)
    pairs, n = screen.collect_pairs(*inputs)
    assert n == 1 and [(p["trait"], p["protein"]) for p in pairs] == [("GO:0000001", ref["protein_id"])]
    with pytest.raises(ValueError, match="incomplete release"):
        screen.scan(*inputs)


def test_plant_overlap_requires_both_sources_on_one_screened_carrier():
    import check_functional_receipts as receipts

    def pair(pid, trait, **overrides):
        return {"protein": pid, "trait": trait, "status": "DISCOVERY_ONLY",
                "taxon": screen.TAXON, "disposition": "screened", **overrides}

    rows = [pair("a", "GO:1"), pair("b", "RHEA:1"), pair("a", "RHEA:1", disposition="reserved"),
            pair("b", "GO:1", status="HOLD_RELEASE_CONFLICT"), pair("a", "RHEA:2", taxon="other"),
            pair(screen.PID, "RHEA:3"), pair(screen.PID, "GO:3"), pair("b", "GO:0047746")]
    assert receipts.paired_plant_screen(rows)["proteins"] == 0
    rows.extend([pair("a", "RHEA:3"), pair("a", "GO:1"), pair("b", "GO:1"), pair("a", "GO:2")])
    assert receipts.paired_plant_screen(rows) == {
        "proteins": 2, "distinct_traits": {"GO": 2, "RHEA": 2},
    }


def test_receipt_needs_matching_provider_and_release():
    from types import SimpleNamespace

    import check_functional_receipts as receipts

    receipt = {"network_action_performed": True, "expected_uniprot_release": screen.RELEASE,
               "observed_uniprot_release": screen.RELEASE, "batch_id": "test"}
    verified = SimpleNamespace(receipt=receipt, request_plan={"acquisition_mode": "UNIPROT_REST"},
                               receipt_sha256="test", candidate_jsonl_bytes=b"",
                               membership_registry_jsonl_bytes=b"")
    assert receipts.counts([], verified, {})["matches"] == []
    for key, value in [("network_action_performed", False), ("expected_uniprot_release", "2025_01"),
                       ("observed_uniprot_release", screen.LATER)]:
        verified.receipt = {**receipt, key: value}
        with pytest.raises(ValueError, match="same-release"):
            receipts.counts([], verified, {})
    verified.receipt = receipt
    verified.request_plan["acquisition_mode"] = "OFFLINE_FIXTURE"
    with pytest.raises(ValueError, match="same-release"):
        receipts.counts([], verified, {})
