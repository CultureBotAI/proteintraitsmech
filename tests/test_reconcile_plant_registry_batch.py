"""Exercise the #1569 indexed plant reconciliation report and rejection paths."""

from datetime import date
import hashlib
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import reconcile_plant_registry_batch as batch  # noqa: E402


@pytest.fixture
def carrier():
    trait = "InterPro:IPR037271"
    protein, path = batch.pilot.PILOTS[trait]
    record = yaml.safe_load(path.read_bytes())
    example = record["canonical_examples"][0]
    ref = example.copy()
    profile = {"traits": [trait], "length": example["sequence_length"], "taxon": example["taxon_id"],
               "taxon_label": example["taxon_label"], "name": example["protein_label"], "reviewed": True}
    source = SimpleNamespace(reference=ref, profile=profile, entry=SimpleNamespace(family_curies=[trait]),
                             version_date=date(2004, 6, 21), profile_row_sha256="a" * 64,
                             registry_row_sha256="b" * 64, dat_row_sha256="c" * 64, profile_line=3, registry_line=5)
    return trait, protein, path, record, source


def test_control_matches_original_receipt(carrier):
    trait, protein, path, record, src = carrier
    row = batch.assess(trait, protein, str(path), record, "sha", src, {protein: src.reference})
    original = batch.pilot.verify(record, path, "linked", src.reference, src.profile, src.entry, src.version_date)
    assert row["status"] == "already_linked"
    assert row["sequence_backed_before"] is True
    assert row["legacy_receipt"] == batch.pilot.legacy_receipt(
        src.reference, src.version_date, src.profile_row_sha256, src.registry_row_sha256, [original])


@pytest.mark.parametrize(("change", "reason"), [
    ({"features": [{"start": 1, "end": 4}]}, "no coordinate assertions"),
    ({"fetched_at": "1990-01-02"}, "source date"),
    ({"sequence_version": 5}, "incorrect pins"),
    ({"qualification_status": "UNREVIEWED"}, "unexpected status"),
])
def test_held_example_explains_reason(carrier, change, reason):
    trait, protein, path, record, src = carrier
    record["canonical_examples"][0].update(change)
    row = batch.assess(trait, protein, str(path), record, "sha", src, {protein: src.reference})
    assert row["status"] == "held" and reason in row["reason"]
    assert "pins" not in row


@pytest.mark.parametrize(("key", "bad"), [
    ("sequence_version", True), ("sequence_version", 1.0),
    ("reviewed", 1), ("sequence_length", 1.0),
])
def test_numeric_alias_is_neither_linked_nor_backed(carrier, key, bad):
    trait, protein, path, record, src = carrier
    example = record["canonical_examples"][0]
    example["sequence_version"] = src.reference["sequence_version"] = 1
    example[key] = float(example[key]) if key == "sequence_length" else bad
    assert example[key] == src.reference[key]  # Ordinary Python equality misses this type error.
    row = batch.assess(trait, protein, str(path), record, "sha", src, {protein: src.reference})
    assert row["status"] == "held" and not row["sequence_backed_before"]
    assert "pins" not in row


@pytest.mark.parametrize("location", ["example", "profile", "entry"])
@pytest.mark.parametrize("malformation", ["substring", "mapping", "mixed"])
def test_membership_requires_a_list_of_exact_identifiers(carrier, location, malformation):
    trait, protein, path, record, src = carrier
    bad = {"substring": trait + "0", "mapping": {trait: True}, "mixed": [trait, False]}[malformation]
    if location == "example":
        record["canonical_examples"][0]["family_classifications"] = bad
    elif location == "profile":
        src.profile["traits"] = bad
    else:
        src.entry.family_curies = bad
    row = batch.assess(trait, protein, str(path), record, "sha", src, {protein: src.reference})
    assert row["status"] == "held" and "membership missing" in row["reason"]
    assert "pins" not in row


@pytest.mark.parametrize(("sibling_mode", "new_traits"), [
    ("accession_only", 1), ("inline", 0), ("pinned", 0), ("mismatched_pin", 1),
])
def test_one_source_index_covers_other_canonical_examples(carrier, tmp_path, monkeypatch, sibling_mode, new_traits):
    trait, protein, path, record, src = carrier
    for field in batch.PINS:
        record["canonical_examples"][0].pop(field)
    sibling = "UniProtKB:P10795"
    second_ref = dict(src.reference, protein_id=sibling)
    second = {"protein_id": sibling}
    if sibling_mode in ("pinned", "mismatched_pin"):
        second.update({key: second_ref[key] for key in (*batch.PINS, "sequence_length")})
        if sibling_mode == "mismatched_pin":
            second["sequence_sha256"] = "3" * 64
    elif sibling_mode == "inline":
        second.update(sequence="MDD", sequence_sha256=hashlib.sha256(b"MDD").hexdigest())
    record["canonical_examples"].append(second)
    selected_path = tmp_path / path.name
    selected_path.write_text(yaml.safe_dump(record))
    calls = []

    def loader(targets, profiles, dat, registry, *, other_registry_ids):
        calls.append((targets, other_registry_ids))
        return {protein: src}, {protein: src.reference, sibling: second_ref}

    monkeypatch.setattr(batch, "load_sources", loader)
    monkeypatch.setattr(batch.pilot, "ROOT", tmp_path)
    result = batch.assess_rows([(trait, protein, selected_path)], "profiles", "dat")
    assert calls == [({protein}, {protein, sibling})]
    assert result["rows"][0]["status"] == "eligible"
    assert result["summary"]["newly_sequence_backed_traits_if_linked"] == new_traits
    assert "sequence_version" not in yaml.safe_load(selected_path.read_bytes())["canonical_examples"][0]


def test_unverified_source_is_a_hold(carrier):
    trait, protein, path, record, src = carrier
    row = batch.assess(trait, protein, str(path), record, "sha", "original profile missing", {})
    assert row["status"] == "held" and row["reason"] == "original profile missing"


@pytest.mark.parametrize(("contents", "reason"), [
    ("canonical_examples: [", "invalid YAML"),
    ("[one, two]", "trait record must be a mapping"),
    ("canonical_examples: not-a-list", "canonical_examples must be a list"),
    ("canonical_examples: [{protein_id: P1}, false]", "canonical_examples[1] must be a mapping"),
    ("canonical_examples: [{protein_id: P1}, {}]", "canonical_examples[1] requires"),
    ("canonical_examples: [{protein_id: []}]", "canonical_examples[0] requires"),
])
def test_malformed_record_does_not_block_valid_neighbor(carrier, monkeypatch, tmp_path, contents, reason):
    trait, protein, path, record, src = carrier
    for key in batch.PINS:
        record["canonical_examples"][0].pop(key)
    healthy = tmp_path / path.name
    healthy.write_text(yaml.safe_dump(record))
    bad_trait = "InterPro:IPR036099"
    bad_protein, bad_path = batch.pilot.PILOTS[bad_trait]
    bad = tmp_path / bad_path.name
    bad.write_text(contents)

    def loader(targets, profiles, dat, registry, *, other_registry_ids):
        assert other_registry_ids == {protein}
        return {protein: src, bad_protein: "unavailable"}, {protein: src.reference}

    monkeypatch.setattr(batch.pilot, "ROOT", tmp_path)
    monkeypatch.setattr(batch, "load_sources", loader)
    report = batch.assess_rows([(bad_trait, bad_protein, bad), (trait, protein, healthy)], "profiles", "dat")
    held, eligible = report["rows"]
    assert held["status"] == "held" and reason in held["reason"]
    assert held["record_sha256"] == hashlib.sha256(contents.encode()).hexdigest()
    assert held["record_path"] == bad.name and held["protein_id"] == bad_protein
    assert "pins" not in held
    assert eligible["status"] == "eligible" and eligible["trait_id"] == trait
    assert report["summary"]["held"] == report["summary"]["newly_sequence_backed_traits_if_linked"] == 1


def test_incomplete_checkout_aborts_before_reporting_eligibility(carrier, tmp_path):
    trait, protein, path, _, _ = carrier
    with pytest.raises(FileNotFoundError):
        batch.assess_rows([(trait, protein, tmp_path / path.name)], "profiles", "dat")


def test_only_pinned_cohort_members_can_be_selected(tmp_path, monkeypatch):
    rows = batch.select_rows(None, False, None)
    assert rows and batch.select_rows(None, False, rows[0][0]) == [r for r in rows if r[0] == rows[0][0]]
    with pytest.raises(ValueError, match="no selected plants"):
        batch.select_rows(None, False, "InterPro:IPR000000")
    name, _ = batch.COHORTS[batch.DEFAULT_COHORT]
    altered = tmp_path / "data/methods" / name
    altered.parent.mkdir(parents=True)
    altered.write_bytes((batch.pilot.ROOT / "data/methods" / name).read_bytes() + b"\n")
    monkeypatch.setattr(batch.pilot, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="checksum"):
        batch.select_rows(None, False, None)


@pytest.mark.parametrize("cohort", batch.COHORTS)
def test_cli_reports_selected_manifest(cohort, monkeypatch, capsys):
    import json

    rows = batch.select_rows(None, False, None, cohort)
    trait, protein, _ = rows[0]
    argv = ["reconcile", "--profiles", "profiles", "--dat-gz", "dat", "--cohort", "--trait", trait]
    if cohort != batch.DEFAULT_COHORT:
        argv += ["--cohort-name", cohort]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(batch, "load_sources", lambda *args, **kwargs: ({protein: "mock source hold"}, {}))
    batch.main()
    report = json.loads(capsys.readouterr().out)
    name, digest = batch.COHORTS[cohort]
    assert report["cohort_sha256"] == digest == hashlib.sha256((batch.pilot.ROOT / "data/methods" / name).read_bytes()).hexdigest()
    assert [row["trait_id"] for row in report["rows"]] == [trait]


@pytest.mark.parametrize(("second", "error"), [
    (("InterPro:IPR000001", "UniProtKB:P56775", "data/traits/sequence/family/b.yaml"), "duplicate trait"),
    (("InterPro:IPR000002", "UniProtKB:P56775", "data/traits/sequence/family/a.yaml"), "duplicate trait"),
    (("InterPro:IPR000002", "UniProtKB:P56775-2", "data/traits/sequence/family/b.yaml"), "canonical protein"),
    (("InterPro:IPR000002", "UniProtKB:P56775", "data/traits/sequence/../other/b.yaml"), "invalid record path"),
])
def test_named_manifest_rejects_invalid_rows_before_filter(second, error, tmp_path, monkeypatch):
    path = tmp_path / "data/methods/cohort.tsv"
    path.parent.mkdir(parents=True)
    path.write_text("trait_id\tprotein_id\trecord_path\n"
                    "InterPro:IPR000001\tUniProtKB:P56775\tdata/traits/sequence/family/a.yaml\n"
                    + "\t".join(second) + "\n")
    monkeypatch.setattr(batch.pilot, "ROOT", tmp_path)
    monkeypatch.setitem(batch.COHORTS, "plant-carbon", (path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
    with pytest.raises(ValueError, match=error):
        batch.select_rows(None, False, "InterPro:IPR000001", "plant-carbon")


def test_named_cohort_cannot_be_combined_with_controls(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["reconcile", "--profiles", "p", "--dat-gz", "d", "--controls",
                                     "--cohort-name", "plant-carbon"])
    with pytest.raises(SystemExit) as error:
        batch.main()
    assert error.value.code == 2
    assert "--cohort-name requires --cohort" in capsys.readouterr().err


@pytest.mark.parametrize("case", ["omitted_name", "wrong_name", "mixed", "duplicate", "controls"])
def test_reconcile_rejects_mislabeled_manifest_receipts(case):
    old = batch.select_rows(None, False, None)[:1]
    new = batch.select_rows(None, False, None, "plant-carbon")[:1]
    selected, args = {
        "omitted_name": (new, ["cohort"]),
        "wrong_name": (old, ["cohort", "plant-carbon"]),
        "mixed": (old + new, ["cohort", "plant-carbon"]),
        "duplicate": (new + new, ["cohort", "plant-carbon"]),
        "controls": (new, ["controls"]),
    }[case]
    with pytest.raises(ValueError, match="unique members"):
        batch.reconcile(selected, None, None, *args)
