"""PTM #1947 follow-up, 2026-12-28. Exercise the inventory with synthetic records."""

import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import index_registry_gaps as task  # noqa: E402

TRAIT = "CDD:cd99000001"
PID = "UniProtKB:MOCK"
REFS = {PID: {"sequence_sha256": "a" * 64, "uniprot_release": "2026_03", "sequence_length": 4}}


def sample(extra=None):
    ex = {"protein_id": PID, "source": "SWISSPROT_PROFILE", "family_classifications": [TRAIT]}
    doc = {"identifier": TRAIT, "canonical_examples": [ex, {"protein_id": "other"}, extra or ex]}
    return task.entry(doc, task.CONTROL, "oid", REFS)


def test_count_all_positions_but_only_one_trait_and_one_protein():
    status, row = sample()
    assert [m["number"] for m in row["matches"]] == [1, 3]
    result = task.collect([[(TRAIT, status, row)]])
    assert result["records"] == result["stored_profile_traits"] == result["distinct_proteins"] == 1
    assert result["positions"] == 2
    assert result["by_source"] == {"CDD": 1}
    with pytest.raises(ValueError, match="duplicate trait"):
        task.collect([[(TRAIT, status, row)], [(TRAIT, "other_gap", None)]])


def test_backed_sibling_excludes_the_whole_record():
    assert sample({"protein_id": "other", "sequence": "AAAA"}) == ("backed", None)
    assert sample({"protein_id": PID, **REFS[PID]}) == ("backed", None)
    assert task.entry({"identifier": TRAIT}, "a", "b", REFS) == ("other_gap", None)


def test_same_example_must_have_both_markers():
    examples = [{"protein_id": PID, "source": "SWISSPROT_PROFILE"},
                {"protein_id": PID, "family_classifications": [TRAIT]}]
    status, row = task.entry({"identifier": TRAIT, "canonical_examples": examples}, "a", "b", REFS)
    assert task.collect([[(TRAIT, status, row)]])["stored_profile_traits"] == 0


def test_do_not_read_remainder_until_exact_replay():
    calls = []

    def reader(parts):
        calls.append(parts)
        return [[(TRAIT, *sample())]]

    args = {}, {task.CONTROL: "one", "b": "two"}, reader
    task.inventory("plan", *args, None)
    assert calls == []
    control = task.inventory("control", *args, None)
    assert json.loads(control)["records"] == 1
    with pytest.raises(ValueError, match="control replay"):
        task.inventory("full", *args, control + b" ")
    assert calls == [[[(task.CONTROL, "one")]]] * 2
    with pytest.raises(ValueError, match="differs from census"):
        task.inventory("full", *args, control)
    assert calls[-1][0][-1] == ("b", "two")
