"""Verify that the PGAP seeder publishes the terms of each member collection (#1445)."""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import seed_ncbifam as seeder


@pytest.fixture
def seed_table(tmp_path, monkeypatch):
    source = tmp_path / "hmm_PGAP.tsv"
    output = tmp_path / "traits"
    monkeypatch.setattr(seeder, "RAW", source)
    monkeypatch.setattr(seeder, "OUT_DIR", output)
    monkeypatch.setattr(seeder, "load_go_names", dict)
    monkeypatch.setattr(seeder, "load_ec_names", dict)

    def run(rows, *args):
        header = "#ncbi_accession\tsource_identifier\tsource\tlabel\tfamily_type\n"
        source.write_text(header + "".join("\t".join(row) + "\n" for row in rows))
        monkeypatch.setattr(sys, "argv", ["seed_ncbifam.py", *args])
        return seeder.main()

    return output, run


def test_pgaps_member_terms_survive_a_forced_reseed(seed_table):
    output, run = seed_table
    rows = [
        ("TIGR01060.2", "TIGR01060", "JCVI", "enolase", "equivalog"),
        ("NF000008.1", "", "NCBIFAM", "example", "equivalog"),
        ("NF100000.1", "PRK00001", "NCBI Protein Cluster (PRK)", "cluster", "equivalog"),
        ("NF100001.1", "PF00001.2", "EBI-EMBL", "family", "domain"),
    ]
    assert run(rows) == 0
    assert not output.exists()
    assert run(rows, "--apply") == 0
    paths = {yaml.safe_load(path.read_text())["identifier"]: path for path in output.rglob("*.yaml")}
    tigr = paths["NCBIfam:TIGR01060"]
    # Simulate a historical record carrying the blanket label and later curation.
    prior = tigr.read_text().split("license:", 1)[0]
    tigr.write_text(prior + "license: US Government public domain\ncreated_by: curator\n")
    assert run(rows, "--apply", "--force") == 0
    records = {key: yaml.safe_load(path.read_text()) for key, path in paths.items()}
    tigr_record = records["NCBIfam:TIGR01060"]
    assert tigr_record["created_by"] == "curator"
    assert tigr_record["license"] == "CC-BY-SA-4.0"
    for attribution in ("J. Craig Venter Institute", "NCBI", "adapted",
                        "https://creativecommons.org/licenses/by-sa/4.0/"):
        assert attribution in tigr_record["source_attribution"]
    assert records["NCBIfam:NF100001"]["license"] == "CC0-1.0"
    for key in ("NCBIfam:NF000008", "NCBIfam:NF100000"):
        assert records[key]["license"] == "US Government public domain"
    for key in ("NCBIfam:NF000008", "NCBIfam:NF100000", "NCBIfam:NF100001"):
        assert "source_attribution" not in records[key]
    after = tigr.read_bytes()
    assert run(rows, "--apply", "--force") == 0
    assert tigr.read_bytes() == after


def test_tigr_accession_or_jcvi_designation_identifies_member():
    assert seeder.is_tigrfams_member("TIGR01060.2")
    assert seeder.is_tigrfams_member("NF000001", "JCVI")
    assert not seeder.is_tigrfams_member("NF000001")
    assert not seeder.is_tigrfams_member("TIGR01060-spurious")


@pytest.mark.parametrize(("accession", "source_id", "contributor"), [
    ("NF000009.1", "", "unknown contributor"),
    ("NF000009.1", "other", "EBI-EMBL"),
    ("TIGR01060.2", "PF00001.1", "EBI-EMBL"),
])
def test_unreviewed_or_conflicting_terms_block_writes(seed_table, accession, source_id, contributor):
    output, run = seed_table
    rows = [
        ("NF000008.1", "", "NCBIFAM", "known family", "domain"),
        (accession, source_id, contributor, "other family", "domain"),
    ]
    assert run(rows, "--apply") == 2
    assert not output.exists()


@pytest.mark.parametrize(("contributor", "source_id", "label", "force"), [
    ("NCBIFAM", "", "enolase", True),
    ("EBI-EMBL", "PF00001.1", "renamed family", True),
    ("EBI-EMBL", "PF00001.1", "renamed family", False),
])
def test_changed_contributor_blocks_the_entire_reseed(seed_table, contributor, source_id, label, force, capsys):
    output, run = seed_table
    assert run([("NF012345.1", "", "JCVI", "enolase", "domain")], "--apply") == 0
    record = next(output.rglob("*.yaml"))
    before = record.read_bytes()
    rows = [
        ("NF000008.1", "", "NCBIFAM", "new family", "equivalog"),
        ("NF012345.2", source_id, contributor, label, "domain"),
    ]
    flag = ["--force"] if force else []
    for args in [[], ["--apply"]]:
        assert run(rows, *flag, *args) == 2
        error = capsys.readouterr().err
        assert "NF012345" in error and "resolve manually" in error
        assert list(output.rglob("*.yaml")) == [record]
        assert record.read_bytes() == before


def test_existing_path_without_force_skips_the_credit_check(seed_table, monkeypatch):
    output, run = seed_table
    assert run([("NF012345.1", "", "JCVI", "enolase", "domain")], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    before = path.read_bytes()
    monkeypatch.setattr(seeder, "existing_records", lambda: pytest.fail("should skip"))
    assert run([("NF012345.2", "", "NCBIFAM", "enolase", "domain")], "--apply") == 0
    assert path.read_bytes() == before


def test_forced_reseed_requires_review_before_replacing_curator_credit(seed_table):
    output, run = seed_table
    rows = [("NF012345.1", "", "JCVI", "enolase", "domain")]
    assert run(rows, "--apply") == 0
    path = next(output.rglob("*.yaml"))
    record = yaml.safe_load(path.read_text())
    record["source_attribution"] = "Additional source and curator credit."
    path.write_text(yaml.safe_dump(record))
    before = path.read_bytes()
    assert run(rows, "--apply", "--force") == 2
    assert path.read_bytes() == before


def test_previously_uncredited_member_cannot_gain_a_second_record(seed_table):
    output, run = seed_table
    assert run([("NF012345.1", "", "NCBIFAM", "old label", "domain")], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    before = path.read_bytes()
    for flags in [("--apply",), ("--apply", "--force")]:
        assert run([("NF012345.2", "", "JCVI", "new label", "domain")], *flags) == 2
        assert list(output.rglob("*.yaml")) == [path]
        assert path.read_bytes() == before
    assert run([("NF012345.2", "", "JCVI", "old label", "domain")], "--apply", "--force") == 0
    record = yaml.safe_load(path.read_text())
    assert record["source_attribution"] == seeder.TIGRFAMS_ATTRIBUTION
    assert record["license"] == seeder.TIGRFAMS_LICENSE


def test_forced_reseed_preserves_curator_credit_when_member_terms_match(seed_table):
    output, run = seed_table
    rows = [("NF012345.1", "", "NCBIFAM", "family", "domain")]
    assert run(rows, "--apply") == 0
    path = next(output.rglob("*.yaml"))
    with path.open("a") as stream:
        stream.write("source_attribution: Existing curated credit.\n")
    assert run(rows, "--apply", "--force") == 0
    assert yaml.safe_load(path.read_text())["source_attribution"] == "Existing curated credit."


def test_forced_reseed_rejects_a_conflicting_standalone_license_before_any_write(seed_table):
    output, run = seed_table
    member = ("NF012345.1", "", "NCBIFAM", "family", "domain")
    assert run([member], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    path.write_text(path.read_text().replace("license: US Government public domain", "license: CC-BY-4.0"))
    before = path.read_bytes()
    pending = ("NF000008.1", "", "NCBIFAM", "new family", "equivalog")
    assert run([pending, member], "--apply", "--force") == 2
    assert list(output.rglob("*.yaml")) == [path]
    assert path.read_bytes() == before


def test_conflicting_contributors_in_one_input_are_rejected_before_writing(seed_table):
    output, run = seed_table
    rows = [
        ("NF012345.1", "", "JCVI", "enolase", "domain"),
        ("NF012345.2", "", "NCBIFAM", "enolase", "domain"),
    ]
    assert run(rows, "--apply", "--force") == 2
    assert not output.exists()
