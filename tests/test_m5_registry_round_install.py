"""PTM #1954 follow-up, 2026-12-28. Exercise the real writer on invented examples."""

import json
from pathlib import Path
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
    assert screen.source_blocked(old, b"DE   label\nKW   excluded", "name", "profile")
    assert not screen.source_blocked(old, b"DE   label\n", "name", "profile")
    assert screen.record_blocked(old, "path", {"label": "label", "synonyms": ["excluded"]})


def test_aggregate_cannot_reuse_withheld_protein(monkeypatch):
    monkeypatch.setattr(task, "HELD", [2])

    def row(i, pid):
        return dict(trait_id=str(i), protein_id=pid, record_path=f"data/traits/sequence/{i}.yaml",
                    unchanged_siblings=1)

    first, held = row(1, "ok"), row(2, "hold")
    report = summary.audit([first, held], [first], [row(3, "ok")])
    assert report["combined"] == dict(traits=2, proteins=1, siblings=2)
    with pytest.raises(ValueError, match="held carrier reused"):
        summary.audit([first, held], [first], [row(3, "hold")])
    with pytest.raises(ValueError, match="overlap"):
        summary.audit([first, held], [first], [first])
