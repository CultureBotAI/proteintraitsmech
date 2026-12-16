"""Test counting shared InterPro groups for the 2026-12-15 PTM gap census."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import count_cached_pfam_gaps as gaps  # noqa: E402


def test_one_pair_per_profile_across_groups_and_locations(monkeypatch):
    empty = {"trait_category": "SEQ_FAMILY"}
    records = {
        "PF08041": empty, "PF00001": empty, "PF00002": empty,
        "PF00003": dict(empty, canonical_examples=[{"protein_id": "existing"}]),
        "PF00004": empty,
    }
    monkeypatch.setattr(gaps, "read_traits", lambda signatures: records)
    row = {
        "match_database": "PFAM", "match_database_version": "38.2", "match_accession": "PF00001",
        "protein_status": "reviewed", "protein_accession": "P00001", "location_start": 1,
        "location_end": 7, "protein_length": 20,
    }
    result = gaps.summarize({
        58: [row, dict(row, location_start=8, location_end=15), dict(row, match_accession="PF08041")],
        171: [row, dict(row, match_accession="PF00002"), dict(row, match_accession="PF00003"),
              dict(row, match_accession="PF00004", protein_status="unreviewed"),
              dict(row, match_accession="PF00005")],
    })
    assert result["profiles_seen"] == 6
    assert result["profiles_without_matching_record"] == 1
    assert result["empty_profiles"] == 4
    assert result["empty_with_reviewed_location"] == 3
    assert result["screened_controls"] == ["PF08041"]
    assert result["additional_traits"] == result["additional_pairs"] == 2
    assert result["distinct_reviewed_proteins"] == 1
    assert result["additional_by_category"] == {"SEQ_FAMILY": 2}
    with pytest.raises(ValueError, match="invalid reviewed"):
        gaps.summarize({58: [dict(row, location_end=21)]})
