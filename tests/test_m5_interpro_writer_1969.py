"""M5 PTM after #1969, 2026-12-29. Only invented YAML and sandboxed receipt trees.

Use pytest with Python -B. Git and landing refs are simulated. The registered
editor is exercised only on temporary synthetic files, with no repository writes.
"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts/adhoc"), str(ROOT / "tests")]
import m5_interpro_writer_1969 as task  # noqa: E402
from test_m5_interpro_writer_1966 import data  # noqa: E402

io, digest, encode = task.io, task.digest, task.serialized
RANKS = (1, 2, 3, 4, 6, 7, 9, 10, 13, 14)


def put(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return digest(raw)


def seal(folder, files):
    lines = [f"{put(folder / name, raw)}  {name}\n" for name, raw in files.items()]
    return put(folder / "SHA256SUMS", "".join(lines).encode())


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    lane = tmp_path.resolve() / "interpro"
    root = lane / "work"
    root.mkdir(parents=True)
    monkeypatch.chdir(root)
    for module in (task, io):
        monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setattr(task, "__file__", str(root / task.SCRIPT))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(name, raising=False)
    for name in ("GIT_NO_LAZY_FETCH", "GIT_NO_REPLACE_OBJECTS", "GIT_OPTIONAL_LOCKS"):
        monkeypatch.setenv(name, "0" if name == "GIT_OPTIONAL_LOCKS" else "1")

    def forbidden(*args, **kwargs):
        pytest.fail("unexpected clean-only guard, discovery, classifier or historical diff")

    for module, key in ((task.batch.prefix, "guard"), (task.batch.pilot, "inspect_one"),
                        (task.batch.pilot.d, "role"), (task.previous, "live")):
        monkeypatch.setattr(module, key, forbidden)
    blobs, refs, paths, calls = {}, {}, {}, []
    slots, rows = [None] * 14, [None] * 14  # excluded positions have no readable data
    for i, n in enumerate(RANKS):
        name, trait, _, raw, ref = data(n)
        doc = yaml.safe_load(raw)
        pid = f"UniProtKB:Q9ZZZ{i % 9}"
        target = dict(doc["canonical_examples"][-1], protein_id=pid)
        count = 5 + i % 2
        siblings = [dict(protein_id=f"UniProtKB:Q8YYY{j}", protein_label="Sibling") for j in range(count)]
        doc["canonical_examples"] = siblings + [target]
        raw = yaml.safe_dump(doc, sort_keys=False).encode()
        refs[pid] = dict(ref, protein_id=pid)
        pins = io.identity_pins(ref)
        projected = io.writer.render_link(raw, trait, pid, pins).encode()
        paths[n] = root / name
        blobs[name] = raw
        slots[n - 1] = dict(rank=n, record_path=name, protein_id=pid, trait_id=trait,
                            example_number=count + 1, blob=digest(raw)[:40])
        rows[n - 1] = dict(slots[n - 1], disposition="identity_preview", review_scope="identity_only",
                           qualification=task.q.LEGACY, role_assigned=False, function_evidence=None,
                           coordinate_claims=0, full_byte_reversal=True, schema_and_semantics_before_after="pass",
                           record_sha256=put(paths[n], raw), reversed_sha256=digest(raw), added_fields=pins,
                           projected_sha256=digest(projected), unchanged_siblings=count, prior={"examples": count + 1})
    blobs[task.q.REGISTRY] = b"".join(json.dumps(r).encode() + b"\n" for r in refs.values())
    monkeypatch.setattr(task.q, "HASHES", {"registry": put(root / task.q.REGISTRY, blobs[task.q.REGISTRY])})
    control = encode(dict(rows=rows[:1]))
    monkeypatch.setattr(task.batch, "CONTROL", digest(control))
    monkeypatch.setattr(task.batch, "PLAN", seal(lane / "preflight/plan", {"proposal.json": encode(slots)}))
    full = dict(base=task.BASE, stage="full", plan_sha256=task.batch.PLAN, control_sha256=digest(control),
                sources=task.q.HASHES, rows=rows, examined=14, held=4, projected=10, pending=0, writes=0,
                promotions=0, approvals=0, substitutions=False, backfill=False)
    monkeypatch.setattr(task, "FULL", digest(encode(full)))
    extra = [task.SCRIPT, task.TEST, "scripts/adhoc/m5_interpro_batch_1969.py",
             "tests/test_m5_interpro_batch_1969.py", "scripts/adhoc/m5_interpro_inventory_1969.py",
             "scripts/adhoc/m5_interpro_prefix_1969.py", "tests/test_m5_interpro_prefix_1969.py"]
    for name in extra:
        put(root / name, name.encode())
    prep = seal(lane / "writer-prep", {"code-tests.sha256": task.code_pins(extra[:2])})
    monkeypatch.setattr(task.batch, "LANE", seal(lane, {"preflight/control.json": control,
                                                        "preflight/repeat.json": control}))
    monkeypatch.setattr(task, "MANIFEST", seal(lane / "batch", {
        "full.json": encode(full), "repeat.json": encode(full), "control.json": control,
        "code-tests.sha256": task.code_pins(extra[2:4])}))
    for name in task.REVIEWS:
        monkeypatch.setitem(task.REVIEWS, name, put(lane.parent / name, name.encode()))
    for module in (task.previous, task.previous.pilot.previous, task.previous.post, io, io.discovery,
                   io.post, task.q, io.writer, sys.modules["record_io"]):
        name = "scripts/" + Path(module.__file__).name
        monkeypatch.setattr(module, "__file__", str(root / name))
        blobs[name] = name.encode()
        put(root / name, blobs[name])

    state = SimpleNamespace(landed=task.BASE, staged=b"", unrelated=b"", mode=b"", branch=task.inv.BRANCH)

    def git(*args):
        if args[0] == "branch":
            return state.branch.encode()
        if args[0] == "rev-parse":
            if args[1].startswith(task.BASE + ":"):
                return digest(blobs[args[1].split(":", 1)[1]])[:40].encode()
            return {"--show-toplevel": str(root), "HEAD": task.BASE, "refs/heads/main": state.landed,
                    "HEAD^{tree}": task.inv.TREE, "HEAD:data/traits": task.inv.TRAITS}[args[1]].encode()
        if args[0] == "cat-file":
            assert args[2].startswith(task.BASE + ":")
            return blobs[args[2].split(":", 1)[1]]
        if args[0] == "ls-files":
            if "--others" in args:
                return "\0".join(extra).encode()
            return "".join(f"H {p}\n" for p in args[3:]).encode()
        assert "diff" in args and task.BASE in args and task.previous.BASE not in args
        if "--cached" in args:
            return state.staged
        if "--summary" in args:
            return state.mode
        if "--check" in args:
            return b""
        changed = [p for p in sorted(blobs) if p.startswith("data/traits/") and (root / p).read_bytes() != blobs[p]]
        return state.unrelated + "".join(f"3\t0\t{p}\n" for p in changed).encode()

    monkeypatch.setattr(io, "git", git)
    registered = io.writer.apply_eligible

    def trace(requests, directory):
        assert directory == root and all((directory / r["record_path"]) in paths.values() for r in requests)
        calls.append([(r["rank"], r["status"]) for r in requests])
        return registered(requests, directory)

    monkeypatch.setattr(io.writer, "apply_eligible", trace)
    saved = {}

    def run(scope="one", stage="plan", **overrides):
        args = dict(scope=scope, stage=stage, released_base=task.BASE, prep_sha256=prep,
                    plan_sha256=saved.get((scope, "plan")) if stage != "plan" else None,
                    apply_sha256=saved.get((scope, "apply")) if stage == "repeat" else None,
                    first_sha256=saved.get(("one", "apply")) if scope == "rest" else None,
                    first_repeat_sha256=saved.get(("one", "repeat")) if scope == "rest" else None)
        result = task.execute(SimpleNamespace(**{**args, **overrides}))
        saved[scope, stage] = put(lane / f"writer-{scope}/{stage}.json", result)
        return json.loads(result)

    return SimpleNamespace(run=run, state=state, root=root, lane=lane, paths=paths, calls=calls,
                           full=full, slots=slots, control=json.loads(control), saved=saved, extra=extra)


def test_one_then_nine_registered_route_and_byte_stable_repeats(synthetic):
    s = synthetic
    assert task.BASE == "327b3eeec6df0c39994b53126f4c7b1ac69829a9" != task.previous.BASE
    for scope, ranks in (("one", RANKS[:1]), ("rest", RANKS[1:])):
        before = len(s.calls)
        plan = s.run(scope)
        assert tuple(r["rank"] for r in plan["rows"]) == ranks and len(s.calls) == before
        first = s.paths[1].stat()
        result = s.run(scope, "apply")
        assert result["writes"] == len(ranks)
        if scope == "rest":
            assert s.paths[1].stat() == first
        meta = io.metadata(plan["rows"])
        replay = s.run(scope, "repeat")
        assert replay["writes"] == 0 and result["readback"] == replay["readback"]
        assert io.metadata(plan["rows"]) == meta
        assert s.calls[before:] == [[(n, status) for n in ranks] for status in ("eligible", "already_linked")]
    checks = replay["readback"]
    assert checks["strict_gains"] == checks["reversals"] == 10 and checks["unchanged_siblings"] == 55
    assert checks["coordinate_changes"] == checks["qualification_changes"] == 0
    assert [r["rank"] for r in checks["details"]] == list(RANKS)


@pytest.mark.parametrize("fault", ["branch", "landed", "staged", "unrelated", "mode", "extra", "alias",
                                   "hardlink", "adapter", "review", "repeat", "registry", "prep", "plan"])
def test_stop_before_singleton_write(synthetic, fault):
    s = synthetic
    s.run()
    if fault in ("branch", "landed", "staged", "unrelated", "mode"):
        setattr(s.state, fault, "wrong" if fault in ("branch", "landed") else b"drift")
    elif fault == "extra":
        s.extra.append("ignored.tmp")
    elif fault == "alias":
        target = s.lane / "writer-one/plan.json"
        target.symlink_to(target.rename(s.lane / "alias"))
    elif fault == "hardlink":
        (s.lane / "alias").hardlink_to(s.paths[1])
    else:
        files = {"adapter": s.root / task.SCRIPT, "review": s.lane.parent / next(iter(task.REVIEWS)),
                 "repeat": s.lane / "batch/repeat.json", "registry": s.root / task.q.REGISTRY,
                 "prep": s.lane / "writer-prep/SHA256SUMS", "plan": s.lane / "writer-one/plan.json"}
        put(files[fault], b"changed")
    with pytest.raises(ValueError):
        s.run("one", "apply")
    assert not s.calls


@pytest.mark.parametrize("fault", ["wrong-control", "missing-repeat", "replay", "partial", "repeat-as-apply",
                                   "out-of-order", "modified-plan"])
def test_stop_before_remaining_writes(synthetic, fault):
    s = synthetic
    s.run()
    s.run("one", "apply")
    s.run("one", "repeat")
    plan = s.run("rest")
    opts = {}
    if fault == "wrong-control":
        put(s.paths[1], b"changed")
    elif fault == "missing-repeat":
        opts["first_repeat_sha256"] = None
    elif fault == "replay":
        opts["first_repeat_sha256"] = s.saved["one", "apply"]
    elif fault == "partial":
        row = plan["rows"][1]
        path = s.paths[row["rank"]]
        put(path, io.writer.render_link(path.read_bytes(), row["trait_id"], row["protein_id"],
                                       row["added_fields"]).encode())
    elif fault == "repeat-as-apply":
        opts["first_sha256"] = put(s.lane / "writer-one/apply.json", (s.lane / "writer-one/repeat.json").read_bytes())
    elif fault == "out-of-order":
        with pytest.raises(ValueError):
            s.run("one", "apply")
        assert len(s.calls) == 2
        return
    else:
        opts["plan_sha256"] = put(s.lane / "writer-rest/plan.json", encode(dict(plan, rows=plan["rows"][1:])))
    with pytest.raises(ValueError):
        s.run("rest", "apply", **opts)
    assert len(s.calls) == 2


@pytest.mark.parametrize("change", [dict(rank=5), dict(disposition="held"), dict(role_assigned=True),
                                    dict(qualification="QUALIFIED"), dict(coordinate_claims=1),
                                    dict(protein_id="other"), dict(unchanged_siblings=0)])
def test_no_held_substitution_or_added_claims(synthetic, change):
    s = synthetic
    full = deepcopy(s.full)
    full["rows"][1].update(change)
    with pytest.raises(ValueError):
        task.approved(full, s.slots, s.control)
    assert not s.calls
