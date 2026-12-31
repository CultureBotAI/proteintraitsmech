"""PTM M5 #1988, 2026-12-30. Synthetic Pfam gate and registered-editor tests.

Use focused pytest with Python -B. Reuse the #1986 invented registry, profiles
and Git stubs. All synthetic records and receipts stay in pytest's tmp_path.
"""

from copy import deepcopy
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts/adhoc"), str(ROOT / "tests")]
import m5_pfam_writer_1988 as writer  # noqa: E402
import test_m5_pfam_writer_1986 as fixtures  # noqa: E402

fixture_1986 = fixtures.case
io, review, save = writer.io, writer.review, fixtures.save
encode, digest = writer.serialized, writer.digest


def workspace(f, monkeypatch):
    """Run the real workspace checks on isolated files with the fixture's Git stub."""
    root = io.ROOT
    f.branch = writer.BRANCH
    f.refs.update({"HEAD^{tree}": writer.TREE, "--show-toplevel": str(root),
                   review.BASE + ":data/traits": f.refs[writer.BASE + ":data/traits"]})
    f.cached = b""
    f.others = f"{writer.SCRIPT}\0{writer.TEST}\0".encode()
    f.checks = []
    raw_git, raw_blob = io.git, io.blob

    def git(*args):
        if "--cached" in args:
            f.checks.append(len(f.calls))
            return f.cached
        if "--others" in args:
            return f.others
        return raw_git(*args)

    blobs = {review.TEST: review.TEST.encode()}
    for module in writer.dependencies():
        name = Path(module.__file__).relative_to(ROOT).as_posix()
        blobs[name] = name.encode()
        save(root / name, blobs[name])
        monkeypatch.setattr(module, "__file__", str(root / name))
    for name in (writer.SCRIPT, writer.TEST):
        save(root / name, name.encode())
    monkeypatch.setattr(writer, "__file__", str(root / writer.SCRIPT))
    monkeypatch.setattr(io, "git", git)
    monkeypatch.setattr(io, "blob", lambda base, key: blobs[key] if key in blobs else raw_blob(base, key))
    monkeypatch.chdir(root)
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GIT_NO_LAZY_FETCH", "1")
    monkeypatch.setenv("GIT_NO_REPLACE_OBJECTS", "1")
    monkeypatch.setenv("GIT_OPTIONAL_LOCKS", "0")
    return digest(writer.prior.code_pins((writer.SCRIPT, writer.TEST)))


def notes(lead, archive, monkeypatch):
    """Construct separate synthetic attestations after the full receipt is sealed."""
    rows = f"| Plan | `{writer.PLAN}` |\n| Control and repeat | `{writer.CONTROL}` |\n"
    source = ("# Source\n\n**PASS for archived source verification only.** "
              f"Base `{review.BASE}`.\n\n{rows}| Decision | `{writer.DECISION}` |\n"
              f"| Full and repeat | `{writer.FULL}` |\n")
    monkeypatch.setattr(writer, "QA", save(archive / "pfam-qa.md", source.encode()))
    preflight = ("# Identity\n\n**PASS for source and identity scope. HOLD all writes pending QA.** "
                 f"Fixture queue candidate `{writer.BASE}`, tree `{writer.TREE}`, checked.\n\n{rows}"
                 f"| Control decision | `{writer.DECISION}` |\n| Full and full-repeat | `{writer.FULL}` |\n"
                 f"| Lead QA | `{writer.QA}` |\n")
    monkeypatch.setattr(writer, "PREFLIGHT", save(lead / "preflight.md", preflight.encode()))


@pytest.fixture
def sample(fixture_1986, monkeypatch):
    """Adapt the old synthetic cohort, retaining a different shared pair from the real one."""
    f = fixture_1986
    monkeypatch.setattr(writer, "ROOT", io.ROOT)
    monkeypatch.setattr(writer, "BASE", fixtures.BASE)
    code_pin = workspace(f, monkeypatch)
    lead = io.ROOT.parent.parent / "lead"
    folder = lead.parent / "recheck/pfam/review"
    code = {name: name.encode() for name in (review.SCRIPT, review.TEST)}
    order = [1, *f.ranks[:15], f.ranks[27], 5, 11, 24]
    slots, rows, paths = [], [], {}
    for rank, n in enumerate(order, 1):
        paths[rank] = f.paths[n]
        slots.append(dict(f.plan["rows"][n - 1], rank=rank))
        row = deepcopy(f.full["rows"][n - 1])
        row["rank"] = rank
        if rank == 1 or rank > 17:
            row["options"] = [dict(o, disposition="held", reasons=["record_scope" if rank <= 18 else "source_scope"])
                              for o in slots[-1]["options"]]
        rows.append(row)
    f.paths.clear()
    f.paths.update(paths)
    plan = dict(f.plan, base=review.BASE, tree=review.TREE, rows=slots, code={k: digest(v) for k, v in code.items()})
    state = SimpleNamespace(plan=encode(plan), groups=slots)
    control = review.receipt(state, rows[1:2])
    monkeypatch.setattr(writer, "PLAN", save(folder / "plan.json", state.plan))
    monkeypatch.setattr(writer, "CONTROL", save(folder / "control.json", control))
    save(folder / "repeat.json", control)
    save(folder / "verify-control.json", review.verification(control))
    old_lead = folder.parent.parent / "lead"
    note = f"PASS pfam {writer.PLAN} {writer.CONTROL}\n".encode()
    monkeypatch.setattr(writer, "DECISION", save(old_lead / "pfam-control.md", note))
    full = review.receipt(state, rows, writer.CONTROL, writer.DECISION)
    monkeypatch.setattr(writer, "FULL", save(folder / "full.json", full))
    save(folder / "full-repeat.json", full)
    save(folder / "verify-full.json", review.verification(full))
    notes(lead, old_lead, monkeypatch)
    pins = {}

    def run(stage="plan", scope="one", **overrides):
        args = dict(stage=stage, scope=scope, review=folder, profiles=f.profiles, released_base=writer.BASE,
                    released_tree=writer.TREE, code_sha256=code_pin, write_scope=None if stage == "plan" else scope,
                    plan_sha256=pins.get((scope, "plan")) if stage != "plan" else None,
                    apply_sha256=pins.get((scope, "apply")) if stage == "repeat" else None,
                    first_sha256=pins.get(("one", "apply")) if scope == "rest" else None,
                    first_repeat_sha256=pins.get(("one", "repeat")) if scope == "rest" else None,
                    balance_sha256=pins.get("balance") if scope == "rest" else None)
        raw = writer.execute(SimpleNamespace(**{**args, **overrides}))
        pins[scope, stage] = save(io.ROOT.parent / f"writer-{scope}" / f"{stage}.json", raw)
        return json.loads(raw)

    def decision(prefix=b"", suffix=b"", lane="pfam-rest"):
        hashes = " ".join(pins["one", key] for key in ("plan", "apply", "repeat"))
        note = prefix + f"PASS {lane} {hashes}\n".encode() + suffix
        pins["balance"] = save(lead / "pfam-writer-control.md", note)

    f.plan, f.full, f.control = plan, json.loads(full), json.loads(control)
    f.folder, f.lead, f.run, f.decision = folder, lead, run, decision
    return f


def test_end_to_end(sample):
    def snapshot():
        return {n: (p.read_bytes(), p.stat().st_ino, p.stat().st_mtime_ns) for n, p in sample.paths.items()}

    start = snapshot()
    first = sample.run()
    assert first["writes"] == 0 and sample.seen == [2] and start == snapshot()
    assert set(first["rows"][0]["added_fields"]) == set(io.writer.PIN_FIELDS)
    with pytest.raises(ValueError):
        sample.run("apply", plan_sha256="0" * 64)
    assert not sample.calls
    sample.checks.clear()
    assert sample.run("apply")["writes"] == 1
    assert sample.checks == [0, 0, 1]
    one = snapshot()
    assert [n for n in start if one[n] != start[n]] == [2]
    with pytest.raises(ValueError):
        sample.run(scope="rest")
    sample.checks.clear()
    assert sample.run("repeat")["writes"] == 0 and one == snapshot()
    assert sample.checks == [1, 1, 2]
    with pytest.raises(ValueError):
        sample.run(scope="rest")
    for fault in (dict(prefix=b"NOT "), dict(suffix=b"HOLD\n"), dict(lane="pfam")):
        sample.decision(**fault)
        with pytest.raises(ValueError):
            sample.run(scope="rest")
    assert set(sample.seen) == {2}
    sample.decision()
    plan = sample.run(scope="rest")
    assert [r["rank"] for r in plan["rows"]] == list(range(3, 18)) and one == snapshot()
    applied = sample.run("apply", "rest")
    final = snapshot()
    assert [n for n in one if one[n] != final[n]] == list(range(3, 18))
    totals = applied["readback"]
    assert applied["writes"] == 15 and totals["strict_gains"] == totals["reversals"] == 16
    assert totals["unchanged_siblings"] == 48 and totals["qualification_changes"] == totals["coordinate_changes"] == 0
    replay = sample.run("repeat", "rest")
    assert replay["writes"] == 0 and replay["readback"] == totals and final == snapshot()
    assert sample.calls == [[(n, status) for n in ranks] for ranks in ([2], range(3, 18))
                            for status in ("eligible", "already_linked")]


@pytest.mark.parametrize("file", ["full-repeat.json", "verify-control.json", "verify-full.json", "control.json",
                                  "repeat.json", "plan.json", "full.json", "../../lead/pfam-control.md",
                                  "../../lead/pfam-qa.md", "preflight"])
def test_bad_archive(sample, file):
    path = sample.lead / "preflight.md" if file == "preflight" else sample.folder / file
    save(path, path.read_bytes() + b" ")
    with pytest.raises(ValueError):
        sample.run()
    assert not sample.calls and not sample.seen


@pytest.mark.parametrize("fault", ["dual", "hold", "slot", "control", "shared", "sibling", "context", "exact"])
def test_fixed_dispositions(sample, fault):
    rows = sample.full["rows"]
    if fault == "dual":
        rows[0]["options"].pop()
    elif fault == "hold":
        rows[-1]["options"][0]["disposition"] = "source_verified"
    elif fault == "slot":
        rows[5]["options"][0]["example_number"] += 1
    elif fault == "control":
        sample.control["rows"] = rows[2:3]
    elif fault == "shared":
        rows[16]["options"][0]["sequence_version"] += 1
    elif fault == "sibling":
        rows[3]["options"][0]["snapshot"]["matches"] = 2
    elif fault == "context":
        rows[3]["options"][0]["source_spans"].pop()
    elif fault == "exact":
        rows[3]["options"][0]["residues_equal"] = False
    with pytest.raises(ValueError):
        writer.approved(sample.plan, sample.full, sample.control)


@pytest.mark.parametrize("fault", ["no_preflight", "snapshot", "bound", "protected", "phase", "receipt"])
def test_stop_before_edit(sample, monkeypatch, fault):
    if fault == "no_preflight":
        monkeypatch.setattr(writer, "PREFLIGHT", None)
    elif fault == "snapshot":
        sample.full["rows"][1]["options"][0]["snapshot"]["classification_rank"] = 999
        row = sample.full["rows"][1]
        with pytest.raises(ValueError, match="historical example"):
            writer.old.prepare(SimpleNamespace(released_base=writer.BASE, profiles=sample.profiles), [row], 1)
        assert not sample.calls
        return
    elif fault == "bound":
        sample.bound.add(sample.full["rows"][1]["record_path"])
    elif fault == "protected":
        sample.paths[20].write_bytes(b"unexpected change")
    elif fault == "phase":
        with pytest.raises(ValueError):
            sample.run(write_scope="one")
        assert not sample.calls
        return
    elif fault == "receipt":
        sample.run()
        save(io.ROOT.parent / "writer-one/plan.json", b"{}")
    with pytest.raises(ValueError):
        sample.run("apply" if fault == "receipt" else "plan")
    assert not sample.calls


@pytest.mark.parametrize("name", [review.SCRIPT, review.TEST])
def test_review_code_drift(sample, monkeypatch, name):
    # Keep the approved plan and decision intact. Exercise the archive check
    # directly so that workspace dependency checks cannot mask it.
    blob = io.blob
    monkeypatch.setattr(io, "blob", lambda base, key: b"changed" if key == name else blob(base, key))
    with pytest.raises(ValueError, match="review code drift"):
        writer.sealed(sample.folder)
    assert not sample.calls and not sample.seen


@pytest.mark.parametrize("source,field", [
    (True, "scope"), (True, "base"), (True, "full"), (True, "duplicate"),
    (False, "scope"), (False, "base"), (False, "tree"), (False, "qa"),
    (False, "plan"), (False, "control"), (False, "decision"), (False, "unbound"),
])
def test_repinned_note_must_attest_the_review(sample, monkeypatch, source, field):
    preflight = sample.lead / "preflight.md"
    path = sample.folder.parent.parent / "lead/pfam-qa.md" if source else preflight
    original = path.read_text()
    fields = dict(base=review.BASE if source else writer.BASE, tree=writer.TREE, scope="PASS",
                  full=writer.FULL, qa=writer.QA, plan=writer.PLAN, control=writer.CONTROL,
                  decision=writer.DECISION)
    if field == "duplicate":
        changed = original + f"| Plan | `{writer.PLAN}` |\n"
    elif field == "unbound":
        changed = "unrelated QA"
    else:
        changed = original.replace(fields[field], "mismatch")
    assert changed != original
    if source:
        # Even the preflight now names the changed source note.
        pin = save(path, changed.encode())
        changed = preflight.read_text().replace(writer.QA, pin)
        monkeypatch.setattr(writer, "QA", pin)
    monkeypatch.setattr(writer, "PREFLIGHT", save(preflight, changed.encode()))
    with pytest.raises(ValueError, match="wrong QA attestation"):
        sample.run()
    assert not sample.calls and not sample.seen


@pytest.mark.parametrize("fault", [
    "released_base", "released_tree", "bytecode", "cwd", "git", "index", "extra", "code", "editor", "dependency",
])
def test_workspace_stops_before_projection(sample, monkeypatch, fault):
    message = "wrong workspace or code"
    overrides = {}
    if fault in ("released_base", "released_tree"):
        overrides[fault] = "f" * 40
        message = "wrong queue"
    elif fault == "bytecode":
        monkeypatch.setattr(sys, "dont_write_bytecode", False)
    elif fault == "cwd":
        monkeypatch.chdir(io.ROOT.parent)
    elif fault == "git":
        monkeypatch.setenv("GIT_INDEX_FILE", "other")
    elif fault == "index":
        sample.cached = b"staged"
    elif fault == "extra":
        sample.others += b"extra\0"
    elif fault == "code":
        (io.ROOT / writer.TEST).write_bytes(b"changed")
    elif fault == "editor":
        monkeypatch.setattr(io.writer, "PIN_FIELDS", ())
        message = "editor drift"
    elif fault == "dependency":
        (io.ROOT / review.SCRIPT).write_bytes(b"changed")
        message = "dependency drift"
    with pytest.raises(ValueError, match=message):
        sample.run(**overrides)
    assert not sample.calls and not sample.seen


def test_target(monkeypatch):
    refs = {"HEAD": writer.BASE, "HEAD^{tree}": writer.TREE}
    monkeypatch.setattr(io, "revision", lambda k: refs.get(k, "same"))
    monkeypatch.setattr(io, "git", lambda *args: writer.BRANCH.encode())
    writer.target(writer.BASE, writer.TREE)
    for key in ("HEAD", "HEAD^{tree}", writer.BASE + ":data/traits", writer.BASE + ":data/grounding"):
        with monkeypatch.context() as patch:
            patch.setitem(refs, key, "f" * 40)
            with pytest.raises(ValueError):
                writer.target(writer.BASE, writer.TREE)
    monkeypatch.setattr(io, "git", lambda *args: b"wrong-branch")
    with pytest.raises(ValueError):
        writer.target(writer.BASE, writer.TREE)
