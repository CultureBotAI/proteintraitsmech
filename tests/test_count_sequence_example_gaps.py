"""Check disjoint sequence coverage and accession-only joins for the #1569 audit."""

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import count_sequence_example_gaps as audit  # noqa: E402


PID = "UniProtKB:P12345"
OTHER = "UniProtKB:Q12345"
SNAPSHOT = {
    "protein_id": PID,
    "sequence_length": 3,
    "sequence_sha256": hashlib.sha256(b"ACD").hexdigest(),
    "sequence_version": 2,
    "uniprot_release": "2026_03",
}
REFERENCE = {
    **SNAPSHOT,
    "sequence": "ACD",
    "reviewed": True,
    "protein_label": "test",
    "taxon_id": "NCBITaxon:1",
    "taxon_label": "test",
}


def test_count_each_trait_once_and_keep_accession_and_isa_separate(monkeypatch):
    qualified = {
        **REFERENCE,
        "qualification_status": "QUALIFIED",
        "source": "UNIPROT_GROUNDING",
        "trait_occurrences": [{"scope": "WHOLE_PROTEIN"}],
    }
    del qualified["sequence"]
    records = {
        "Pfam:empty": [],
        "Pfam:qual": [qualified],
        "Pfam:both": [qualified, {"protein_id": OTHER, "sequence": "AC"}],
        "Pfam:legacy_inline": [{"sequence": "CD", "sequence_length": 2}],
        "Pfam:legacy_exact": [SNAPSHOT],
        "Pfam:registry": [{"protein_id": PID, "sequence": "ACD", "sequence_length": 99}],
        "Pfam:external": [{"protein_id": OTHER}, {"protein_id": OTHER}],
        "Pfam:other": [{"protein_id": "example:Other"}],
    }
    trait_data = [
        (Path("data/traits/test.yaml"), {"identifier": tid, "canonical_examples": ex})
        for tid, ex in records.items()
    ]
    monkeypatch.setattr(audit, "trait_records", lambda *args: iter(trait_data))
    report = audit.audit(
        None, None, [], {PID: REFERENCE}, {PID: True, OTHER: False}, {"Pfam:empty"}
    )
    assert report["disjoint_trait_classes"] == {
        "inline_and_qualified": 1,
        "inline_without_qualified": 1,
        "qualified_without_inline": 1,
        "legacy_exact_snapshot_only": 1,
        "registry_accession_match_only": 1,
        "other_uniprot_accession_only": 1,
        "example_without_valid_uniprot_accession": 1,
        "no_canonical_example": 1,
    }
    assert report["example_entries"]["all"] == 9
    assert report["traits"]["strict_gap"] == 4
    assert report["traits"]["strict_gap_with_isa"] == 1
    assert report["traits"]["strict_gap_reviewed_accession_match"] == 2
    assert report["traits"]["strict_gap_reviewed_nonfragment_match"] == 1
    assert report["distinct_reviewed_accessions_among_gap_matches"] == 2


def test_disagreeing_snapshots_do_not_count_as_exact_or_trusted_inline():
    assert not audit.protein_flags({**SNAPSHOT, "sequence_version": 3}, REFERENCE, {}, "", 0)
    assert not audit.protein_flags({**SNAPSHOT, "sequence": "AAA"}, REFERENCE, {}, "", 0)
    with pytest.raises(ValueError, match="qualified example"):
        audit.protein_flags({**SNAPSHOT, "qualification_status": "QUALIFIED"}, None, {}, "", 0)
