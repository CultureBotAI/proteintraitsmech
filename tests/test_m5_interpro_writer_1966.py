"""PTM M5 #1966, 2026-12-28. Registered writer and stop gates, synthetic files only."""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_interpro_writer_1966 as task  # noqa: E402
from test_m5_filtered_role_review import make_case  # noqa: E402

io, pilot = task.io, task.pilot


def data(n):
    trait = f"InterPro:IPR99{n:04d}"
    pid = f"UniProtKB:Q9ZZZ{n}"
    case = make_case("Synthetic fixture only.", trait=trait, pid=pid)
    doc = json.loads(case["record_bytes"])
    doc.update(definition="Synthetic fixture.", definition_source="InterPro", trait_category="SEQ_DOMAIN",
               term_kind="CLASS", mapping_status="SEEDED")
    target = dict(protein_id=pid, **{k: v for k, v in doc["canonical_examples"][0].items() if k != "protein_id"})
    doc["canonical_examples"] = [dict(protein_id="UniProtKB:Q9ZZZ9", protein_label="Sibling"), target]
    raw = yaml.safe_dump(doc, sort_keys=False).encode()
    return case["visit"].record_path, trait, pid, raw, case["sources"][0][pid]


@pytest.fixture
def invented(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(key, raising=False)
    for module in (task, io):
        monkeypatch.setattr(module, "ROOT", root)
    io.git("init", "--quiet")
    rows, files, refs = [], [], {}
    for n in (1, 2, 3, 4):
        path, trait, pid, raw, ref = data(n)
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(raw)
        io.git("-c", "core.hooksPath=/dev/null", "add", "--", path)
        files.append(file)
        refs[pid] = ref
        if n == 2:  # A synthetic held slot must never appear in writer requests.
            continue
        pins = io.identity_pins(ref)
        new = io.writer.render_link(raw, trait, pid, pins).encode()
        rows.append(dict(rank=n, trait_id=trait, protein_id=pid, record_path=path, example_number=2,
                         record_sha256=task.digest(raw), blob=io.revision(":" + path), added_fields=pins,
                         projected_sha256=task.digest(new), unchanged_siblings=1, prior={"examples": 2}))
    base = io.git("write-tree").decode().strip()
    monkeypatch.setattr(task, "BASE", base)
    qa = root / "review"
    qa.write_bytes(b"synthetic")
    monkeypatch.setattr(task, "QA", task.digest(qa.read_bytes()))
    monkeypatch.setattr(task, "workspace", lambda: {"code": "synthetic"})
    monkeypatch.setattr(task, "prepare", lambda args, code: (refs, rows[:1] if args.scope == "one" else rows))
    monkeypatch.setattr(io, "verify_manifest", lambda *_: {})
    monkeypatch.setattr(pilot.d, "role", lambda *_: pytest.fail("classifier called"))

    def run(scope="one", expected=None, first=None, replay=None, **changes):
        options = dict(scope=scope, apply=expected is not None, qa=qa, qa_sha256=task.QA,
                       lane=root, released_base=base)
        options.update(changes)
        return task.execute(SimpleNamespace(**options), expected, first, replay)

    return run, rows, files


def test_actual_registered_writer_and_zero_write_repeats(invented, monkeypatch):
    run, rows, files = invented
    calls = []
    real = io.writer.apply_eligible

    def trace(requests, root):
        calls.append([(r["rank"], r["status"]) for r in requests])
        return real(requests, root)

    monkeypatch.setattr(io.writer, "apply_eligible", trace)
    before = [f.read_bytes() for f in files]
    plan = run()
    assert not calls and [f.read_bytes() for f in files] == before
    assert json.loads(plan)["rows"] == rows[:1]
    first = run(expected=plan)
    meta = io.metadata(rows)
    replay = run(expected=plan)
    assert io.metadata(rows) == meta and json.loads(replay)["writes"] == 0
    assert [f.read_bytes() for f in files[1:]] == before[1:]
    assert json.loads(first)["writes"] == json.loads(first)["readback"]["reversals"] == 1
    assert json.loads(first)["readback"] == json.loads(replay)["readback"]
    rest = run("rest", first=first, replay=replay)
    assert json.loads(rest)["rows"] == rows[1:]
    result = json.loads(run("rest", rest, first, replay))
    assert io.metadata(rows[:1])[rows[0]["record_path"]] == meta[rows[0]["record_path"]]
    assert result["writes"] == 2 and result["readback"]["strict_gains"] == 3
    assert result["readback"]["reversals"] == result["readback"]["unchanged_siblings"] == 3
    assert [r["rank"] for r in result["readback"]["details"]] == [1, 3, 4]
    after = io.metadata(rows)
    assert json.loads(run("rest", rest, first, replay))["writes"] == 0
    assert after == io.metadata(rows) and files[1].read_bytes() == before[1]
    assert calls == [[(1, "eligible")], [(1, "already_linked")],
                     [(3, "eligible"), (4, "eligible")], [(3, "already_linked"), (4, "already_linked")]]


@pytest.mark.parametrize("fault", ["first", "replay", "partial", "held", "control", "last", "plan", "pins", "qa"])
def test_reject_drift_before_remaining_write(invented, monkeypatch, fault):
    run, rows, files = invented
    plan = run()
    first, replay = run(expected=plan), run(expected=plan)
    rest = run("rest", first=first, replay=replay)
    if fault == "first":
        first = replay
    elif fault == "replay":
        replay = first
    elif fault == "partial":
        r = rows[1]
        files[2].write_bytes(io.writer.render_link(files[2].read_bytes(), *pilot.pair(r), r["added_fields"]).encode())
    elif fault in ("control", "last", "held"):
        file = files[{"control": 0, "last": 3, "held": 1}[fault]]
        file.write_bytes(file.read_bytes() + b"\n")
    elif fault == "pins":
        rows[-1]["added_fields"]["sequence_version"] = True
    elif fault == "plan":
        rest += b"\n"
    elif fault == "qa":
        (task.ROOT / "review").write_bytes(b"changed")
    monkeypatch.setattr(io.writer, "apply_eligible", lambda *_: pytest.fail("unexpected writer call"))
    before = io.metadata(rows)
    with pytest.raises(ValueError):
        run("rest", rest, first, replay)
    assert io.metadata(rows) == before


def test_one_rejects_invalid_release_and_uninspected_plan(invented, monkeypatch):
    run, rows, files = invented
    monkeypatch.setattr(io.writer, "apply_eligible", lambda *_: pytest.fail("unexpected writer call"))
    for kwargs in (dict(released_base="wrong"), dict(qa_sha256="wrong"), dict(first=b"unexpected"),
                   dict(scope="rest"), dict(expected=run() + b" "), dict(apply=True)):
        with pytest.raises(ValueError):
            run(**kwargs)
    assert all(task.digest(files[i - 1].read_bytes()) == row["record_sha256"]
               for i, row in zip((1, 3, 4), rows, strict=True))


@pytest.mark.parametrize("fault", ["none", "carrier", "trait", "avoid", "order", "held_pins", "role", "changed"])
def test_filter_pinned_slots_and_preserve_holds(monkeypatch, fault):
    slots = []
    for i in (1, 2, 3):
        name, trait, pid, _, _ = data(i)
        slots.append(dict(rank=i, trait_id=trait, protein_id=pid, record_path=name))
    if fault == "carrier":
        slots[2]["protein_id"] = slots[1]["protein_id"]
    rows = [dict(r, disposition="identity_preview", role_assigned=False, function_evidence=None,
                 review_scope="identity_only", qualification=pilot.q.LEGACY, coordinate_claims=0,
                 full_byte_reversal=True, record_sha256="x", reversed_sha256="x",
                 added_fields=dict.fromkeys(io.writer.PIN_FIELDS)) for r in slots]
    rows[1] = dict(slots[1], disposition="held", reason="source_scope")
    full = dict(rows=rows, examined=3, pending=0, stage="full", writes=0, approvals=0, promotions=0,
                backfill=False, substitutions=False, projected=2, held=1)
    blocked = SimpleNamespace(closed=set(), paths=set(), avoid=set(), blocked=set())
    monkeypatch.setattr(pilot, "COUNT", 3)
    first = deepcopy(rows[0])
    if fault == "trait":
        blocked.closed.add(rows[0]["trait_id"])
    elif fault == "avoid":
        blocked.avoid.add(rows[2]["protein_id"])
    elif fault == "order":
        rows.reverse()
    elif fault == "held_pins":
        rows[1]["added_fields"] = {}
    elif fault == "role":
        rows[-1]["role_assigned"] = True
    elif fault == "changed":
        rows[-1]["protein_id"] = "substitute"
    if fault == "none":
        assert task.selected(full, slots, first, blocked) == [rows[0], rows[2]]
    else:
        with pytest.raises(ValueError):
            task.selected(full, slots, first, blocked)


def test_diff_calls_bind_only_the_current_pilot_base(monkeypatch):
    """Keep historical module constants unchanged and trace every Git read in live."""
    assert task.BASE == pilot.refresh.BASE == "b8a36b1807d7ae83545bb9a35451f3cbcefc7990"
    assert task.BASE != task.prior.BASE
    calls = []

    def trace(*args):
        calls.append(args)
        assert task.BASE in args and task.prior.BASE not in args
        return b""

    monkeypatch.setattr(io, "git", trace)
    monkeypatch.setattr(io, "read", lambda _: b"original")
    row = {"record_path": "data/traits/sequence/domain/interpro/synthetic-ipr990001.yaml"}
    assert task.live([row], [(b"original", b"projected")], 0, False) == (False, b"")
    assert len(calls) == 4 and all("diff" in command for command in calls)
    assert calls[-1][-3:] == (task.BASE, "--", "data/traits")


def test_executable_bit_drift_stops_before_writer(invented, monkeypatch):
    run, _, files = invented
    plan = run()
    files[0].chmod(0o755)
    monkeypatch.setattr(io.writer, "apply_eligible", lambda *_: pytest.fail("unexpected writer call"))
    with pytest.raises(ValueError, match="paths, modes"):
        run(expected=plan)
