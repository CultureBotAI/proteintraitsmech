"""PTM #1939 follow-up, 2026-12-27. Exercise the read-only preview with invented inputs."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_registry_component_preview as task  # noqa: E402
from test_m5_filtered_role_review import MISSED, PATH, PID, TRAIT, make_case  # noqa: E402


def test_group_by_trait_and_apply_exclusions_across_taxa():
    plant, yeast = task.d.TAXA[1], task.d.TAXA[0]
    second = "InterPro:IPR900001"
    refs = {
        "A": {"taxon_id": plant, "protein_label": "Photosystem II synthetic"},
        "B": {"taxon_id": yeast, "protein_label": "Translation factor B"},
        "C": {"taxon_id": yeast, "protein_label": "40S ribosomal protein C"},
        "D": {"taxon_id": yeast, "protein_label": "Photosystem II synthetic"},
        "E": {"taxon_id": plant, "protein_label": "Probable photosystem II synthetic"},
    }
    links = {(1, TRAIT): {"A", "E"}, (0, TRAIT): {"C", "B", "D"},
             (1, second): {"A"}, (0, "Pfam:PF99001"): {"C"}}
    assert list(task.shortlist(links, refs, set()).items()) == [(TRAIT, ["B", "C", "A"]), (second, ["A"])]
    assert task.shortlist(links, refs, {TRAIT}) == {second: ["A"]}
    refs["A"]["taxon_id"] = yeast
    with pytest.raises(ValueError, match="tier drift"):
        task.shortlist(links, refs, set())


def test_only_one_projection_until_exact_control_replay():
    visits = []
    groups = {"A": ["X"], "B": ["X"], "C": ["X", "Y"]}

    def evaluate(trait, ids):
        visits.append(trait)
        if trait == "A":
            return None, "no_stored_match"
        return dict(trait_id=trait, protein_id=ids[0], unchanged_siblings=2,
                    record_path=f"data/traits/sequence/{trait}.yaml"), ""

    control = task.preview("control", {}, groups, evaluate)
    assert visits == ["A", "B"]
    for expected in (None, control + b" "):
        visits.clear()
        with pytest.raises(ValueError, match="control replay"):
            task.preview("batch", {}, groups, evaluate, expected)
        assert visits == ["A", "B"]
    raw = task.preview("batch", {}, groups, evaluate, control)
    assert raw == task.preview("batch", {}, groups, evaluate, control)
    result = json.loads(raw)
    assert result["rows"][:1] == json.loads(control)["rows"]
    assert result["skipped"] == [{"position": 1, "trait_id": "A", "reason": "no_stored_match"}]
    assert result["traits_checked"] == 3 and result["reasons"] == {"no_stored_match": 1}
    assert result["projected_gains"] == 2 and result["proteins"] == 1
    assert result["writes"] == result["promotions"] == 0
    with pytest.raises(ValueError, match="no control"):
        task.preview("control", {}, {"A": ["X"]}, evaluate)


def test_control_binds_individual_holds_even_with_equal_counts():
    groups = {"A": ["X"], "B": ["Y"], "C": ["Z"]}
    reasons = {"A": "excluded_source", "B": "missing_function_context"}

    def evaluate(trait, ids):
        if trait in reasons:
            return None, reasons[trait]
        return dict(trait_id=trait, protein_id=ids[0], unchanged_siblings=0,
                    record_path=f"data/traits/sequence/{trait}.yaml"), ""

    control = task.preview("control", {}, groups, evaluate)
    reasons["A"], reasons["B"] = reasons["B"], reasons["A"]
    changed = task.preview("control", {}, groups, evaluate)
    assert json.loads(control)["reasons"] == json.loads(changed)["reasons"]
    with pytest.raises(ValueError, match="control replay"):
        task.preview("batch", {}, groups, evaluate, control)


@pytest.mark.parametrize("variant", ["fragment", "later", "description", "absent", "empty"])
def test_source_context(variant):
    args = [] if variant == "absent" else [MISSED]
    if variant == "later":
        args.append("Unrelated drug\nefflux note.")
    raw = make_case(*args, flags="Fragment" if variant == "fragment" else "")["sources"][3][PID]
    if variant == "description":
        raw = raw.replace(b"Amber test", b"Drug\nDE            efflux")
    if variant == "empty":
        raw = raw.replace(MISSED.encode(), b" ")
    expected = "missing_function_context" if variant in ("absent", "empty") else "excluded_source"
    assert task.source_reason(raw) == expected


@pytest.mark.parametrize("variant,reason", [
    ("none", ""), ("bound", "excluded_record"), ("not_stored", "no_stored_match"),
    ("ambiguous", "no_unique_existing_example"), ("other_pin", "already_linked_or_qualified"),
    ("status", "invalid qualified example"), ("cap", "outside_stored_cap"),
    ("date", "unverified_date"), ("membership", "missing_or_ambiguous_DAT_membership"),
    ("features", "not_accession_only_profile"), ("snapshot", "snapshot_reviewed"),
    ("conflict", "source integrity"), ("no_fallback", "unverified_date"),
])
def test_project_with_synthetic_sources(monkeypatch, variant, reason):
    case = make_case(MISSED, preceding=12 if variant == "cap" else 0,
                     dr=[] if variant == "membership" else None)
    doc = json.loads(case["record_bytes"])
    original, = doc["canonical_examples"]
    ex = {"protein_id": PID, **original}
    doc["canonical_examples"] = [ex]
    bound = {PATH} if variant == "bound" else set()
    if variant == "not_stored":
        ex["protein_id"] = "UniProtKB:OTHER"
    if variant in ("ambiguous", "other_pin", "no_fallback"):
        sibling = deepcopy(ex)
        if variant != "ambiguous":
            sibling["protein_id"] = "UniProtKB:OTHER"
        if variant == "other_pin":
            sibling["sequence_version"] = 1
        doc["canonical_examples"].append(sibling)
    if variant == "status":
        ex["qualification_status"] = "QUALIFIED"
    if variant in ("date", "no_fallback"):
        ex["fetched_at"] = "1999-12-31"
    if variant == "features":
        ex["features"] = []
    if variant == "snapshot":
        ex["reviewed"] = 1
    if variant == "conflict":
        case["sources"][4][PID][1] = b"XXXX\n"
    raw = yaml.safe_dump(doc, sort_keys=False).encode()
    oid = hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()

    def records(_):
        return PATH, oid, raw, doc

    # The invented stub lacks descriptive fields. Keep the actual renderer and reversibility checks.
    monkeypatch.setattr(task.d, "check_record", lambda *_: None)
    monkeypatch.setattr(task.d, "git", lambda *_: oid.encode())
    monkeypatch.setattr(task.q, "schema_ok", lambda *_: True)
    args = TRAIT, [PID, "UniProtKB:OTHER"] if variant == "no_fallback" else [PID], records, case["sources"], bound
    if variant in ("conflict", "status"):
        with pytest.raises(ValueError, match=reason):
            task.project(*args)
        return
    row, why = task.project(*args)
    assert why == reason
    if reason:
        assert row is None
        return
    assert row["prior"]["strict"] == row["projected"]["qualified"] == row["coordinate_claims"] == 0
    assert row["projected"]["strict"] == 1 and row["full_byte_reversal"]
    assert row["reversed_sha256"] == task.digest(raw) != row["projected_sha256"]
    assert set(row["added_fields"]) == set(task.q.PIN_FIELDS)
    assert "sequence" not in row["identity"] and "function_evidence" not in row
