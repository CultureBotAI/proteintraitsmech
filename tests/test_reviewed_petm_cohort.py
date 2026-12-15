"""Keep unmatched, shifted and repeated locations in the PetM research comparison."""

from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

pytest.importorskip("pyarrow", reason="the PetM research replayer reads frozen Parquet")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
from verify_reviewed_petm_cohort import compare  # noqa: E402


def test_preserves_interval_differences_and_counts_one_trait():
    def source(*intervals):
        return {"taxonomy_id": "1", "provider_locations": [
            {"start": start, "end": end} for start, end in intervals
        ]}

    def native(target, start, end):
        return SimpleNamespace(target_name=target, alignment_from=start, alignment_to=end,
                               envelope_from=1, envelope_to=30, hmm_from=1, hmm_to=25,
                               domain_score="30.0", full_score="31.0")

    targets = {
        "exact": source((3, 20)), "shifted": source((1, 30)), "missing": source((2, 19)),
        "repeated": source((2, 17), (2, 17)),
    }
    summary = compare(targets, [
        native("exact", 3, 20), native("shifted", 3, 22), native("repeated", 2, 17),
    ])
    assert summary == {
        "traits": 1, "reviewed_protein_trait_pairs": 4, "distinct_taxa": 1,
        "provider_locations": 5, "native_domains": 3, "pairs_with_exact_intervals": 1,
        "pairs_with_different_intervals": 2, "pairs_with_no_domain": 1,
        "missing_intervals": 3, "extra_intervals": 1,
    }
    assert targets["shifted"]["extra_intervals"] == [(3, 22)]
    assert targets["shifted"]["missing_intervals"] == [(1, 30)]
    assert targets["repeated"]["missing_intervals"] == [(2, 17)]
    assert targets["missing"]["comparison"] == "no_domain"
