"""After #1987, 2026-12-30. Offline slot reconciliation tests on invented inputs."""

from copy import deepcopy
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import review_slots_1987 as audit  # noqa: E402


@pytest.fixture
def example(monkeypatch):
    record = dict(identifier="sample", canonical_examples=[
        dict(protein_id="one", taxon_id="plant"),
        dict(protein_id="two", taxon_id="yeast")])
    entry = dict(trait_id="sample", source="InterPro", path="record.yaml", blob="base",
                 matches=[dict(protein_id="one", number=1, stored=True, profile=True),
                          dict(protein_id="two", number=2, stored=True, profile=True)])

    def git(*args):
        if args == ("rev-parse", audit.BASE + ":record.yaml"):
            return b"base\n"
        assert args == ("cat-file", "blob", "base")
        return json.dumps(record).encode()

    monkeypatch.setattr(audit, "git", git)
    return dict(source="InterPro", trait="sample", blob="base",
                choices=[("two", 2, "yeast"), ("one", 1, "plant")], entry=entry)


def test_preserve_both_original_positions_in_review_order(example):
    before = deepcopy(example)
    row = audit.target(**example)
    assert row["selector"] == "canonical_examples[1] two yeast | canonical_examples[0] one plant"
    assert example == before


@pytest.mark.parametrize("choice", [
    ("one", 0, "plant"), ("one", True, "plant"), ("one", 1, "yeast"),
    ("two", 1, "yeast"), ("two", 3, "yeast"), ("one", 1, "plant"),
])
def test_wrong_or_duplicate_slot(example, choice):
    example["choices"][0] = choice
    with pytest.raises(ValueError):
        audit.target(**example)


@pytest.mark.parametrize("field", ["trait_id", "source", "blob"])
def test_reject_drift(example, field):
    example["entry"][field] = "replacement"
    with pytest.raises(ValueError):
        audit.target(**example)


@pytest.mark.parametrize("field", ["stored", "profile"])
def test_require_both_classification_checks(example, field):
    example["entry"]["matches"][1][field] = False
    with pytest.raises(ValueError):
        audit.target(**example)


def test_repeated_carrier_and_duplicate_trait_are_distinct_cases():
    rows = [("a", "x", [("one", 1, "plant")]), ("b", "y", [("one", 2, "plant")])]
    assert audit.counts(rows) == (2, 2, 1)
    with pytest.raises(ValueError):
        audit.counts(rows + rows[:1])
