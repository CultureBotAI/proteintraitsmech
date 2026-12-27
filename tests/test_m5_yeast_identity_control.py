"""PTM #1935 follow-up, 2026-12-26. Exercise the control on synthetic temporary files only."""

from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_yeast_identity_control as task  # noqa: E402


@pytest.fixture
def case(monkeypatch, tmp_path):
    root = tmp_path.resolve()
    pins = dict(uniprot_release="2001_01", sequence_version=1, sequence_sha256="c" * 64)
    trait, protein = "Fixture:t1", "Synthetic:p"
    examples = [dict(protein_id=f"Synthetic:s{i}") for i in range(7)]
    examples.insert(3, dict(protein_id=protein, sequence_length=8, reviewed=True,
                            source="SWISSPROT_PROFILE", family_classifications=[trait]))
    raw = yaml.safe_dump(dict(identifier=trait, trait_axis="SEQUENCE", canonical_examples=examples),
                         sort_keys=False).encode()
    new = task.writer.render_link(raw, trait, protein, pins).encode()
    path = root / "data/traits/sequence/test/fixture.yaml"
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    row = dict(trait_id=trait, protein_id=protein, record_path=path.relative_to(root).as_posix(),
               blob="a" * 40, record_sha256=task.digest(raw), projected_sha256=task.digest(new),
               prior=dict(examples=8), added_fields=pins, example_number=4, unchanged_siblings=7,
               identity=dict(version="synthetic"))
    refs = {protein: {**pins, "sequence_length": 8}}
    monkeypatch.setattr(task, "ROOT", root)
    monkeypatch.setattr(task.install, "ROOT", root)
    monkeypatch.setattr(task.install, "blob", lambda *_: raw)
    monkeypatch.setattr(task.install, "revision", lambda *_: "a" * 40)
    monkeypatch.setattr(task.install.discovery, "check_record", lambda *_: None)
    monkeypatch.setattr(task.pre.q, "schema_ok", lambda *_: True)
    # Isolate schema validation of the abbreviated fixture. Use the real writer,
    # preimage check, byte-for-byte readback, registry comparison and reversal.
    monkeypatch.setattr("record_io.validate_record_candidate", lambda *_: None)
    return row, raw, new, refs, path


def test_first_application_and_repeat(case):
    row, raw, new, refs, path = case
    assert task.images(row) == (raw, new)
    report = task.publish(row, raw, new, refs, False)
    assert path.read_bytes() == new and report["applied"]["count"] == 1
    assert report["readback"] == dict(strict_gains=1, unchanged_siblings=7, examples=8,
                                      reversals=1, coordinate_changes=0, qualification_changes=0)
    st = path.stat()
    replay = task.publish(row, raw, new, refs, True)
    assert replay["applied"] == dict(count=0, rows=[])
    assert replay["readback"] == report["readback"] and path.read_bytes() == new
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (st.st_ino, st.st_mtime_ns)


@pytest.mark.parametrize("drift", ["before", "after", "pins", "path", "blob"])
def test_changed_input_rejected(case, drift):
    row, raw, _, _, path = case
    if drift == "before":
        row["record_sha256"] = "0" * 64
    elif drift == "after":
        row["projected_sha256"] = "0" * 64
    elif drift == "pins":
        row["added_fields"]["sequence_version"] = True
    elif drift == "path":
        row["record_path"] = "../elsewhere.yaml"
    else:
        row["blob"] = "b" * 40
    with pytest.raises(ValueError):
        task.images(row)
    assert path.read_bytes() == raw


@pytest.mark.parametrize("drift", ["sibling", "phase", "postimage"])
def test_drift_before_writer(case, monkeypatch, drift):
    row, raw, new, refs, path = case
    if drift == "sibling":
        path.write_bytes(raw.replace(b"Synthetic:s6", b"Synthetic:s7"))
    elif drift == "postimage":
        path.write_bytes(new)
    live = path.read_bytes()
    monkeypatch.setattr(task.writer, "apply_eligible", lambda *_: pytest.fail("unexpected write"))
    with pytest.raises(ValueError, match="unexpected live bytes|phase drift"):
        task.publish(row, raw, new, refs, drift == "phase")
    assert path.read_bytes() == live


@pytest.mark.parametrize("drift", ["none", "missing", "digest", "content", "evidence", "source"])
def test_inspected_plan_gate(case, monkeypatch, drift):
    row, raw, new, refs, path = case
    launcher = task.ROOT / task.HELPER
    launcher.parent.mkdir(parents=True)
    launcher.write_bytes(b"fixture")
    monkeypatch.setattr(task, "workspace", lambda *_: None)
    monkeypatch.setattr(task, "control", lambda _: (row, {}, {}, []))
    monkeypatch.setattr(task.install, "load_sources", lambda *_: ((refs,), {}))
    monkeypatch.setattr(task.pre.adapter, "_shared_pins", lambda *_: None)
    monkeypatch.setattr(task.pre.q, "identity", lambda *_: (row["identity"],))
    monkeypatch.setattr(task.pre, "project", lambda *_: row)
    args = ["--main", str(task.ROOT), "--work-root", str(task.ROOT)]
    plan = task.main(args)
    assert path.read_bytes() == raw
    saved = task.ROOT / "plan.json"
    saved.write_bytes(plan + b" " if drift == "content" else plan)
    args.append("--apply")
    if drift != "missing":
        sha = "0" * 64 if drift == "digest" else task.digest(saved.read_bytes())
        args.extend(["--plan", str(saved), "--plan-sha256", sha])
    if drift == "evidence":
        monkeypatch.setattr(task.pre, "project", lambda *_: {**row, "example_number": 1})
    if drift == "source":
        monkeypatch.setattr(task.pre.q, "identity", lambda *_: ({"version": "changed"},))
    if drift == "none":
        task.main(args)
        assert path.read_bytes() == new
        return
    monkeypatch.setattr(task, "publish", lambda *_: pytest.fail("unexpected write"))
    with pytest.raises(ValueError, match="inspected plan|pin drift|differs from replay|replay drift|source identity"):
        task.main(args)
    assert path.read_bytes() == raw
