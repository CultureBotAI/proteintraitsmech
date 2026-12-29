"""PTM #1954 follow-up, 2026-12-28. Exercise the real writer on invented examples."""

import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_registry_round_install as task  # noqa: E402
import m5_registry_scope_1960 as screen  # noqa: E402
import check_registry_scope_1960 as summary  # noqa: E402
from test_m5_registry_component_install import example  # noqa: E402,F401


@pytest.fixture
def preview(example, monkeypatch):  # noqa: F811
    _, paths, rows = example
    root = task.io.ROOT
    refs = task.prior.replay()
    revision = task.io.revision
    monkeypatch.setattr(task.io, "revision", lambda spec: task.prior.BASE if spec == "HEAD" else revision(spec))
    monkeypatch.setattr(task, "ROOT", root)
    monkeypatch.setattr(task, "COUNT", len(rows))
    monkeypatch.setattr(task, "workspace", lambda _: "a" * 64)
    monkeypatch.setattr(task, "screened", lambda _: rows)
    monkeypatch.setattr(task.io.post, "grounding", lambda *_: (refs, {}))

    def run(scope, plan=None, first=None):
        args = SimpleNamespace(scope=scope, apply=plan is not None, round=root)
        return task.execute(args, plan, first)

    return run, paths, rows


def test_one_then_rest_without_rewriting(preview):
    run, files, rows = preview
    originals = task.io.metadata(rows)
    plan = run("one")
    assert task.io.metadata(rows) == originals
    first = run("one", plan)
    assert json.loads(first)["writes"] == 1
    assert all(task.io.metadata(rows)[r["record_path"]] == originals[r["record_path"]] for r in rows[1:])
    assert json.loads(run("one", plan))["writes"] == 0
    rest = run("rest", first=first)
    assert json.loads(rest)["rows"] == rows[1:]
    result = json.loads(run("rest", rest, first))
    assert result["writes"] == 2
    assert result["readback"] == {"examples": 6, "strict_gains": 3, "unchanged_siblings": 3,
                                  "reversals": 3, "qualification_changes": 0, "coordinate_changes": 0}
    before = task.io.metadata(rows)
    assert json.loads(run("rest", rest, first))["writes"] == 0
    assert before == task.io.metadata(rows)
    for path, row in zip(files, rows, strict=True):
        assert task.digest(path.read_bytes()) == row["projected_sha256"]


@pytest.mark.parametrize("drift", ["first", "repeat", "pin", "target", "other", "order", "plan", "position"])
def test_fail_before_writing_the_rest(preview, monkeypatch, drift):
    run, files, rows = preview
    plan = run("one")
    first = run("one", plan)
    rest = run("rest", first=first)
    if drift == "first":
        first += b" "
    elif drift == "repeat":
        first = run("one", plan)
    elif drift == "pin":
        rows[-1]["added_fields"]["sequence_version"] = True
    elif drift in ("target", "other"):
        path = files[0 if drift == "target" else -1]
        path.write_bytes(path.read_bytes() + b"\n")
    elif drift == "order":
        rows[1:] = rows[:0:-1]
    elif drift == "plan":
        rest += b" "
    else:
        rows[-1]["example_number"] = 2
    before = task.io.metadata(rows)
    monkeypatch.setattr(task.io.writer, "apply_eligible", lambda *_: pytest.fail("unexpected write"))
    with pytest.raises(ValueError):
        run("rest", rest, first)
    assert before == task.io.metadata(rows)


def test_scope_and_repeat_require_whole_prefix():
    assert task.phase("one", [False]*70, False) == (0, 1, False)
    assert task.phase("rest", [True] + [False]*69, False) == (1, 70, False)
    assert task.phase("rest", [True]*70, True) == (1, 70, True)
    for flags in ([False]*70, [True]*69, [True]*69 + [False], [False] + [True]*69, [True]*73):
        with pytest.raises(ValueError):
            task.phase("rest", flags, True)


@pytest.mark.parametrize("option", [["--apply"], ["--plan", "file"], ["--first-sha256", "unused"]])
def test_historical_inspection_cannot_install(monkeypatch, option):
    monkeypatch.setattr(sys, "argv", ["test", "inspect-all", "--round", ".", "--reconciliation", ".", *option])
    monkeypatch.setattr(task, "execute", lambda *_: pytest.fail("unexpected installation path"))
    monkeypatch.setattr(task, "inspect", lambda *_: pytest.fail("unexpected source access"))
    with pytest.raises(ValueError, match="inspection is read-only"):
        task.main()


def test_drop_raw_evidence_and_preserve_holds():
    def row(i):
        return dict(trait_id=f"test:{i}", protein_id="test", record_path=f"data/traits/sequence/test/{i}.yaml",
                    blob="oid", record_sha256="before", projected_sha256="after", added_fields={},
                    example_number=1, unchanged_siblings=0, prior={}, function_evidence="private")

    new = dict(rows=[row(i) for i in range(50)], skipped=[row(i) for i in range(50, 103)],
               writes=0, promotions=0)
    new["rows"][0].update(trait_id="InterPro:IPR018808", protein_id="UniProtKB:P25623")
    earlier = dict(rows=[dict(row(i), disposition="identity_only" if i < 126 else "outside_stored_cap")
                         for i in range(103, 128)], writes=0, promotions=0)
    active = task.select(new, earlier)
    assert len(active) == 73 and active[-1]["trait_id"] == "test:125"
    assert all("function_evidence" not in item for item in active)
    new["skipped"][-1]["trait_id"] = "test:125"
    with pytest.raises(ValueError, match="identity partition"):
        task.select(new, earlier)


@pytest.mark.parametrize("error", ["release", "reorder", "overlap", "control", "extra", "decision", "missing"])
def test_cross_round_holds_cannot_be_released(error):
    rows = [dict(protein_id=str(i if i != 46 else 45), trait_id=str(i)) for i in range(1, 74)]

    def receipt():
        decisions = [dict(rank=i, row_sha256=task.digest(task.serialized(row)),
                          holds=["source"] if i in (41, 45, 46) else [])
                     for i, row in enumerate(rows, 1)]
        return dict(stage="all", base=task.PREVIEW, qa=task.SCOPE["lead/batch-qa.md"],
                    manifest=task.SCOPE["continuation/receipts/SHA256SUMS"],
                    control_sha256=task.SCOPE["scope-one.json"], remaining=70, held=[41, 45, 46],
                    selection=task.digest(task.serialized(rows)), rows=decisions, writes=0, approvals=0)

    review = receipt()
    selected = task.reconcile(rows, review)
    assert selected == [row for row in rows if row["protein_id"] not in {"41", "45"}]
    if error == "release":
        review["rows"][40]["holds"] = []
    elif error == "reorder":
        review["rows"].reverse()
    elif error == "overlap":
        rows[-1]["protein_id"] = "45"
        review = receipt()
    elif error == "control":
        review["control_sha256"] = "changed"
    elif error == "extra":
        rows.append(dict(protein_id="74", trait_id="74"))
    elif error == "decision":
        review["rows"][-1]["row_sha256"] = "bad"
    else:
        review["rows"].pop()
    with pytest.raises(ValueError):
        task.reconcile(rows, review)


def test_scope_screen_checks_keywords_and_synonyms():
    old = SimpleNamespace(blocked=lambda text: "excluded" in text)
    assert screen.tail.source_blocked(old, b"DE   label\nKW   excluded", "name", "profile")
    assert not screen.tail.source_blocked(old, b"DE   label\n", "name", "profile")
    assert screen.tail.record_blocked(old, "path", {"label": "label", "synonyms": ["excluded"]})


def test_aggregate_cannot_reuse_withheld_protein(monkeypatch):
    monkeypatch.setattr(task, "HELD", [2])

    def row(i, pid):
        return dict(trait_id=str(i), protein_id=pid, record_path=f"data/traits/sequence/{i}.yaml",
                    unchanged_siblings=1)

    first, held = row(1, "ok"), row(2, "hold")
    report = summary.audit([first, held], [first], [row(3, "ok")], set())
    assert report["combined"] == dict(traits=2, proteins=1, siblings=2)
    with pytest.raises(ValueError, match="held carrier reused"):
        summary.audit([first, held], [first], [row(3, "hold")], set())
    with pytest.raises(ValueError, match="held carrier reused"):
        summary.audit([first, held], [first], [row(3, "later")], {"later"})
    with pytest.raises(ValueError, match="held carrier reused"):
        summary.audit([first, held], [first], [row(3, "later")], {"ok"})
    with pytest.raises(ValueError, match="overlap"):
        summary.audit([first, held], [first], [first], set())


def test_both_rounds_propagate_holds(monkeypatch):
    earlier = dict(role_notes={"a": {"decision": "hold"}, "other": {"decision": "support"}},
                   skipped=[dict(protein_id="b", reason="excluded_source")])
    later = dict(carrier_context_only={"c": {"context": "hold"}, "ok": {"context": "support"}},
                 skipped=[dict(protein_id="d", reason="insufficient_positive_context"),
                          dict(protein_id="e", reason="retained_subject_hold"),
                          dict(protein_id="f", reason="retained_role_hold"),
                          dict(protein_id="g", reason="excluded_source"),
                          dict(reason="no_stored_match")])
    blocked = task.held_carriers(earlier, later)
    assert blocked == set("abcdefg")
    monkeypatch.setattr(screen.q, "identity", lambda *_: ({k: 1 for k in screen.q.PIN_FIELDS},))
    monkeypatch.setattr(task, "image", lambda *_: (b"label: example", None))
    old = SimpleNamespace(blocked=lambda _: False)
    for pid in [*blocked, "ok"]:
        sources = ({pid: {"protein_label": "label"}}, {}, {pid: [{"name": "name"}]},
                   {pid: b"DE   label"}, {})
        row = dict(protein_id=pid, record_path="sample", added_fields={k: 1 for k in screen.q.PIN_FIELDS})
        result = screen.reconcile(old, row, sources, blocked)
        assert result["holds"] == ([] if pid == "ok" else ["prior_hold"])


@pytest.mark.parametrize("options", [
    ["one", "--first", "unused"], ["one", "--apply"], ["one", "--plan", "unused"],
    ["one", "--apply", "--plan", "unused"], ["rest"], ["rest", "--first", "unused"],
    ["rest", "--first-sha256", "bad"], ["rest", "--apply", "--first", "unused", "--first-sha256", "bad"],
])
def test_unpaired_receipts_refused_before_read(monkeypatch, options):
    monkeypatch.setattr(sys, "argv", ["test", "--round", ".", "--reconciliation", ".", *options])
    monkeypatch.setattr(task.io, "pinned", lambda *_: pytest.fail("unexpected read"))
    with pytest.raises(ValueError, match="missing or unexpected receipt"):
        task.main()


@pytest.mark.parametrize("change", ["control", "original", "deferred", "new_hold"])
def test_review_cannot_change_either_cohort(change):
    rows = [dict(rank=1, holds=[])]
    later = [dict(trait_id=str(i)) for i in range(37)]
    review = dict(rows=rows, selection="same", held=task.HELD)
    decisions = [dict(row_sha256=task.digest(task.serialized(row)), holds=[]) for row in later]
    revised = dict(review, deferred=decisions, remaining=70, approvals=0, writes=0,
                   control_sha256=task.SCOPE["review-1961/review-one.json"])
    task.recheck(review, revised, later)
    if change == "control":
        revised["control_sha256"] = "different"
    elif change == "original":
        revised["rows"] = []
    elif change == "deferred":
        later.reverse()
    else:
        decisions[1]["holds"].append("prior_hold")
    with pytest.raises(ValueError, match="reviewed exclusions differ"):
        task.recheck(review, revised, later)


def test_refuse_bytecode_before_project_imports(tmp_path):
    script = tmp_path / "install.py"
    script.write_bytes(Path(task.__file__).read_bytes())
    (tmp_path / "m5_registry_component_install.py").write_text("raise RuntimeError('late guard')\n")
    proc = subprocess.run([sys.executable, "-E", "-S", str(script), "inspect-one"], cwd=tmp_path,
                          capture_output=True, text=True)
    assert proc.returncode != 0 and "use Python -B" in proc.stderr
    assert not (tmp_path / "__pycache__").exists()


def test_inspection_reads_live_file_and_checks_drift(preview, monkeypatch):
    _, files, rows = preview
    monkeypatch.setattr(task, "PREVIEW", task.prior.BASE)
    before = task.io.metadata(rows)
    result = json.loads(task.inspect(None, len(rows)))
    assert result["checked"] == len(rows) and result["writes"] == 0
    assert before == task.io.metadata(rows)
    files[0].write_bytes(files[0].read_bytes() + b"\n")
    with pytest.raises(ValueError, match="clean historical checkout"):
        task.inspect(None, 1)


def test_live_rejects_unrelated_diff(preview):
    run, _, _ = preview
    extra = task.io.ROOT / "unrelated.txt"
    extra.write_text("unrelated\n")
    task.io.git("add", "--", "unrelated.txt")
    with pytest.raises(ValueError, match="unexpected diff"):
        run("one")


@pytest.mark.parametrize("drift", ["staged", "untracked", "symlink"])
def test_real_checkout_guards(example, monkeypatch, drift):  # noqa: F811
    root, base = task.io.ROOT, task.prior.BASE
    monkeypatch.chdir(root)
    monkeypatch.setattr(task.q, "ROOT", root)
    monkeypatch.setattr(task, "ROOT", root)
    monkeypatch.setattr(task, "TREE", base)
    script = root / task.SCRIPT
    script.parent.mkdir(parents=True)
    script.write_text("fixture")
    monkeypatch.setattr(task, "__file__", str(script))
    task.io.git("symbolic-ref", "HEAD", "refs/heads/" + task.BRANCH)
    monkeypatch.setattr(task.io, "revision", lambda _: base)
    lock = root / "data/grounding/.grounding-registries.lock"
    lock.parent.mkdir(parents=True)
    lock.touch()
    assert task.workspace(base) == task.digest(b"fixture")
    if drift == "symlink":
        lock.unlink()
        lock.symlink_to(script)
    else:
        (root / "data/extra").write_text("unreviewed\n")
        if drift == "staged":
            task.io.git("add", "--", "data/extra")
    with pytest.raises(ValueError, match="unexpected"):
        task.workspace(base)
