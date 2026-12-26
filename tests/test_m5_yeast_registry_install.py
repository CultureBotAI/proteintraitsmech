"""PTM M5 yeast registry rollout, 2026-12-26. Synthetic in-memory tests only.

Exercise release gates, identity, reversible readback and receipt failures.
No archives, checkout records, installation, Git calls or persistent outputs.
"""

from copy import deepcopy
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_yeast_registry_install as task  # noqa: E402


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("test attempted external I/O")

    for module, name in ((task, "git"), (task.post, "git"), (task.discovery, "git"),
                         (task.q, "git"), (task, "read"), (task.post, "work_bytes"),
                         (task.writer, "apply_eligible"), (task.subprocess, "run"),
                         (task.q, "persist"), (task.q, "verified_stream")):
        monkeypatch.setattr(module, name, forbidden)


@pytest.fixture
def sample():
    pins = {"uniprot_release": "2001_01", "sequence_version": 1, "sequence_sha256": "c" * 64}
    record = {"identifier": "Fixture:t1", "trait_axis": "SEQUENCE", "label": "Synthetic class",
              "canonical_examples": [
                  {"protein_id": "Synthetic:other", "protein_label": "Unchanged"},
                  {"protein_id": "Synthetic:p", "sequence_length": 8, "reviewed": True,
                   "source": "SWISSPROT_PROFILE", "family_classifications": ["Fixture:t1"]}]}
    before = yaml.safe_dump(record, sort_keys=False).encode()
    row = {"trait_id": record["identifier"], "protein_id": "Synthetic:p", "status": "eligible",
           "record_path": "data/traits/sequence/test/fixture.yaml", "record_sha256": task.digest(before),
           "blob": "3" * 40, "added_fields": pins, "example_number": 2, "prior": {"examples": 2},
           "unchanged_siblings": 1, "protein_used_on_other_reserved_trait": True, **pins}
    projected = task.writer.render_link(before, *task.pair(row), pins).encode()
    row["expected_sha256"] = row["projected_sha256"] = task.digest(projected)
    return row, before, projected, {"Synthetic:p": {**pins, "sequence_length": 8}}


@pytest.mark.parametrize("scope,approval,allowed", [
    ("one", None, True), ("one", "a" * 64, False), ("batch", None, False),
    ("batch", "short", False), ("batch", "b" * 64, True), ("other", None, False),
])
def test_release_requires_explicit_scope_and_same_commit(scope, approval, allowed):
    spec = {"queue_commit": "a" * 40, "scope": "one", "status": "provisional"}
    args = SimpleNamespace(scope=scope, released_base=spec["queue_commit"], accepted_control_sha256=approval)
    if allowed:
        task.require_release(args, spec)
    else:
        with pytest.raises(ValueError):
            task.require_release(args, spec)
    args.released_base = "b" * 40
    with pytest.raises(ValueError, match="SHA reconciliation"):
        task.require_release(args, spec)


def test_manifest_binds_exact_files_and_contents(monkeypatch):
    folder = Path("fixtures")
    raw = b"synthetic evidence"
    files = {folder / "entry": raw, folder / "SHA256SUMS": f"{task.digest(raw)}  entry\n".encode()}
    monkeypatch.setattr(task, "read", files.__getitem__)
    sha = task.digest(files[folder / "SHA256SUMS"])
    assert task.verify_manifest(folder, sha, {"entry"}) == {"entry": raw}
    with pytest.raises(ValueError, match="incomplete"):
        task.verify_manifest(folder, sha, {"entry", "other"})
    files[folder / "entry"] += b"!"
    with pytest.raises(ValueError, match="pin drift"):
        task.verify_manifest(folder, sha)


@pytest.mark.parametrize("names", [["../sibling"], ["/outside"], ["unsafe/../file"], ["a", "a"]])
def test_unsafe_and_duplicate_manifest_paths(monkeypatch, names):
    data = b"synthetic"
    manifest = "".join(f"{task.digest(data)}  {name}\n" for name in names).encode()
    monkeypatch.setattr(task, "read", lambda p: manifest if p.name == "SHA256SUMS" else data)
    with pytest.raises(ValueError, match="unsafe or duplicate"):
        task.verify_manifest(Path("fixtures"), task.digest(manifest))


def test_control_fields_are_type_strict(sample):
    row = dict(sample[0], function_evidence={"start": 17})
    expected = {"rank": 1, "function_line": 17, "sequence_version": 1, "trait_id": row["trait_id"]}
    task.check_control(row, expected)
    for key, value in (("sequence_version", True), ("rank", 2), ("function_line", 18)):
        with pytest.raises(ValueError, match="control identity"):
            task.check_control(row, {**expected, key: value})


def test_distinct_traits_paths_and_held_pairs(sample):
    row = sample[0]
    other = dict(row, trait_id="Fixture:t2", record_path="data/traits/sequence/test/two.yaml")
    hold = dict(row, protein_id="Synthetic:held", reason="uncertain")
    assert task.check_unique([row, other], [hold])["distinct_pairs"] == 2
    for key in ("record_path", "trait_id"):
        with pytest.raises(ValueError, match="overlap"):
            task.check_unique([row, {**other, key: row[key]}], [])
    for bad in (dict(row, reason="held"), dict(hold, reason=" ")):
        with pytest.raises(ValueError, match="hold"):
            task.check_unique([row], [bad])


@pytest.mark.parametrize("path", ["../outside.yaml", "/absolute.yaml", "data/traits/function/item.yaml",
                                 "data/traits/sequence/../wrong.yaml", "data/traits/sequence/file.txt"])
def test_path_boundaries(path):
    with pytest.raises(ValueError, match="unsafe"):
        task.record_path({"record_path": path})


def test_shared_carrier_is_allowed_only_with_identical_pins(sample):
    row, _, _, refs = sample
    prior = dict(row, trait_id="Fixture:prior", status=task.q.VERIFIED)
    original = {"identifier": prior["trait_id"],
                "canonical_examples": [{"protein_id": prior["protein_id"], **row["added_fields"]}]}

    def verify():
        return task.shared_links([prior], [row], refs, prior["trait_id"], lambda _: yaml.safe_dump(original))

    assert verify() == {row["protein_id"]}
    original["canonical_examples"][0]["sequence_version"] = True
    with pytest.raises(ValueError, match="shared protein"):
        verify()
    del original["canonical_examples"][0]["sequence_version"]
    with pytest.raises(ValueError, match="shared protein"):
        verify()


def test_no_early_expansion_or_stale_control(monkeypatch):
    monkeypatch.setattr(task.cohort, "LIMIT", 3)
    fresh, linked = "eligible", "already_linked"
    task.check_phase([fresh] * 3, "one", False)
    task.check_phase([linked, fresh, fresh], "one", True)
    task.check_phase([linked, fresh, fresh], "batch", False)
    task.check_phase([linked] * 3, "batch", True)
    for statuses in ([fresh] * 3, [fresh, linked, fresh], [linked] * 3, [linked, fresh]):
        with pytest.raises(ValueError):
            task.check_phase(statuses, "batch", False)


def test_only_exact_live_images_match(sample):
    _, before, projected, _ = sample
    assert task.live_status(before, before, projected) == "eligible"
    assert task.live_status(projected, before, projected) == "already_linked"
    with pytest.raises(ValueError, match="unexpected live bytes"):
        task.live_status(projected + b" ", before, projected)


def test_reversal_and_validation_cover_both_images(sample, monkeypatch):
    row, before, after, refs = sample
    calls = []
    monkeypatch.setattr(task, "read", lambda _: after)
    monkeypatch.setattr(task.post, "work_bytes", lambda *_: after)
    monkeypatch.setattr(task.q, "schema_ok", lambda record: True)
    monkeypatch.setattr(task.discovery, "validate_record",
                        lambda record, *a, **kw: calls.append(deepcopy(record)) or [])
    comparison, totals = task.compare([row], [(before, after)], refs)
    assert calls == [yaml.safe_load(before), yaml.safe_load(after)]
    assert totals == {"strict_gains": 1, "unchanged_siblings": 1, "examples": 2, "reversals": 1,
                      "coordinate_changes": 0, "qualification_changes": 0}
    assert task.table(comparison)[0]["recovered_sha256"] == task.digest(before)


@pytest.mark.parametrize("old,new", [(b"Unchanged", b"Changed"), (b"Unchanged", b"Unchanged # comment"),
                                    (b"sequence_version: 1", b"sequence_version: true")])
def test_reversal_rejects_sibling_byte_or_pin_drift(sample, monkeypatch, old, new):
    row, before, after, refs = sample
    changed = after.replace(old, new)
    assert changed != after
    row["projected_sha256"] = task.digest(changed)
    monkeypatch.setattr(task, "read", lambda _: changed)
    monkeypatch.setattr(task.post, "work_bytes", lambda *_: changed)
    monkeypatch.setattr(task.q, "schema_ok", lambda record: True)
    monkeypatch.setattr(task.discovery, "validate_record", lambda *a, **kw: [])
    with pytest.raises(ValueError):
        task.compare([row], [(before, changed)], refs)


@pytest.mark.parametrize("field", ["mtime_ns", "size", "inode"])
def test_repeat_rejects_rewrites_even_when_patch_identical(sample, field):
    row = dict(sample[0], status="already_linked")
    result = {"count": 0, "rows": []}
    stats = {row["record_path"]: {"mtime_ns": 100, "size": 11, "inode": 900}}
    task.verify_write([row], result, stats, stats, b"patch", b"patch", True)
    changed = deepcopy(stats)
    changed[row["record_path"]][field] += 1
    with pytest.raises(ValueError, match="linked file"):
        task.verify_write([row], result, stats, changed, b"patch", b"patch", True)
    with pytest.raises(ValueError, match="repeat changed"):
        task.verify_write([row], result, stats, stats, b"patch", b"drift", True)


def test_writer_receipt_requires_exact_observed_postimage(sample):
    row = sample[0]
    result = {"count": 1, "rows": [{"trait_id": row["trait_id"], "protein_id": row["protein_id"],
                                    "record_sha256": row["expected_sha256"]}]}
    task.verify_write([row], result, {}, {}, b"", b"change", False)
    result["rows"][0]["record_sha256"] = row["record_sha256"]
    with pytest.raises(ValueError, match="writer receipt"):
        task.verify_write([row], result, {}, {}, b"", b"change", False)


def test_scoped_logs_reject_missing_wrong_and_duplicated_counts():
    expected = {"files scanned": 1, "semantic findings": 0}
    valid = "files scanned: 1\nsemantic findings: 0\n"
    assert task.validation_counts(valid, expected) == expected
    for invalid in ("", valid + valid, valid.replace("0", "1"), valid.replace("1", "10")):
        with pytest.raises(ValueError, match="counter"):
            task.validation_counts(invalid, expected)



@pytest.mark.parametrize("failure,reason", [
    ("wrong-provider", "missing_or_ambiguous_DAT_membership"),
    ("wrong-key", "missing_or_ambiguous_DAT_membership"),
    ("duplicate", "missing_or_ambiguous_DAT_membership"),
    ("late-version", "historical_date"),
    ("wrong-axis", "profile_membership"),
    ("wrong-snapshot", "stored_classification"),
])
def test_membership_and_history_fail_closed(sample, monkeypatch, failure, reason):
    from datetime import date

    row, before, _, refs = sample
    trait, pid = task.pair(row)
    record = yaml.safe_load(before)
    example = record["canonical_examples"][1]
    fields = {"taxon_id": "Taxon:synthetic", "protein_label": "Sample", "taxon_label": "Model"}
    example.update(fields, fetched_at="2001-02-01")
    refs[pid].update(fields, reviewed=True)
    profile = {"name": "Sample", "length": 8, "reviewed": True, "taxon": "Taxon:synthetic",
               "taxon_label": "Model", "traits": [trait], "axes": {trait: "SEQUENCE"}}
    line = b"DR   Fixture; t1; Example.\n"
    stamp = date(2001, 1, 1)
    if failure == "wrong-provider":
        line = line.replace(b"Fixture", b"Other")
    if failure == "wrong-key":
        line = line.replace(b"t1;", b"t10;")
    if failure == "duplicate":
        line *= 2
    if failure == "late-version":
        stamp = date(2001, 3, 1)
    if failure == "wrong-axis":
        profile["axes"][trait] = "FUNCTION"
    if failure == "wrong-snapshot":
        example["family_classifications"].append("Fixture:extra")
    monkeypatch.setattr(task.q, "identity", lambda *_: ({}, stamp, set(), [trait]))
    source = refs, {}, {pid: (profile, 1, "synthetic")}, {pid: line}, {}
    value, problem = task.discovery.evidence(trait, pid, source, before, record, task.record_path(row),
                                             1, {}, {})
    assert value is None and problem == reason


@pytest.mark.parametrize("drift", [
    "none", "launcher", "test", "repeat", "inode", "patch", "record",
    "writer", "repeat_writer", "carrier", "extra_row", "bool_count", "bool_readback",
    "coordinates", "qualification", "bool_before", "metadata", "sibling", "planned_carrier",
    "repeat_bool_count", "metadata_list", "observed_list",
])
def test_approval_requires_unchanged_control_evidence(sample, monkeypatch, drift):
    row, before, installed, _ = sample
    path = task.record_path(row)
    args = SimpleNamespace(launcher_sha256="a" * 64, released_base="b" * 40,
                           accepted_control_sha256="c" * 64)
    other = "data/traits/sequence/test/other.yaml"
    rows = [row, {"record_path": other}]
    meta = {path: {"inode": 5, "size": len(installed), "mtime_ns": 234},
            other: {"inode": 6, "size": 32, "mtime_ns": 123}}
    patch = b"synthetic delta"
    test_sha = "e" * 64
    planned = {"rank": 1, "trait_id": row["trait_id"], "protein_id": row["protein_id"],
               "record_path": path, "pins": row["added_fields"], "status": "eligible",
               "record_sha256": row["record_sha256"], "expected_sha256": row["expected_sha256"]}
    if drift == "planned_carrier":
        planned["record_path"] = "data/traits/sequence/test/different.yaml"
    proof = {"scope": "one", "base": args.released_base, "launcher_sha256": args.launcher_sha256,
             "test_sha256": test_sha, "dry_run": True, "rows": [planned], "before": {"eligible": 1},
             "projected_new_strict": 1}
    applied = {"plan_sha256": task.digest(task.serialized(proof)), "metadata_after": meta,
               "metadata_before": deepcopy(meta), "writer": "plant_registry_link_apply.apply_eligible",
               "before": {"eligible": 1},
               "patch_sha256": task.digest(patch),
               "applied": {"count": 1, "rows": [{"record_sha256": row["expected_sha256"],
                            "trait_id": row["trait_id"], "protein_id": row["protein_id"]}]}}
    repeat = {**applied, "metadata_before": meta, "before": {"already_linked": 1},
              "applied": {"count": 0, "rows": []}}
    comparison = {"strict_gains": 1, "unchanged_siblings": 1, "reversals": 1, "examples": 2,
                  "qualification_changes": 0, "coordinate_changes": 0}
    if drift == "writer":
        applied["writer"] = "unexpected"
    if drift == "repeat_writer":
        repeat["writer"] = "unexpected"
    if drift == "carrier":
        applied["applied"]["rows"][0]["protein_id"] = "Synthetic:wrong"
    if drift == "extra_row":
        applied["applied"]["rows"] *= 2
    if drift == "bool_count":
        applied["applied"]["count"] = True
    if drift == "repeat_bool_count":
        repeat["applied"]["count"] = False
    if drift == "metadata_list":
        applied["metadata_after"] = list(meta)
    if drift == "observed_list":
        with pytest.raises(ValueError, match="writer metadata paths"):
            task.verify_receipt({**applied, "metadata_after": list(meta)}, proof, patch, b"", list(meta), False)
        return
    if drift == "bool_readback":
        comparison["strict_gains"] = True
    if drift == "coordinates":
        comparison["coordinate_changes"] = 1
    if drift == "qualification":
        comparison["qualification_changes"] = 1
    if drift == "bool_before":
        repeat["before"]["already_linked"] = True
    if drift == "metadata":
        applied["metadata_before"][path]["size"] = False
    if drift == "sibling":
        applied["metadata_before"][other]["inode"] += 1
    current = deepcopy(meta[path])
    if drift == "launcher":
        args.launcher_sha256 = "f" * 64
    if drift == "test":
        test_sha = "f" * 64
    if drift == "repeat":
        repeat["applied"]["count"] = 1
    if drift == "inode":
        current["inode"] += 1
    files = {"plan.json": task.serialized(proof), "apply.json": task.serialized(applied),
             "repeat.json": task.serialized(repeat), "readback.json": task.serialized(comparison),
             "identity.patch": patch}
    monkeypatch.setattr(task, "verify_manifest", lambda *_: files)
    monkeypatch.setattr(task, "metadata", lambda _: {path: current})
    monkeypatch.setattr(task, "git", lambda *_: b"wrong" if drift == "patch" else patch)
    monkeypatch.setattr(task, "read", lambda _: before if drift == "record" else installed)
    monkeypatch.setattr(task, "validators", lambda *_: None)
    if drift == "none":
        task.gate(Path("fixtures"), args, rows, test_sha)
    else:
        with pytest.raises(ValueError):
            task.gate(Path("fixtures"), args, rows, test_sha)
