"""Offline regression checks for the #1887 legacy-link replay, 2026-12-26."""

import json
from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_interpro_install_batch as batch  # noqa: E402
import m5_interpro_install_one as control  # noqa: E402


def test_each_installed_identity_resolves_on_its_own_example():
    """Check the public records without the private selection and approval ledgers."""
    root = Path(__file__).resolve().parents[1]
    targets = {"InterPro:" + t: "UniProtKB:" + p for t, p in batch.ACCEPTED}
    assert len(targets) == 10 and len(set(targets.values())) == 9
    with (root / batch.qa.REGISTRY).open() as stream:
        refs = {r["protein_id"]: r for r in map(json.loads, stream)}
    folder = root / "data/traits/sequence/domain/interpro"
    for trait, protein in targets.items():
        suffix = trait.split(":")[1].lower()
        path, = folder.glob(f"*-{suffix}.yaml")
        doc = yaml.safe_load(path.read_bytes())
        assert doc["identifier"] == trait
        example, = [e for e in doc["canonical_examples"] if e["protein_id"] == protein]
        ref = refs[protein]
        assert example["taxon_id"] == ref["taxon_id"] == "NCBITaxon:559292"
        assert example["uniprot_release"] == ref["uniprot_release"] == "2026_03"
        assert example["sequence_sha256"] == ref["sequence_sha256"] == batch.digest(ref["sequence"].encode())
        assert example["sequence_version"] == ref["sequence_version"]
        assert batch.qa.sequence_backed({**doc, "canonical_examples": [example]},
                                        str(path.relative_to(root)), refs), trait


def test_reservation_drift_stops_before_reading_private_sources(tmp_path, monkeypatch):
    path = tmp_path / "proposal.tsv"
    original = b"trait_id\tprotein_id\nInterPro:IPR000988\tUniProtKB:P04449\n"
    path.write_bytes(original.replace(b"P04449", b"P04450"))
    monkeypatch.setattr(control, "PINS", {"proposal": (path, control.digest(original))})
    with pytest.raises(ValueError, match="input drift: proposal"):
        control.inputs()


@pytest.mark.parametrize("reason", ["missing plan", "changed plan", "unrelated edit", "stale receipt"])
def test_control_requires_reviewed_bytes_before_writing(tmp_path, monkeypatch, reason):
    root = tmp_path.resolve()
    target = root / control.PATH
    target.parent.mkdir(parents=True)
    before, after = b"original record\n", b"reviewed record\n"
    target.write_bytes(before if reason != "unrelated edit" else before + b"# later edit\n")
    plan = {"rows": [{"trait_id": control.TRAIT, "protein_id": control.PID, "status": "eligible"}]}
    out = root / ".temp"
    out.mkdir()
    if reason != "missing plan":
        (out / "plan.json").write_bytes(control.serialized({} if reason == "changed plan" else plan))
    if reason == "stale receipt":
        (out / "apply-one.json").write_bytes(b"earlier receipt\n")
    saved = {p: p.read_bytes() for p in (target, *out.iterdir())}
    monkeypatch.setattr(control, "ROOT", root)
    monkeypatch.setattr(control, "OUT", out)
    monkeypatch.setattr(control.os, "umask", lambda _mask: None)
    monkeypatch.setattr(control, "prepare", lambda profiles: (plan, before, after, {}, (), None))
    monkeypatch.setattr(control.writer, "apply_eligible", lambda *_: pytest.fail("unexpected write"))
    profiles = root / "profiles.jsonl"
    profiles.touch()
    monkeypatch.setattr(sys, "argv", ["control", "--apply", "--profiles", str(profiles)])
    with pytest.raises((FileNotFoundError, ValueError), match={
        "missing plan": "plan.json", "changed plan": "receipt mismatch",
        "unrelated edit": "unexpected disk bytes", "stale receipt": "refusing to replace",
    }[reason]):
        control.main()
    assert {p: p.read_bytes() for p in (target, *out.iterdir())} == saved


def test_batch_rejects_incomplete_proof_before_opening_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(batch, "ONE", tmp_path.resolve())
    (tmp_path / "plan.json").write_bytes(b"only a plan")
    digest = batch.digest(b"only a plan")
    (tmp_path / "checksums.sha256").write_text(f"{digest}  plan.json\n")
    monkeypatch.setattr(batch, "workspace", lambda scope: "frozen")
    monkeypatch.setattr(batch, "inputs", lambda scope: ([{}], {}, {}))
    monkeypatch.setattr(batch, "grounding", lambda *_: pytest.fail("missing first installation"))
    with pytest.raises(ValueError, match="incomplete control evidence"):
        batch.prepare("ten")


def test_proof_rejects_replaced_or_duplicated_files(tmp_path):
    path = tmp_path.resolve() / "check.log"
    path.write_bytes(b"PASS")
    line = f"{batch.digest(path.read_bytes())}  check.log\n".encode()
    assert batch.manifest(path.parent, line) == {"check.log"}
    with pytest.raises(ValueError, match="checksum mismatch"):
        batch.manifest(path.parent, line + line)
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        batch.manifest(path.parent, line)


def test_batch_counts_control_once_and_records_no_repeat_writes():
    rows = [
        {"trait_id": t, "protein_id": p, "expected_sha256": str(i),
         "status": "eligible" if i else "already_linked"}
        for i, (t, p) in enumerate(batch.ACCEPTED)
    ]
    plan = {"rows": rows, "traits": len(rows), "branch": control.BRANCH,
            "base": control.BASE, "launcher_sha256": "test",
            "before": {"already_linked": 1, "eligible": 9}}
    first = batch.receipt(plan, b"diff", False)
    repeat = batch.receipt(plan, b"diff", True)
    assert first["retained_linked"] == 1 and first["new_strict"] == 9
    assert first["installed_net_strict"] == repeat["installed_net_strict"] == 10
    assert [r["trait_id"] for r in first["applied"]["rows"]] == [r["trait_id"] for r in rows[1:]]
    assert repeat["applied"] == {"count": 0, "rows": []}
    assert repeat["new_strict"] == 0 and repeat["retained_linked"] == 10


def test_interpro_control_requires_the_supplied_profiles(tmp_path, monkeypatch, capsys):
    profiles = tmp_path / "original profiles.jsonl"
    monkeypatch.setattr(sys, "argv", ["control", "--profiles", str(profiles)])
    monkeypatch.setattr(control.os, "umask", lambda _mask: None)
    seen = []

    def stop_at_preparation(path):
        seen.append(path)
        raise RuntimeError("preparation reached")

    monkeypatch.setattr(control, "prepare", stop_at_preparation)
    with pytest.raises(SystemExit) as exc:
        control.main()
    assert exc.value.code == 2 and "--profiles" in capsys.readouterr().err
    assert not seen
    profiles.touch()
    with pytest.raises(RuntimeError, match="preparation reached"):
        control.main()
    assert seen == [profiles.resolve()]
