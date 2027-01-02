"""Historical TIGRFAMs migration scope and text preservation (#1445)."""

from pathlib import Path
import os
import sys
import hashlib

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import repair_tigrfams_attribution as repair  # noqa: E402
import backfill_source_definitions as backfill
import backfill_source_citations as citations
import enrich_ncbifam_definitions as enrichment
import record_io
from ground_uniprot_examples import GroundingError, _install_promotion_transaction


def test_only_two_metadata_fields_change():
    before = (
        "identifier: NCBIfam:TIGR01060\n"
        "definition: |\n  Preserved text with license: US Government public domain\n"
        "canonical_examples:\n  - protein_id: UniProtKB:P09104\n"
        "license: US Government public domain\n# Keep the original comment\n"
    )
    after = repair.corrected(before)
    old, new = yaml.safe_load(before), yaml.safe_load(after)
    assert new.pop("source_attribution") == repair.TIGRFAMS_ATTRIBUTION
    assert new.pop("license") == repair.TIGRFAMS_LICENSE
    old.pop("license")
    assert new == old
    assert after.replace(repair.NEW_LICENSE + "\n" + repair.CREDIT,
                         repair.OLD_LICENSE) == before
    assert repair.corrected(after) == after


@pytest.mark.parametrize("label", [
    "license: CC-BY-4.0",
    repair.OLD_LICENSE + "\n" + repair.OLD_LICENSE,
    repair.OLD_LICENSE + "\nsource_attribution: Existing curatorial credit",
])
def test_refuses_ambiguous_or_curated_terms(label):
    with pytest.raises(ValueError, match="Inspect"):
        repair.corrected(label + "\n")


def test_inventory_requires_matching_primary_ids_and_complete_coverage(tmp_path):
    records = tmp_path / "function/protein_family/ncbifam"
    records.mkdir(parents=True)
    control = records / "renamed.yaml"
    control.write_text("identifier: NCBIfam:TIGR01060\n")
    (records / "related-tigr01060.yaml").write_text(
        "identifier: NCBIfam:NF123456\nxrefs:\n  - NCBIfam:TIGR01060\n")
    (records / "later-model.yaml").write_text("identifier: NCBIfam:TIGR99999\n")
    assert repair.inventory(tmp_path, {"TIGR01060"}) == {"TIGR01060": control}
    with pytest.raises(ValueError, match="Missing"):
        repair.inventory(tmp_path, {"TIGR01060", "TIGR01061"})
    (records / "copy.yaml").write_text(control.read_text())
    with pytest.raises(ValueError, match="Duplicate"):
        repair.inventory(tmp_path, {"TIGR01060"})


def test_rejects_changed_original_table(tmp_path: Path):
    table = tmp_path / "hmm_PGAP.tsv"
    table.write_text("#ncbi_accession\tsource\nTIGR01060.2\tJCVI\n")
    with pytest.raises(ValueError, match="SHA-256"):
        repair.historical_accessions(table)


def test_pfam_repair_is_specific_to_the_original_member(tmp_path, monkeypatch):
    table = tmp_path / "pgap.tsv"
    table.write_text(
        "#ncbi_accession\tsource\tsource_identifier\n"
        "NF023289.7\tEBI-EMBL\tPF11861.14\n"
        "NF000008.1\tNCBIFAM\t\n"
        "TIGR01060.2\tJCVI\tTIGR01060\n"
    )
    monkeypatch.setattr(repair, "SNAPSHOT_SHA256", hashlib.sha256(table.read_bytes()).hexdigest())
    members = repair.historical_pfam_terms(table)
    assert members.keys() == {"NF023289"}
    label, credit = members["NF023289"]
    assert label == "license: CC0-1.0" and "Pfam PF11861 " in credit
    before = "identifier: NCBIfam:NF023289\n" + repair.OLD_LICENSE + "\n"
    after = repair.corrected(before, label, credit)
    assert repair.corrected(after, label, credit) == after
    for conflict in (after.replace("PF11861", "PF00001"), before + "source_attribution: curator\n"):
        with pytest.raises(ValueError, match="Inspect"):
            repair.corrected(conflict, label, credit)
    uncredited = before.replace(repair.OLD_LICENSE, label)
    assert repair.corrected(uncredited, label, credit) == after
    for extra in ("source_attribution: curator\n", '"source_attribution": curator\n',
                  f'"license": {repair.TIGRFAMS_LICENSE}\n', "<<: {source_attribution: curator}\n"):
        with pytest.raises(ValueError, match="Inspect"):
            repair.corrected(uncredited + extra, label, credit)
    with pytest.raises(ValueError, match="Inspect"):
        repair.corrected(before.replace(repair.OLD_LICENSE, repair.NEW_LICENSE))


def test_later_curator_edit_survives_aborted_receipt_transaction(tmp_path, monkeypatch):
    directory = tmp_path / "ncbifam"
    directory.mkdir()
    first, later = (directory / name for name in ("a.yaml", "b.yaml"))
    for path in (first, later):
        path.write_bytes(b"original\n")
    receipt = tmp_path / "coverage.json"
    receipt.write_text("old receipt\n")

    def validate(candidate):
        if candidate.name.startswith(".b.yaml."):
            later.write_bytes(b"curator edit\n")
        return []

    monkeypatch.setattr(record_io, "_strict_validation_errors", validate)
    with record_io.ncbifam_writer_lock(directory), pytest.raises(GroundingError, match="changed after preflight"):
        _install_promotion_transaction(
            [(receipt, "new receipt\n")], {first: "corrected\n", later: "corrected\n"},
            expected_traits={first: b"original\n", later: b"original\n"},
        )
    assert later.read_bytes() == b"curator edit\n"
    assert first.read_bytes() == b"original\n"
    assert receipt.read_text() == "old receipt\n"


def test_normal_ncbifam_reseed_holds_directory_lock_while_merging(tmp_path, monkeypatch):
    import fcntl
    import os

    directory = tmp_path / "ncbifam"
    directory.mkdir()
    target = directory / "example.yaml"
    target.write_text("old\n")

    def check_lock(old, fresh, *, owned_sources):
        assert owned_sources is None
        descriptor = os.open(directory, os.O_RDONLY)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)
        return fresh

    monkeypatch.setattr(record_io, "merge_on_reseed", check_lock)
    record_io.write_record(target, "new\n")
    assert target.read_text() == "new\n"


def test_ncbifam_backfill_cannot_reinstall_terms_from_a_stale_read(tmp_path, monkeypatch):
    directory = tmp_path / "ncbifam"
    directory.mkdir()
    path = directory / "member.yaml"
    old = "identifier: NCBIfam:TIGR02156\nlabel: old label\n" + repair.OLD_LICENSE + "\n"
    path.write_text(old)
    monkeypatch.setattr(backfill, "TRAITS", tmp_path)
    monkeypatch.setattr(backfill, "load_ncbifam", lambda: {"TIGR02156": ("fresh label", "", "")})
    monkeypatch.setattr(sys, "argv", ["backfill", "--source", "ncbifam", "--apply"])

    def finish_migration(candidate):
        path.write_text(repair.corrected(old))
        return []

    monkeypatch.setattr(record_io, "_strict_validation_errors", finish_migration)
    with pytest.raises(record_io.RecordChangedError, match="changed after preflight"):
        backfill.main()
    assert path.read_text() == repair.corrected(old)
    with pytest.raises(record_io.RecordChangedError, match="requires a checked preimage"):
        record_io.write_validated_record(path, old)
    assert path.read_text() == repair.corrected(old)


def test_record_only_batch_rolls_back_if_a_later_validation_fails(tmp_path, monkeypatch):
    directory = tmp_path / "data/traits/function/protein_family/ncbifam"
    directory.mkdir(parents=True)
    (tmp_path / "data/cross_mech").mkdir()
    (tmp_path / "data/cross_mech/coverage.json").write_text("{}")
    members = {"TIGR00001", "TIGR00002"}
    originals = {}
    for accession in sorted(members):
        path = directory / f"{accession}.yaml"
        originals[path] = f"identifier: NCBIfam:{accession}\n{repair.OLD_LICENSE}\n"
        path.write_text(originals[path])
    monkeypatch.setattr(repair, "ROOT", tmp_path)
    monkeypatch.setattr(repair, "historical_accessions", lambda table: members)
    monkeypatch.setattr(repair, "plan_receipts", lambda root, records: ({}, 0, 0))
    monkeypatch.setattr(sys, "argv", ["repair", "--apply"])

    def validate(candidate):
        return [{"message": "later validation failed"}] if "TIGR00002" in candidate.name else []

    monkeypatch.setattr(record_io, "_strict_validation_errors", validate)
    with pytest.raises(SystemExit) as stopped:
        repair.main()
    assert stopped.value.code == 1
    assert {path: path.read_text() for path in originals} == originals


@pytest.fixture
def citation_member(tmp_path, monkeypatch):
    subdir = "function/protein_family/ncbifam"
    directory = tmp_path / subdir
    directory.mkdir(parents=True)
    path = directory / "member.yaml"
    path.write_text("identifier: NCBIfam:TIGR00351\nlabel: member\ntrait_axis: FUNCTION\n"
                    + repair.OLD_LICENSE + "\n")
    monkeypatch.setattr(citations, "TRAITS", tmp_path)
    monkeypatch.setattr(citations, "SOURCES", {
        "ncbifam": ([subdir], lambda: {"NCBIfam:TIGR00351": ["12345678"]})
    })
    monkeypatch.setattr(citations, "resolve_dois", lambda _pmids: {})
    monkeypatch.setattr(sys, "argv", ["backfill", "--sources", "ncbifam", "--apply"])
    return path


def test_ncbifam_citation_job_preserves_a_newer_attribution(citation_member, monkeypatch):
    path = citation_member
    old = path.read_text()
    build_evidence = citations.evidence_block

    def finish_migration(*args):
        path.write_text(repair.corrected(old))
        return build_evidence(*args)

    monkeypatch.setattr(citations, "evidence_block", finish_migration)
    monkeypatch.setattr(record_io, "_strict_validation_errors", lambda candidate: [])
    with pytest.raises(record_io.RecordChangedError, match="changed after preflight"):
        citations.main()
    assert path.read_text() == repair.corrected(old)
    monkeypatch.setattr(citations, "evidence_block", build_evidence)
    assert citations.main() == 0
    assert "PMID:12345678" in path.read_text()
    assert repair.CREDIT in path.read_text()


@pytest.mark.parametrize("newline", [b"\n", b"\r", b"\r\n"])
@pytest.mark.parametrize("existing_evidence", [False, True])
def test_checked_citations_preserve_existing_evidence(citation_member, newline, existing_evidence):
    path = citation_member
    original = path.read_bytes()
    if existing_evidence:
        original += b"evidence:\n- reference: PMID:87654321\n"
    original = original.replace(b"\n", newline)
    path.write_bytes(original)
    assert citations.main() == 0
    evidence = yaml.safe_load(path.read_bytes())["evidence"]
    if existing_evidence:
        assert path.read_bytes() == original
        assert evidence == [{"reference": "PMID:87654321"}]
    else:
        assert [item["reference"] for item in evidence] == ["PMID:12345678"]
        assert b"\r" not in path.read_bytes()


def test_checked_citations_follow_the_original_link(citation_member, tmp_path):
    target = tmp_path / "backing.yaml"
    citation_member.rename(target)
    citation_member.symlink_to(target)
    assert citations.main() == 0
    assert citation_member.is_symlink()
    assert yaml.safe_load(target.read_bytes())["evidence"][0]["reference"] == "PMID:12345678"


def test_checked_citations_reject_a_retargeted_link_with_identical_bytes(citation_member, tmp_path, monkeypatch):
    original = citation_member.read_bytes()
    first, second = tmp_path / "first.yaml", tmp_path / "second.yaml"
    citation_member.rename(first)
    second.write_bytes(original)
    citation_member.symlink_to(first)

    def retarget(_candidate):
        citation_member.unlink()
        citation_member.symlink_to(second)
        return []

    monkeypatch.setattr(record_io, "_strict_validation_errors", retarget)
    with pytest.raises(record_io.RecordChangedError, match="changed after preflight"):
        citations.main()
    assert citation_member.resolve() == second
    assert first.read_bytes() == second.read_bytes() == original


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write read-only records")
def test_checked_citations_require_write_permission_on_the_file(citation_member):
    original = citation_member.read_bytes()
    citation_member.chmod(0o444)
    with pytest.raises(PermissionError):
        citations.main()
    assert citation_member.read_bytes() == original
    assert citation_member.stat().st_mode & 0o777 == 0o444


@pytest.mark.parametrize("newline", [b"\r", b"\r\n"])
def test_definition_editors_parse_normalized_lines_and_match_raw_preimages(tmp_path, monkeypatch, newline):
    directory = tmp_path / "function/protein_family/ncbifam"
    directory.mkdir(parents=True)
    path = directory / "member.yaml"
    text = ("identifier: NCBIfam:TIGR02156\nlabel: old label\ntrait_axis: FUNCTION\n"
            "definition: >-\n  Old definition.\ndefinition_source: NCBIfam\n" + repair.OLD_LICENSE + "\n")
    original = text.encode().replace(b"\n", newline)
    path.write_bytes(original)
    monkeypatch.setattr(backfill, "TRAITS", tmp_path)
    monkeypatch.setattr(backfill, "load_ncbifam", lambda: {"TIGR02156": ("fresh label", "", "")})
    monkeypatch.setattr(sys, "argv", ["backfill", "--source", "ncbifam", "--apply"])
    assert backfill.main() == 0
    assert yaml.safe_load(path.read_text())["label"] == "fresh label"
    path.write_bytes(original)
    monkeypatch.setattr(enrichment, "TRAITS", tmp_path)
    for name in ("TSV", "GO_OBO", "EC_DAT"):
        monkeypatch.setattr(enrichment, name, path)
    monkeypatch.setattr(enrichment, "load_meta", lambda: {"TIGR02156": {}})
    monkeypatch.setattr(enrichment, "load_go_names", dict)
    monkeypatch.setattr(enrichment, "load_ec_names", dict)
    monkeypatch.setattr(enrichment, "compose", lambda *_: "New definition.")
    monkeypatch.setattr(sys, "argv", ["enrich", "--apply"])
    assert enrichment.main() == 0
    assert yaml.safe_load(path.read_text())["definition"] == "New definition."
