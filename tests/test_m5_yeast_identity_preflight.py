"""PTM #1907 follow-up, 2026-12-26. Verify private preflight gates with synthetic cases only."""

from copy import deepcopy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_yeast_identity_preflight as task  # noqa: E402
from test_m5_filtered_role_review import MISSED, decision, make_case  # noqa: E402


def roster():
    ids = [[f"CDD:cd{90000 + i}" if i < 14 else f"InterPro:IPR{900000 + i}",
            f"UniProtKB:SYN{i % 16:03}"] for i in range(32)]
    scope = dict(leads=ids[:24], control=ids[4], role_holds=ids[24:27], context_holds=ids[27:30],
                 earlier_skip=ids[30], outside_cap=ids[31])
    packets, rows = {}, []
    for pos, (trait, pid) in enumerate(ids, 1):
        keys = dict(trait_id=trait, protein_id=pid)
        row = {"original": dict(keys, position=pos, disposition="filtered"), "holds": []}
        rows.append(row)
        if pos in (23, 24):
            row.update(status="withheld", holds=["withheld"])
            continue
        if pos > 24:
            row["holds"].append("comparison")
        packet = dict(keys, position=pos, source_sha256=task.q.HASHES, revision=task.HISTORY)
        packets[str(pos)] = packet
        row.update(assessment=dict(keys, reviewer_kind="ai", role_assessment="direct"),
                   packet_sha256=task.digest(task.serialized(packet)))
    control = {"audit": {"rows": [deepcopy(rows[4])]}, "packets": {"5": deepcopy(packets["5"])}}
    audit = {"audit": {"rows": rows}, "packets": packets, "human_sha256": None,
             "status": "provisional", "promotions": 0}
    return audit, scope, control


def test_control_runs_first_but_keeps_its_position(monkeypatch):
    selected, root = task.candidates(*roster())
    assert len(selected) == 22 and task.pair(selected[4][0]) == root
    seen = []

    def observe(packet, result, sources):
        seen.append(packet["position"])
        return {"position": packet["position"], "protein_id": packet["protein_id"], "unchanged_siblings": 2}

    monkeypatch.setattr(task, "project", observe)
    one = task.preflight("control", {}, selected, root, None)
    assert seen == [5]
    for altered in (one + b" ", None):
        seen.clear()
        with pytest.raises(ValueError, match="control replay"):
            task.preflight("batch", {}, selected, root, None, altered)
        assert seen == [5]
    seen.clear()
    raw = task.preflight("batch", {}, selected, root, None, one)
    batch = json.loads(raw)
    assert seen[0] == 5 and sorted(seen) == list(range(1, 23))
    assert [r["position"] for r in batch["rows"]] == list(range(1, 23))
    assert batch["rows"][4] == json.loads(one)["rows"][0]
    assert batch["control_sha256"] == task.digest(one)
    assert batch["writes"] == batch["promotions"] == 0
    assert batch["projected_gains"] == 22 and batch["proteins"] == 16
    assert raw == task.preflight("batch", {}, selected, root, None, one)


@pytest.mark.parametrize("drift", [
    "role", "packet", "pair", "duplicate", "comparison", "withheld", "skip",
    "lost_hold", "control", "reviewer", "position", "approval", "promotion",
])
def test_never_expand_or_replace_the_supported_set(drift):
    audit, scope, control = roster()
    rows = audit["audit"]["rows"]
    if drift == "role":
        rows[0]["assessment"]["role_assessment"] = "hold"
    elif drift == "packet":
        audit["packets"]["1"]["record_path"] = "unreviewed"
    elif drift == "pair":
        rows[0]["assessment"]["protein_id"] = "UniProtKB:OTHER"
    elif drift == "duplicate":
        rows[0] = rows[1]
    elif drift == "comparison":
        scope["leads"][0] = scope["earlier_skip"]
    elif drift == "withheld":
        audit["packets"]["23"] = {}
    elif drift == "skip":
        rows[0]["original"]["disposition"] = "skipped"
    elif drift == "lost_hold":
        rows[-1]["holds"] = []
    elif drift == "control":
        control["audit"]["rows"][0]["holds"].append("late")
    elif drift == "reviewer":
        rows[0]["assessment"]["reviewer_kind"] = "human"
    elif drift == "position":
        rows[0]["original"]["position"] = True
    elif drift == "approval":
        audit["human_sha256"] = "0" * 64
    else:
        audit["promotions"] = False
    with pytest.raises(ValueError):
        task.candidates(audit, scope, control)


@pytest.mark.parametrize("drift", ["none", "blob", "pins", "role", "prior", "example", "record", "location"])
def test_original_packet_is_bound_before_rendering(monkeypatch, drift):
    case = make_case(MISSED)
    doc = yaml.safe_load(case["record_bytes"])
    example, = doc["canonical_examples"]
    doc["canonical_examples"] = [{"protein_id": example["protein_id"], **example}]
    raw = yaml.safe_dump(doc, sort_keys=False).encode()
    case["record_bytes"] = raw
    oid = hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()
    case["visit"] = replace(case["visit"], record_blob=oid)
    packet = task.review.build_packet(**case)
    result, _ = decision(packet, "direct", verdict="direct")
    monkeypatch.setattr(task.install, "revision", lambda *_: packet["record_blob"])
    monkeypatch.setattr(task.install, "blob", lambda *_: raw)
    monkeypatch.setattr(task.install, "read", lambda *_: raw)
    if drift == "blob":
        packet["record_blob"] = "0" * 40
        monkeypatch.setattr(task.install, "revision", lambda *_: "1" * 40)
    elif drift == "pins":
        packet["identity"]["sequence_version"] = True
    elif drift == "role":
        result["role_assessment"] = "hold"
    elif drift == "prior":
        packet["exclusions"]["prior_coverage"]["strict"] = 1
    elif drift == "example":
        packet["snapshot"]["example_number"] = 2
    elif drift == "record":
        monkeypatch.setattr(task.install, "read", lambda *_: raw + b" ")
    elif drift == "location":
        packet["record_path"] = "../unsafe.yaml"
    if drift != "none":
        monkeypatch.setattr(task.d, "evidence", lambda *_: pytest.fail("must not project"))
        with pytest.raises(ValueError):
            task.project(packet, result, case["sources"])
        return
    # The synthetic stub lacks schema-required descriptive fields. Exercise the
    # real renderer and typed reversal, isolating only validity of the stub.
    monkeypatch.setattr(task.d, "check_record", lambda *_: None)
    monkeypatch.setattr(task.d, "git", lambda *_: oid.encode())
    monkeypatch.setattr(task.q, "schema_ok", lambda *_: True)
    row = task.project(packet, result, case["sources"])
    assert row["prior"]["strict"] == row["projected"]["qualified"] == 0
    assert row["projected"]["strict"] == 1 and row["coordinate_claims"] == 0
    assert row["reversed_sha256"] == task.digest(raw) != row["projected_sha256"]
    assert set(row["added_fields"]) == set(task.q.PIN_FIELDS)
    assert "context" not in row and "sequence" not in row["identity"]
