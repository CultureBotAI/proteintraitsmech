"""PTM M5 #1981 inventory totals, 2026-12-29. Synthetic metadata and private receipt tests.

No live inputs, trait files or selector. Output is the pytest result.
"""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_pfam_inventory_totals_1981 as totals  # noqa: E402


def test_overlaps_are_not_additive():
    leads = {"a": "wx", "b": "wy", "c": "yz", "d": "yz", "e": "yz"}
    sources = {k: {"proteins": list(v)} for k, v in leads.items()}
    report = totals.tally(sources, dict(w=1, x=1, y=2, z=2), {1}, {"b", "outside"},
                          {"one": {"a", "c"}, "two": {"b", "c"}},
                          {k: (k == "d", int(k in "cd")) for k in sources})
    assert report["at_419"]["profiles"] == 5
    assert report["at_424"]["profiles"] == 4
    assert report["at_424"]["lead_pairs"] == 8
    assert report["at_424"]["distinct_proteins"] == 4
    assert report["tiers_419"]["multiple_reference"]["profiles"] == 1  # Same taxon, two leads.
    assert report["held_in_excluded_tier"]["profiles"] == 1
    assert report["covered_with_flags"]["profiles"] == 1
    assert report["held_union"]["profiles"] == 2
    assert sum(row["profiles"] for row in report["overlaps"].values()) == 3
    assert all(row["profiles"] == 1 for row in report["partition"].values())
    assert report["traits_with_examples"] == 2 and report["changed_traits"] == 1
    assert "outside" not in report["partition"]


def test_subtraction_keeps_shared_leads_and_singletons_outside():
    report = totals.tally({"a": {"proteins": ["x", "y"]}, "b": {"proteins": ["y", "z"]}},
                          dict(x=1, y=2, z=3), {1}, {"a", "single"}, {},
                          dict(a=(False, 0), b=(False, 0)))
    assert report["at_419"]["distinct_proteins"] == 3
    assert report["at_424"]["distinct_proteins"] == 2
    assert report["partition"]["catalogued"]["profiles"] == 1
    assert report["partition"]["unresolved"]["profiles"] == 1


ROW = b"x\tx\tref\tsp\t1\t0\t1\tunused\tuniprot_sprot.fasta.gz\t\n"


@pytest.mark.parametrize("data", [b"", ROW + ROW, ROW.replace(b"x\tx", b"x\ty"),
                                  ROW.replace(b"\t0\t", b"\t1\t"), ROW.replace(b"\tsp\t", b"\ttr\t")])
def test_metadata_drift(data):
    with pytest.raises(ValueError):
        totals.taxon_map(data, {"x"})


def test_metadata_keeps_only_the_fixed_row():
    assert totals.taxon_map(ROW + b"other\tignored\n", {"x"}) == {"x": "ref"}


def receipts(tmp_path):
    before = dict(profiles=1, lead_pairs=3, distinct_proteins=3, reference_pairs=1)
    accepted = dict(reference_pairs=1)
    result = dict(at_419=before, at_424=dict.fromkeys(before, 0), partition={"catalogued": before},
                  held_union=dict.fromkeys(before, 0), prior_accounting=accepted, full_run=False)
    raw = totals.encoded(dict(plan_sha256="plan", result=result))
    (tmp_path / "control2.json").write_bytes(raw)
    return raw, totals.encoded(dict(result=accepted))


def test_exact_repeat_required(tmp_path):
    raw, old = receipts(tmp_path)
    args = tmp_path, "plan", totals.sha(raw), old
    assert not totals.readback(*args, False)["identical_repeat"]
    with pytest.raises(ValueError):
        totals.readback(*args, True)
    (tmp_path / "repeat2.json").write_bytes(raw + b" ")
    with pytest.raises(ValueError):
        totals.readback(*args, True)
    (tmp_path / "repeat2.json").write_bytes(raw)
    assert totals.readback(*args, True)["identical_repeat"]


def test_exact_prior_and_scope(tmp_path):
    raw, old = receipts(tmp_path)
    with pytest.raises(ValueError):
        totals.readback(tmp_path, "plan", totals.sha(raw), old.replace(b": 1", b": 2"), False)
    item = json.loads(raw)
    item["result"]["at_424"]["profiles"] = 1
    changed = totals.encoded(item)
    (tmp_path / "control2.json").write_bytes(changed)
    with pytest.raises(ValueError):
        totals.readback(tmp_path, "plan", totals.sha(changed), old, False)


def test_bulk_gate_precedes_accounting(monkeypatch, tmp_path):
    raw, accepted = receipts(tmp_path)
    monkeypatch.setattr(totals, "LANE", tmp_path)
    monkeypatch.setattr(totals, "prepare", lambda: ({"accepted": accepted}, {}))
    monkeypatch.setattr(totals, "account", lambda *a, **kw: pytest.fail("gate bypass"))
    plan = totals.encoded({})
    (tmp_path / "plan2.json").write_bytes(plan)
    (tmp_path / "repeat2.json").write_bytes(raw)
    with pytest.raises(ValueError):
        totals.run("full", totals.sha(plan), totals.sha(raw))
