"""M5 PTM after #1969, 2026-12-29. Synthetic queue, closure and singleton tests."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import m5_interpro_prefix_1969 as task  # noqa: E402

pilot = task.pilot


def slot(rank, carrier):
    return dict(rank=rank, trait_id=f"InterPro:IPR99{rank:04d}", blob=f"oid-{rank}",
                protein_id=f"UniProtKB:MOCK{carrier}", taxon_id=pilot.d.TAXA[0], example_number=1,
                name_rule=1, registry_line=rank, registry_row_sha256="a" * 64,
                record_path=f"data/traits/sequence/domain/interpro/mock-ipr99{rank:04d}.yaml")


def archive():
    rows = [slot(i, x) for i, x in enumerate("ABBC", 1)]
    visits = [dict(r, disposition="held" if r["rank"] in (2, 3) else "identity_preview") for r in rows]
    return rows, visits


def restrictions(rows, visits):
    return task.extend({"old"}, {"old carrier"}, {"old carrier"}, {"old path"},
                       visits, rows, {"reserved"})


def test_only_landed_paths_leave_inventory_and_all_previous_slots_close():
    rows, visits = archive()
    previous = [dict(path=r["record_path"], trait_id=r["trait_id"], blob=r["blob"]) for r in rows]
    assert task.inv.remaining(previous, visits) == previous[1:3]
    prior = restrictions(rows, visits)
    assert len(prior.closed) == len(prior.paths) == 5
    assert prior.blocked == {"old carrier", "UniProtKB:MOCKB"}
    assert prior.historical == {"old carrier", "UniProtKB:MOCKA", "UniProtKB:MOCKB", "UniProtKB:MOCKC"}
    assert prior.avoid == prior.historical | {"reserved"}
    previous[0]["blob"] = "changed"
    with pytest.raises(ValueError, match="historical path"):
        task.inv.remaining(previous, visits)


@pytest.mark.parametrize("error", ["missing", "reorder", "repeat", "changed", "mixed", "unknown"])
def test_reject_archive_drift(error):
    rows, visits = archive()
    if error == "missing":
        visits.pop()
    elif error == "reorder":
        visits.reverse()
    elif error == "repeat":
        visits[2] = deepcopy(visits[1])
    elif error == "changed":
        visits[0]["protein_id"] = "other"
    elif error == "mixed":
        visits[1]["disposition"] = "identity_preview"
    else:
        visits[0]["disposition"] = "other"
    with pytest.raises(ValueError):
        restrictions(rows, visits)


def test_exhausted_prefix_binds_current_tree_and_distinct_lists():
    limits = restrictions(*archive())
    limits.totals = {"closed_traits": len(limits.closed)}
    row = dict(slot(5, "D"), rank=1)
    full = dict(records=10, counts={"match": 1}, by_source={"InterPro": 1},
                stored_by_source={"InterPro": 1})
    files = task.seal([row], [1, 0], full, limits, {})
    plan = json.loads(files.pop("plan.json"))
    assert plan["base"] == task.BASE != pilot.BASE and plan["tree"] == task.inv.TREE
    assert plan["index_sha256"] == task.INVENTORY and plan["original_selection"] == task.OLD_PLAN
    assert plan["exhausted"] and plan["visits"] == 1 and plan["limit"] == 50
    assert not plan["substitutions"] and not plan["backfill"] and not plan["candidate_checks"]
    assert plan["files"] == {name: task.digest(raw) for name, raw in files.items()}
    for pid in limits.avoid:
        with pytest.raises(ValueError):
            task.seal([dict(row, protein_id=pid)], [1, 0], full, limits, {})


@pytest.mark.parametrize("verdict", ["held", "identity_preview"])
def test_only_first_uses_queue_without_role_or_writer(monkeypatch, verdict):
    first, second = slot(1, "A"), slot(2, "B")
    seen = []
    state = SimpleNamespace(items=[first, second], paths=dict(dat="dat", fasta="fasta"),
                            indexes=(), inventory={first["trait_id"]: {}}, exclusions=None)

    def forbidden(*args, **kwargs):
        pytest.fail("role or writer called")

    def read(path, ids):
        assert ids == {first["protein_id"]}
        seen.append(path)
        return {}

    def inspect(row, limits, gap, sources, records):
        assert records == task.BASE and row == first
        seen.append(row["rank"])
        return dict(row, disposition=verdict)

    for module, name in [(pilot.d, "role"), (pilot.old, "context"), (pilot.tail.p, "source_reason"),
                         (pilot.tail, "assess"), (pilot.io.writer, "apply_eligible")]:
        monkeypatch.setattr(module, name, forbidden)
    monkeypatch.setattr(task.q, "dat_index", read)
    monkeypatch.setattr(task.q, "fasta_index", read)
    monkeypatch.setattr(pilot.a, "_records", lambda revision: revision)
    monkeypatch.setattr(pilot, "inspect_one", inspect)
    raw = task.control(state, "pin")
    assert seen == ["dat", "fasta", 1] and raw == task.control(state, "pin")
    out = json.loads(raw)
    assert out["examined"] == out["pending"] == 1 and out["writes"] == 0
    assert out["projected"] == int(verdict == "identity_preview")
    assert out["rows"] == [dict(first, disposition=verdict)]
