"""PTM #1947, 2026-12-28. Exercise private context-audit gates with synthetic data."""

import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_registry_context_audit as audit  # noqa: E402
from test_m5_filtered_role_review import PATH, PID, TRAIT, make_case  # noqa: E402


def test_only_pinned_missing_skips_in_original_order():
    groups = {"done": ["A"], "cap": ["B"], TRAIT: ["C", PID]}
    batch = {"rows": [{"trait_id": "done"}], "skipped": [
        {"trait_id": "cap", "position": 2, "reason": audit.CAP},
        {"trait_id": TRAIT, "position": 3, "reason": audit.MISSING}],
        "order_sha256": audit.digest(audit.serialized(list(groups.items())))}
    assert audit.selected(batch, groups) == [(3, TRAIT, ["C", PID])]
    with pytest.raises(ValueError, match="shortlist drift"):
        audit.selected(batch, {**groups, TRAIT: [PID, "C"]})
    with pytest.raises(ValueError, match="incomplete partition"):
        audit.selected({**batch, "skipped": batch["skipped"][1:]}, groups)
    for pos in [0, 1, True, 4]:
        batch["skipped"][1]["position"] = pos
        with pytest.raises(ValueError, match="overlapping skip"):
            audit.selected(batch, groups)


def test_do_not_substitute_another_stored_match():
    examples = [{"protein_id": "X"}, {"protein_id": PID}]
    ids = ["other", PID, "X"]
    assert audit.carrier(ids, examples) == PID
    with pytest.raises(ValueError, match="duplicate first"):
        audit.carrier(ids, examples + [examples[1]])


@pytest.mark.parametrize("mutation", ["truncated", "multiple", "fragment", "annotation",
                                      "empty", "malformed", "excluded", "missing", "duplicate"])
def test_source_guard(mutation):
    raw = make_case()["sources"][3][PID]
    line = next(x for x in raw.splitlines() if x.startswith(b"DR   "))
    changed = {
        "truncated": raw.split(b"//")[0],
        "multiple": raw + raw,
        "fragment": make_case(flags="Fragment")["sources"][3][PID],
        "annotation": make_case("A synthetic role.")["sources"][3][PID],
        "empty": make_case(" ")["sources"][3][PID],
        "malformed": raw.replace(line, b"CC   -!- FUNCTION : \n" + line),
        "excluded": raw.replace(b"Amber test unit", b"viral protein"),
        "missing": raw.replace(line, b""),
        "duplicate": raw.replace(line, line + b"\n" + line),
    }[mutation]
    with pytest.raises(ValueError):
        audit.entry_check(changed, TRAIT)


@pytest.mark.parametrize("preceding", [0, 11, 12, 14])
def test_inspection_does_not_assert_function_or_fill_in_capped_traits(monkeypatch, preceding):
    case = make_case(preceding=preceding)
    doc = json.loads(case["record_bytes"])
    original, = doc["canonical_examples"]
    doc["canonical_examples"] = [{"protein_id": PID, **original}]
    raw = yaml.safe_dump(doc, sort_keys=False).encode()
    # Invented record lacks required descriptive fields. Keep the real identity and rendering checks.
    monkeypatch.setattr(audit.d, "check_record", lambda *_: None)
    monkeypatch.setattr(audit.d, "git", lambda *_: b"oid")
    monkeypatch.setattr(audit.q, "schema_ok", lambda *_: True)

    def records(trait):
        assert trait == TRAIT
        return PATH, "oid", raw, doc

    args = (1, TRAIT, [PID]), records, case["sources"]
    with pytest.raises(ValueError, match="excluded record"):
        audit.inspect(*args, {PATH})
    row = audit.inspect(*args, set())
    assert row["original_hold"] == audit.MISSING and row["function_verified"] is False
    assert row["snapshot"]["classification_rank"] == preceding + 1
    if preceding >= 12:
        assert row["disposition"] == audit.CAP
        assert "added_fields" not in row and "projected_sha256" not in row
    else:
        assert row["disposition"] == "identity_only"
        assert row["prior"]["strict"] == 0 and row["projected"]["strict"] == 1
        assert row["projected"]["qualified"] == row["coordinate_claims"] == 0
        assert row["reversed_sha256"] == audit.digest(raw)
        assert set(row["added_fields"]) == set(audit.q.PIN_FIELDS)
    case["sources"][4][PID][1] = b"XXXX\n"
    with pytest.raises(ValueError, match="source integrity"):
        audit.inspect(*args, set())


def test_control_replay_gates_the_second_evaluation():
    visited = []

    def evaluate(pid):
        visited.append(pid)
        return {"protein_id": pid, "disposition": "identity_only"}

    args = {"scope": "test"}, ["a", "b"], evaluate
    assert json.loads(audit.run("plan", *args))["rows"] == [] and not visited
    control = audit.run("control", *args)
    assert visited == ["a"]
    for invalid in (None, control + b"\n"):
        visited.clear()
        with pytest.raises(ValueError, match="control replay"):
            audit.run("batch", *args, invalid)
        assert visited == ["a"]
    visited.clear()
    result = json.loads(audit.run("batch", *args, control))
    assert visited == ["a", "b"]
    assert result["control_sha256"] == audit.digest(control)
    assert result["dispositions"] == {"identity_only": 2}
    assert result["writes"] == result["promotions"] == 0
