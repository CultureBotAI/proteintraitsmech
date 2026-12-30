"""Synthetic metadata and safety checks for the PTM M5 post-1981 inventory, 2026-12-29.

Inputs are local fixtures and disposable pytest paths. No real rows, selector,
native executable or side effects on the repository. Output is a pytest result.
"""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adhoc import m5_pfam_inventory_1981 as audit  # noqa: E402


def fixture():
    row = dict(model_accession="synthetic.1", slug="slug", category="family",
               lead_ids="a,b", trait_sha256="test")
    source = dict(model="synthetic.1", path="data/traits/sequence/family/pfam/slug.yaml",
                  proteins=["a", "b"], sha256="test")
    return row, source


def test_membership_is_not_blind_catalogue_subtraction():
    row, source = fixture()
    assert audit.membership(row, source, False)
    assert not audit.membership(row, source, True)
    row["lead_ids"] = "a"
    source["proteins"] = ["a"]
    assert not audit.membership(row, source, False)


@pytest.mark.parametrize("field,change", [
    ("model", "synthetic.2"), ("path", "elsewhere"), ("proteins", ["a", "a"]),
    ("proteins", ["a"]), ("sha256", "changed"),
])
def test_reject_drift(field, change):
    row, source = fixture()
    source[field] = change
    with pytest.raises(ValueError, match="identity"):
        audit.membership(row, source, False)


@pytest.mark.parametrize("member,covered,flags,examples,expected", [
    (False, True, [True], 0, "outside_baseline"),
    (True, True, [False], 0, "catalogued"),
    (True, False, [True, True], 1, "held"),
    (True, False, [True], 0, "held"),
    (True, False, [False], 1, "already_populated"),
    (True, False, [False], 0, "unresolved"),
])
def test_disjoint_accounting(member, covered, flags, examples, expected):
    assert audit.partition(member, covered, dict(enumerate(flags)), examples) == expected


def test_baseline_rejects_nonconservation():
    rows = {stage: dict(profiles=n, lead_pairs=n * 2, distinct_proteins=1)
            for stage, n in [("before", 1748), ("selected", 28), ("remaining", 1720)]}
    obj = dict(base=audit.CHECKPOINT, control=None, profiles=1748, tiers={"all": rows, "group": rows})
    assert audit.baseline(audit.encoded(obj))["remaining"]["profiles"] == 1720
    rows["remaining"]["lead_pairs"] += 1
    with pytest.raises(ValueError, match="conservation"):
        audit.baseline(audit.encoded(obj))


def test_pinned_regular_file_only(tmp_path):
    path = tmp_path / "file"
    path.write_bytes(b"test")
    digest = audit.sha(b"test")
    assert audit.pinned(path, digest) == b"test"
    linked = tmp_path / "link"
    linked.symlink_to(path)
    with pytest.raises(ValueError):
        audit.pinned(linked, digest)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        audit.pinned(path, digest)


def test_no_bulk_mode():
    with pytest.raises(ValueError, match="scope"):
        audit.run("all", None, None)


def test_only_pinned_control_row(monkeypatch):
    raw = b"column\nfirst\nsecond\n"
    monkeypatch.setattr(audit, "CATALOGUE_SHA", audit.sha(raw))
    monkeypatch.setattr(audit, "CONTROL_ROW_SHA", audit.sha(b"first\n"))
    assert audit.reviewed_row(raw) == {"column": "first"}
    with pytest.raises(ValueError):
        audit.reviewed_row(raw.replace(b"first", b"other"))


def test_verify_binds_receipt_to_plan(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "LANE", tmp_path)
    plan = audit.encoded({"control_rows": 1})
    (tmp_path / "plan.json").write_bytes(plan)
    monkeypatch.setattr(audit, "prepare", lambda: ({}, {"control_rows": 1}))
    bad = audit.encoded(dict(plan_sha256="different", result={}))
    (tmp_path / "control.json").write_bytes(bad)
    with pytest.raises(ValueError, match="stored control"):
        audit.run("verify", audit.sha(plan), audit.sha(bad))


def test_reject_input_identity_or_unapproved_coverage():
    with pytest.raises(ValueError):
        audit.validate(dict(reference={}))
