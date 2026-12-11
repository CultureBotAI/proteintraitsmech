"""Verify that the PGAP seeder publishes the terms of each member collection (#1445)."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import seed_ncbifam as seeder


@pytest.fixture
def seed_table(tmp_path, monkeypatch):
    source = tmp_path / "hmm_PGAP.tsv"
    output = tmp_path / "data/traits"
    coverage = tmp_path / "data/cross_mech/coverage.json"
    coverage.parent.mkdir(parents=True)
    coverage.write_text(json.dumps({"record_sha256": {}}))
    bindings = tmp_path / "data/grounding/qualified_record_bindings.jsonl.d"
    bindings.mkdir(parents=True)
    (bindings / "manifest.json").write_text(seeder.layout.build_manifest_text({}))
    monkeypatch.setattr(seeder, "REPO_ROOT", tmp_path)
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
    pfam = records["NCBIfam:NF100001"]["source_attribution"]
    for part in ("Pfam PF00001 family data", "CC0-1.0", "https://creativecommons.org/publicdomain/zero/1.0/",
                 "via NCBI PGAP", "Separately sourced annotations retain their terms."):
        assert part in pfam
    for key in ("NCBIfam:NF000008", "NCBIfam:NF100000"):
        assert records[key]["license"] == "US Government public domain"
    for key in ("NCBIfam:NF000008", "NCBIfam:NF100000"):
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
    ("NCBIFAM", "", "enolase", False),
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


def test_existing_path_missing_required_credit_blocks_nonforced_batch(seed_table):
    output, run = seed_table
    member = ("NF012345.1", "", "JCVI", "enolase", "domain")
    assert run([member], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    path.write_text(path.read_text().split("source_attribution:")[0])
    before = path.read_bytes()
    new = ("NF000008.1", "", "NCBIFAM", "new family", "equivalog")
    for flags in [[], ["--apply"]]:
        assert run([new, member], *flags) == 2
        assert list(output.rglob("*.yaml")) == [path]
        assert path.read_bytes() == before


def test_historical_pfam_terms_are_reported_and_deferred_in_both_modes(seed_table, capsys):
    output, run = seed_table
    member = ("NF012345.1", "PF00001.1", "EBI-EMBL", "family", "domain")
    new = ("NF000008.1", "", "NCBIFAM", "new family", "equivalog")
    assert run([member], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    path.write_text(path.read_text().split("source_attribution:")[0].replace("CC0-1.0", seeder.PUBLIC_DOMAIN))
    before = path.read_bytes()
    for flags in [[], ["--force"], ["--apply"], ["--apply", "--force"]]:
        assert run([new, member], *flags) == 0
        error = capsys.readouterr().err
        assert "Deferred 1 historical Pfam" in error and "NF012345" in error and "#1498" in error
        assert path.read_bytes() == before
    assert len(list(output.rglob("*.yaml"))) == 2


def test_pfam_reseed_preserves_family_identity_and_handles_prior_cc0_records(seed_table):
    output, run = seed_table
    row = ("NF012345.1", "PF00001.1", "EBI-EMBL", "family", "domain")
    assert run([row], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    credited = path.read_bytes()
    prior = credited.split(b"source_attribution:")[0]
    path.write_bytes(prior)
    assert run([row], "--apply") == 0 and path.read_bytes() == prior
    assert run([row], "--force", "--apply") == 0 and path.read_bytes() == credited
    assert run([(row[0], "PF00001.2", *row[2:])], "--apply", "--force") == 0
    assert run([(row[0], "PF00002.1", *row[2:])], "--apply", "--force") == 2
    assert path.read_bytes() == credited


@pytest.mark.parametrize("pin", ["coverage", "binding"])
def test_forced_seed_preserves_external_pins_before_any_write(seed_table, tmp_path, pin, capsys):
    output, run = seed_table
    member = ("NF012345.1", "", "NCBIFAM", "family", "domain")
    assert run([member], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    before = path.read_bytes()
    relative = path.relative_to(tmp_path).as_posix()
    digest = hashlib.sha256(before).hexdigest()
    if pin == "coverage":
        coverage = tmp_path / "data/cross_mech/coverage.json"
        coverage.write_text(json.dumps({"record_sha256": {relative: digest}}))
    else:
        registry = tmp_path / "data/grounding/qualified_record_bindings.jsonl.d"
        row = {"evidence_id": "ug-evidence:" + "a" * 64, "record_path": relative,
               "record_sha256": digest}
        for target, data in seeder.layout.plan_sharded_write(registry, seeder.layout.canonical_line(row)):
            target.write_bytes(data)
    # A pinned record whose prospective bytes and receipts already match needs no write.
    assert run([member], "--apply", "--force") == 0
    assert "Wrote 0; skipped 1" in capsys.readouterr().out
    changed = ("NF012345.2", "", "JCVI", "family", "domain")
    new = ("NF000008.1", "", "NCBIFAM", "new family", "equivalog")
    for flags in [["--force"], ["--apply", "--force"]]:
        assert run([new, changed], *flags) == 2
        assert "receipt-aware migration" in capsys.readouterr().err
        assert list(output.rglob("*.yaml")) == [path]
        assert path.read_bytes() == before

    # A missing pinned target cannot be silently re-created with fresh bytes either.
    path.unlink()
    assert run([new, changed], "--apply") == 2
    assert not list(output.rglob("*.yaml"))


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


@pytest.mark.parametrize("existed", [False, True])
def test_reseed_refuses_post_review_changes_before_any_write(seed_table, monkeypatch, existed):
    output, run = seed_table
    member = ("NF012345.1", "", "NCBIFAM", "family", "domain")
    assert run([member], "--apply") == 0
    path = next(output.rglob("*.yaml"))
    curated = path.read_bytes().replace(seeder.PUBLIC_DOMAIN.encode(), b"CC-BY-4.0")
    if not existed:
        path.unlink()
    original_batch = seeder.checked_seed_batch

    def install_curator_edit_then_check(pending, apply):
        path.write_bytes(curated)
        return original_batch(pending, apply)

    monkeypatch.setattr(seeder, "checked_seed_batch", install_curator_edit_then_check)
    new = ("NF000008.1", "", "NCBIFAM", "new family", "equivalog")
    assert run([new, member], "--apply", "--force") == 2
    assert list(output.rglob("*.yaml")) == [path]
    assert path.read_bytes() == curated


@pytest.mark.parametrize("other_type", ["domain", "equivalog"])
def test_new_accession_claimed_at_another_path_during_planning(seed_table, monkeypatch, other_type):
    output, run = seed_table
    member = ("NF012345.1", "", "NCBIFAM", "planned name", "domain")
    concurrent = ("NF012345.2", "", "JCVI", "different name", other_type)
    new = ("NF000008.1", "", "NCBIFAM", "independent family", "equivalog")
    original_batch = seeder.checked_seed_batch

    def finish_other_seed_before_commit(pending, apply):
        monkeypatch.setattr(seeder, "checked_seed_batch", original_batch)
        assert run([concurrent], "--apply") == 0
        return original_batch(pending, apply)

    monkeypatch.setattr(seeder, "checked_seed_batch", finish_other_seed_before_commit)
    assert run([new, member], "--apply") == 2
    [installed] = list(output.rglob("*.yaml"))
    record = yaml.safe_load(installed.read_text())
    assert record["identifier"] == "NCBIfam:NF012345"
    assert record["label"] == "different name"
    assert record["license"] == seeder.TIGRFAMS_LICENSE


@pytest.mark.parametrize("existed", [False, True])
def test_interrupted_seed_publishes_only_complete_yaml_and_can_retry(seed_table, existed):
    output, run = seed_table
    native = ("NF012345.1", "", "NCBIFAM", "family", "domain")
    updated = ("NF012345.2", "", "JCVI", "family", "domain")
    path = output / seeder.route("domain")[2] / "family-nf012345.yaml"
    path.parent.mkdir(parents=True)
    if existed:
        assert run([native], "--apply") == 0
        path.chmod(0o640)
        before = path.read_bytes()
        expected_mode = 0o640
    else:
        reference = path.parent / "process-mode.tmp"
        reference.write_text("ordinary new file")
        expected_mode = reference.stat().st_mode & 0o777
    # Exit without running finally blocks just before the stage would be published.
    child = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import record_io
record_io.os.replace = lambda *_: os._exit(86)
record_io.write_record(Path(sys.argv[2]), 'identifier: NCBIfam:NF012345\\n', merge=False)
"""
    result = subprocess.run([sys.executable, "-c", child, str(Path(seeder.__file__).parent), str(path)])
    assert result.returncode == 86
    if existed:
        assert path.read_bytes() == before
    else:
        assert not path.exists()
    assert run([updated], "--apply", "--force") == 0
    assert yaml.safe_load(path.read_text())["license"] == seeder.TIGRFAMS_LICENSE
    assert path.stat().st_mode & 0o777 == expected_mode


def test_conflicting_contributors_in_one_input_are_rejected_before_writing(seed_table):
    output, run = seed_table
    rows = [
        ("NF012345.1", "", "JCVI", "enolase", "domain"),
        ("NF012345.2", "", "NCBIFAM", "enolase", "domain"),
    ]
    assert run(rows, "--apply", "--force") == 2
    assert not output.exists()
