"""PTM M5 #1987, 2026-12-30. Synthetic metadata, exclusion and receipt checks.

Run with offline Python -B and pytest. All lookups use invented in-memory
rows or private pytest fixtures. No repository history or archive is needed.
"""
from collections import Counter
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import m5_pfam_reference_metadata_1987 as task  # noqa: E402

A, B, C, D = ("UniProtKB:MOCK" + str(i) for i in range(4))
TAXA = {"NCBITaxon:1": "plants", "NCBITaxon:2": "animals"}


def line(pid, taxon):
    return "\t".join([pid, pid, f"NCBITaxon:{taxon}", "sp", "1", "0", "8", "a" * 64,
                      "uniprot_sprot.fasta.gz", ""]).encode() + b"\n"


def test_membership_only():
    pool = {key: {"proteins": leads} for key, leads in [
        ("covered", [A, C]), ("one", [A, C]), ("multiple", [A, B]), ("zero", [C, D]),
        ("held", [B, D]), ("single", [A]), ("two", [A, D])]}
    ledger = b"".join(line(pid, i) for i, pid in enumerate((A, B, C, D), 1))
    scope, lines, counts, outside, gross = task.membership(pool, {"covered"}, {"held"}, ledger, TAXA)
    assert list(scope) == ["one", "two"] and set(lines) == {A, C, D}
    assert gross == dict(profiles=3, lead_pairs=6, distinct_proteins=4, reference_pairs=3)
    assert counts == Counter({A: 2, C: 1, D: 1}) and outside == {A, B, C, D}
    for broken in (ledger + line(A, 1), line(B, 2)):
        with pytest.raises(ValueError):
            task.membership(pool, set(), set(), broken, TAXA)


@pytest.fixture
def fixture(monkeypatch):
    records, pool, opened = {}, {}, []
    for key, leads in (("PF99998", [A, C]), ("PF99999", [B, C])):
        path = "data/traits/sequence/family/pfam/mock-" + key.lower() + ".yaml"
        record = dict(identifier="Pfam:" + key, label="Fixture", definition_source="Pfam",
                      license="Fixture", trait_axis="SEQUENCE", trait_category="SEQ_FAMILY",
                      synonyms=[dict(synonym_text="Mock", synonym_type="EXACT_SYNONYM")])
        records[path] = yaml.safe_dump(record).encode()
        pool[key] = dict(path=path, proteins=leads, model=key + ".1", label="Fixture", name="Mock",
                         names=["Mock"], sha256=task.sha(records[path]))

    def blob(path, revision):
        assert revision in {task.BASE, task.old.BASE}
        opened.append(path)
        return records[path]

    monkeypatch.setattr(task.old, "blob", blob)
    lines = {pid: (i, line(pid, i)) for i, pid in enumerate((A, B, C), 1)}
    context = lines, TAXA, Counter([A, B, C, C]), {"prior": {A}}
    return SimpleNamespace(pool=pool, context=context, opened=opened, records=records)


def test_control_and_balance(fixture):
    args = ("plan", fixture.pool, fixture.context)
    first = task.receipt(*args)
    saved = task.encoded(first)
    assert first["evaluated"] == 1 and len(set(fixture.opened)) == 1
    assert task.encoded(task.receipt(*args)) == saved
    assert first["rows"][0]["reference_overlap"] == ["prior"]
    assert first["rows"][0]["metadata_gaps"] == []
    with pytest.raises(ValueError, match="control"):
        task.receipt(*args, saved + b" ")
    assert len(set(fixture.opened)) == 1
    full = task.receipt(*args, saved)
    assert full["rows"][:1] == first["rows"] and [r["rank"] for r in full["rows"]] == [1, 2]
    assert task.encoded(task.receipt(*args, saved)) == task.encoded(full)
    totals = full["result"]["total"]
    assert totals["profiles"] == totals["shared_lead_profiles"] == totals["empty"] == totals["deferred"] == 2
    assert totals["distinct_leads"] == 3 and totals["lead_pairs"] == 4
    assert [full["result"]["groups"][g]["profiles"] for g in task.GROUPS] == [1, 1, 0]


@pytest.mark.parametrize("issue", ["version_metadata", "archive_mapping", "record_provenance", "ledger_metadata"])
def test_gaps_stay_deferred(fixture, issue):
    row = next(iter(fixture.pool.values()))
    if issue == "version_metadata":
        row["model"] = "unversioned"
    elif issue == "archive_mapping":
        row["name"] = "Different"
    elif issue == "record_provenance":
        data = yaml.safe_load(fixture.records[row["path"]])
        data.pop("license")
        fixture.records[row["path"]] = yaml.safe_dump(data).encode()
        row["sha256"] = task.sha(fixture.records[row["path"]])
    else:
        fixture.context[0][A] = (1, line(A, 1).replace(b"\tsp\t", b"\ttr\t"))
    result = task.receipt("plan", fixture.pool, fixture.context)["rows"][0]
    assert result["metadata_gaps"] == [issue] and result["disposition"] == "deferred"


@pytest.mark.parametrize("change", ["examples", "duplicate", "path", "digest", "reference"])
def test_reject_drift(fixture, change):
    row = next(iter(fixture.pool.values()))
    if change == "examples":
        fixture.records[row["path"]] += b"canonical_examples: [{}]\n"
        row["sha256"] = task.sha(fixture.records[row["path"]])
    elif change == "duplicate":
        row["proteins"].append(C)
    elif change == "path":
        row["path"] = "../unapproved.yaml"
    elif change == "digest":
        row["sha256"] = "bad"
    else:
        fixture.context[0][C] = (3, line(C, 2))
    with pytest.raises(ValueError):
        task.receipt("plan", fixture.pool, fixture.context)
    assert len(set(fixture.opened)) <= 1


def test_frozen_release(fixture, tmp_path, monkeypatch):
    lane = tmp_path.resolve() / "inventory"
    lane.mkdir()
    lead = lane.parent / "lead"
    lead.mkdir()
    monkeypatch.setattr(task, "LANE", lane)
    monkeypatch.setattr(task, "guard", lambda: {})
    monkeypatch.setattr(task, "prepare", lambda _: ({"code": {}}, fixture.pool, fixture.context))

    def save(path, raw):
        path.write_bytes(raw)
        return task.sha(raw)

    args = SimpleNamespace(stage="plan", archive=None, plan_sha256=None, control_sha256=None, release_sha256=None)
    args.plan_sha256 = save(lane / "plan.json", task.encoded(task.run(args)))
    args.stage = "control"
    control = task.encoded(task.run(args))
    args.control_sha256 = save(lane / "control.json", control)
    save(lane / "repeat.json", control)
    args.stage = "full"
    note = lead / "inventory-control.md"
    for status in ("No PASS", "HOLD", "PASS"):
        pins = args.plan_sha256 if status == "PASS" else args.plan_sha256 + args.control_sha256
        args.release_sha256 = save(note, (status + "\n" + pins).encode())
        with pytest.raises(ValueError):
            task.run(args)
    approval = f"PASS inventory {args.plan_sha256} {args.control_sha256}\n".encode()
    for wrong in (b"", approval * 2, b"HOLD\n" + approval, approval + b"REVOKED\n",
                  approval.replace(b"inventory", b"pfam"),
                  approval.replace(args.plan_sha256.encode(), b"a" * 64),
                  approval.replace(args.control_sha256.encode(), b"b" * 64)):
        args.release_sha256 = save(note, wrong)
        with pytest.raises(ValueError, match="lead decision"):
            task.run(args)
    args.release_sha256 = save(note, approval)
    save(lane / "repeat.json", control + b" ")
    with pytest.raises(ValueError):
        task.run(args)
    assert len(set(fixture.opened)) == 1
    save(lane / "repeat.json", control)
    assert task.run(args)["evaluated"] == 2
