"""Check role evidence and receipt safeguards for the 2026-12-26 dry runs."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import check_pet54_admission as pet  # noqa: E402
import m5_registry_cohort_20261226 as cohort  # noqa: E402
import m5_registry_discovery_20261226 as discovery  # noqa: E402


def record(function):
    return f"DE   RecName: Full=Carrier;\nCC   -!- FUNCTION: {function}\n//\n".encode()


def test_registry_launchers_match_original_receipts():
    assert discovery.file_hash(Path(discovery.__file__)) == cohort.HELPER
    assert discovery.file_hash(Path(cohort.__file__)) == (
        "95f3933789f83e9460e356cddc44c6c1b899860e8bfd64d7ae61675b190db224"
    )


@pytest.mark.parametrize("text", [
    "May mediate vesicle fusion.", "Does not mediate vesicle fusion.",
    "Required for translation. Vesicle fusion was assayed.",
    "Involved in translation and possibly in endocytosis.",
])
def test_role_requires_affirmative_support(text):
    assert discovery.role(record(text)) == (None, "no_affirmative_housekeeping_role")


@pytest.mark.parametrize("text", [
    "SNARE required for retrograde vesicle fusion.",
    "Mediates vesicular transport.",
])
def test_historical_exclusions_are_not_biological_negatives(text):
    """Reproduce #1902 on the frozen launcher. A new selector needs its own review."""
    assert discovery.role(record(text)) == (None, "no_affirmative_housekeeping_role")


@pytest.mark.parametrize("answer", ["direct", "hold"])
def test_decision_binds_the_entire_source_entry(tmp_path, monkeypatch, answer):
    raw = record("Mediates vesicle fusion.")
    proof, reason = discovery.role(raw)
    assert not reason and proof["field"] == "CC FUNCTION"
    monkeypatch.setattr("builtins.input", lambda _: answer + " recorded review rationale")
    reviews = cohort.Reviews()
    result = reviews.inspect("example", proof, raw, "Carrier")
    assert result == (answer == "direct")
    saved = tmp_path / "review.json"
    saved.write_bytes(reviews.finish())
    replay = cohort.Reviews(saved)
    assert replay.inspect("example", proof, raw, "Carrier") == result
    assert replay.finish() == saved.read_bytes()
    with pytest.raises(ValueError, match="invalid direct-role decision"):
        cohort.Reviews(saved).inspect("example", proof, raw + b"extra\n", "Carrier")
    with pytest.raises(ValueError, match="role span drift"):
        cohort.Reviews(saved).inspect("example", proof, raw.replace(b"fusion", b"fission"), "Carrier")
    with pytest.raises(ValueError, match="unused role decision"):
        cohort.Reviews(saved).finish()


def test_no_expansion_on_changed_control(tmp_path):
    path = tmp_path / "verified.json"
    path.write_bytes(cohort.q.serialized({
        "plan_sha256": cohort.digest(b"reviewed"), "replay": "byte-identical",
        "totals": {"pairs": 1, "traits": 1}, "prefix": {"pairs": 420, "traits": 357, "skips": 33},
        "artifacts": {"control.json": cohort.digest(b"reviewed candidate")},
    }))
    (tmp_path / "control.json").write_bytes(b"changed candidate")
    with pytest.raises(ValueError, match="control receipt changed"):
        cohort.verify_gate(tmp_path, b"reviewed")
    with pytest.raises(ValueError, match="control verification"):
        cohort.verify_gate(tmp_path, b"different")


def test_versioned_model_cannot_reserve_a_second_carrier():
    rows = [{"trait_id": t, "protein_id": p} for t, p in
            [("Pfam:PF28459.2", "first"), ("Pfam:PF28459", "second")]]
    with pytest.raises(ValueError, match="overlap"):
        pet.counts("reserved", rows)


def test_archive_root_is_the_main_checkout(tmp_path, monkeypatch):
    monkeypatch.setattr(pet, "git", lambda *_: str(tmp_path / ".git").encode() + b"\n")
    assert pet.input_root() == tmp_path
    monkeypatch.setattr(pet, "git", lambda *_: b"../.git\n")
    with pytest.raises(ValueError, match="primary checkout"):
        pet.input_root()
