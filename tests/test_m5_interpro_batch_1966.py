"""PTM M5 #1966, 2026-12-28. Offline batch gate tests on invented records and receipts."""

from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import m5_interpro_batch_1966 as batch  # noqa: E402

pilot = batch.pilot


def roster():
    return [dict(rank=i, trait_id=f"InterPro:IPR99{i:04d}", protein_id="UniProtKB:MOCK" + code,
                 record_path=f"example-{i}", blob=f"oid-{i}", taxon_id="mock")
            for i, code in enumerate("ABCBBD", 1)]


def indexes():
    return SimpleNamespace(closed=set(), paths=set(), avoid=set(), blocked=set())


def records(trait):
    n = int(trait[-4:])
    return f"example-{n}", f"oid-{n}", f"input-{n}".encode(), dict(
        trait_axis="SEQUENCE", identifier=trait, label="synthetic sample")


def preview(item):
    return dict(item, record_sha256=pilot.digest(records(item["trait_id"])[2]),
                disposition="identity_preview", role_assigned=False, function_evidence=None,
                projected_sha256="mock-projection")


def hold(item, reason):
    return dict(item, record_sha256=preview(item)["record_sha256"], disposition="held", reason=reason)


def drive(items, evaluate, first=None, lookup=records):
    hashes, blocked = batch.slots(items, indexes(), lookup)
    return batch.decisions(items, first or preview(items[0]), evaluate, hashes, blocked)


@pytest.mark.parametrize("reason", sorted(batch.SUBJECT))
def test_earlier_and_later_same_carrier_blocked(reason):
    items = roster()
    calls = []

    def evaluate(item):
        calls.append(item["rank"])
        return hold(item, reason) if item["rank"] == 4 else preview(item)

    rows = drive(items, evaluate)
    assert calls == [1, 2, 3, 4, 6]
    assert [r["rank"] for r in rows] == list(range(1, 7))
    assert [r["rank"] for r in rows if r["disposition"] == "held"] == [2, 4, 5]
    for i in (1, 4):
        assert rows[i]["subject_hold_rank"] == 4
        assert "projected_sha256" not in rows[i]
    assert rows[3]["reason"] == reason


def test_record_prescreen_before_evaluating_shared_carrier():
    items = roster()
    calls = []

    def lookup(trait):
        path, oid, raw, doc = records(trait)
        if trait == items[3]["trait_id"]:
            doc["synonyms"] = ["plant hosts"]
        return path, oid, raw, doc

    def evaluate(item):
        calls.append(item["rank"])
        return hold(item, "record_scope") if item["rank"] == 4 else preview(item)

    rows = drive(items, evaluate, lookup=lookup)
    assert calls == [1, 3, 4, 6]
    assert rows[1]["subject_hold_rank"] == rows[4]["subject_hold_rank"] == 4
    with pytest.raises(ValueError, match="record exclusion"):
        drive(items, preview, lookup=lookup)


def test_local_failures_consume_slots_and_preserve_their_reason():
    items = roster()
    rows = drive(items, lambda x: hold(x, "outside_stored_cap") if x["rank"] == 2 else preview(x))
    assert len(rows) == 6 and rows[1]["reason"] == "outside_stored_cap"
    assert rows[3] == preview(items[3]) and rows[4] == preview(items[4])
    reasons = {2: "profile_membership", 4: "source_scope"}
    rows = drive(items, lambda x: hold(x, reasons[x["rank"]]) if x["rank"] in reasons else preview(x))
    assert rows[1]["subject_hold_rank"] == 4 and rows[1]["reason"] == "profile_membership"


@pytest.mark.parametrize("field", ["closed", "paths", "avoid", "blocked"])
def test_every_prior_exclusion_is_enforced(field):
    items = roster()
    exclusions = indexes()
    key = {"closed": "trait_id", "paths": "record_path"}.get(field, "protein_id")
    getattr(exclusions, field).add(items[2][key])
    with pytest.raises(ValueError, match="closed slot"):
        batch.slots(items, exclusions, records)


def test_no_reorder_substitution_or_stale_control():
    items = roster()
    with pytest.raises(ValueError, match="duplicate slot"):
        drive(items[::-1], preview)
    with pytest.raises(ValueError, match="duplicate slot"):
        drive(items + [dict(items[-1], rank=7)], preview)
    with pytest.raises(ValueError, match="substitution"):
        drive(items, lambda r: dict(preview(r), trait_id="substituted"))
    with pytest.raises(ValueError, match="hash mismatch"):
        drive(items, lambda r: dict(preview(r), record_sha256="wrong"))
    calls = []

    def evaluate(item):
        calls.append(item["rank"])
        return preview(item)

    with pytest.raises(ValueError, match="control replay"):
        drive(items, evaluate, first=dict(preview(items[0]), extra=True))
    assert calls == [1]
    items[3]["protein_id"] = items[0]["protein_id"]
    with pytest.raises(ValueError, match="conflicts"):
        drive(items, lambda x: hold(x, "excluded_source") if x["rank"] == 4 else preview(x))


def test_no_text_on_hold_or_preview():
    with pytest.raises(ValueError, match="evidence leak"):
        drive(roster(), lambda x: preview(x) if x["rank"] == 1 else dict(hold(x, "source_scope"), text="x"))
    with pytest.raises(ValueError, match="ineligible"):
        drive(roster(), lambda x: preview(x) if x["rank"] == 1 else dict(preview(x), dat_dr="x"))


def test_wrapper_singleton_then_full_replay(monkeypatch):
    items = roster()
    first = preview(items[0])
    state = SimpleNamespace(items=items, exclusions=indexes(), indexes=(), paths=dict(dat="dat", fasta="fasta"),
                            inventory={i["trait_id"]: {} for i in items})
    calls, requests = [], []
    state.exclusions.totals = dict(held=0, installed=0, subject_union=0)

    def read(path, ids):
        requests.append((path, set(ids)))
        return {}

    def inspect(item, *_):
        calls.append(item["rank"])
        return hold(item, "source_scope") if item["rank"] == 2 else preview(item)

    def forbidden(*args, **kwargs):
        pytest.fail("role classifier called")

    monkeypatch.setattr(pilot.d, "role", forbidden)
    monkeypatch.setattr(pilot.old, "context", forbidden)
    monkeypatch.setattr(pilot.tail.p, "source_reason", forbidden)
    monkeypatch.setattr(pilot.a, "_records", lambda _: records)
    monkeypatch.setattr(pilot.q, "dat_index", read)
    monkeypatch.setattr(pilot.q, "fasta_index", read)
    monkeypatch.setattr(pilot, "inspect_one", inspect)
    monkeypatch.setattr(pilot, "COUNT", len(items))
    expected = pilot.serialized(batch.receipt([first], len(items), "control"))
    monkeypatch.setattr(batch, "CONTROL", pilot.digest(expected))
    assert batch.run(state, first, 1, "pin") == expected
    assert calls == [1] and requests == [(name, {first["protein_id"]}) for name in ("dat", "fasta")]
    calls.clear()
    result = batch.run(state, first, len(items), "pin")
    assert calls == [1, 2, 3, 6]
    assert result == batch.run(state, first, len(items), "pin")
    report = batch.json.loads(batch.summary(result))
    assert report["new_subject_carriers"] == 1 and report["subject_hold_slots"] == 3
    assert report["held"] == report["projected"] == 3 and report["checked"] == 6
    with pytest.raises(ValueError, match="partial batch"):
        batch.run(state, first, 4, "pin")
    monkeypatch.setattr(batch, "CONTROL", "bad")
    with pytest.raises(ValueError, match="wrapper control"):
        batch.run(state, first, 1, "pin")
