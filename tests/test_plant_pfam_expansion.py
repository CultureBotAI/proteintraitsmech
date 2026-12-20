"""Exercise the frozen plant model catalogue and lead comparison after #1840, 2026-12-19."""

import csv
import gzip
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pfam_isa_inputs as inputs  # noqa: E402
from adhoc import build_plant_pfam_catalogue as build  # noqa: E402
from adhoc import scan_plant_panel as panel  # noqa: E402
from adhoc import select_plant_pfam as select  # noqa: E402

EXAMPLE = b"""ID   TEST_MAIZE Reviewed; 4 AA.
AC   P12345; P12346;
DT   01-JAN-2026, sequence version 2.
DE   RecName: Full=Seed storage protein;
OC   Eukaryota; Viridiplantae; Streptophyta;
OX   NCBI_TaxID=4577;
DR   Pfam; PF04702; Vicilin_N; 1.
DR   Pfam; PF04702; Vicilin_N; 1.
SQ   SEQUENCE 4 AA;
     AA AA
//
"""
PID = "UniProtKB:P12345"
ROW = {
    "protein_id": PID, "representative_id": PID, "taxon_id": "NCBITaxon:4577", "database": "sp",
    "sequence_version": "2", "sequence_sha256": panel.sha(b"AAAA"), "length": "4", "fragment": "0",
    "source_files": panel.SWISS,
}


def test_shortlist_requires_reviewed_primary_and_deduplicates():
    old = select.leads(select.entries(gzip.compress(EXAMPLE)), set())
    assert list(old) == [PID]
    assert select.reconcile(old, [ROW]) == {"PF04702": [PID]}
    for change in ({"taxon_id": "NCBITaxon:1"}, {"sequence_sha256": "f" * 64}, {"length": "5"},
                   {"sequence_version": "1"}, {"fragment": "1"}, {"database": "tr"},
                   {"source_files": "other"}, {"representative_id": "UniProtKB:P12346"}):
        assert not select.reconcile(old, [ROW | change])
    assert not select.leads([EXAMPLE], {b"PF00001"})
    assert not select.leads([EXAMPLE.replace(b"Viridiplantae", b"Metazoa")], set())
    with pytest.raises(ValueError, match="invalid Swiss-Prot"):
        select.leads([EXAMPLE.replace(b"Reviewed;", b"Unreviewed;")], set())
    with pytest.raises(ValueError, match="unterminated"):
        list(select.entries(gzip.compress(EXAMPLE[:-3])))


@pytest.mark.parametrize("flag", [b"Fragment;", b"Fragments;", b"Precursor; Fragment;", b"Precursor; Fragments;"])
def test_fragment_flag_is_rejected_in_any_position(flag):
    template = EXAMPLE.replace(b"\nOC   ", b"\nDE   Flags: %s\nOC   ")
    assert not select.leads(select.entries(gzip.compress(template % flag)), set())
    assert PID in select.leads(select.entries(gzip.compress(template % b"Precursor;")), set())


def test_archive_member_requires_exact_synonym():
    profiles = {"PF04702": ("PF04702.18", "b" * 64, "Vicilin_N", "", "")}
    candidate = {"names": ["Vicilin_N"], "sha256": "c" * 64, "proteins": [PID],
                 "path": "data/traits/sequence/family/pfam/vicilin-n-pf04702.yaml"}
    row, = build.rows({"PF04702": candidate}, profiles)
    assert row[1:3] == ("family", "vicilin-n-pf04702")
    with pytest.raises(ValueError, match="differs"):
        list(build.rows({"PF04702": dict(candidate, names=["Vicilin"])}, profiles))


def test_catalogue_is_frozen_with_one_version_per_profile(monkeypatch):
    raw = (ROOT / inputs.PLANT_CATALOGUE).read_bytes()
    assert panel.sha(raw) == "b5fbc8b9c0355341d8ded02389accf86cbf56c2f3516b28a1dae9bc21b418bfb"
    assert inputs._plant_catalogue(raw) == inputs.PLANT_MODELS
    with pytest.raises(ValueError, match="digest"):
        inputs._plant_catalogue(raw + b"\n")
    duplicate = raw + raw.splitlines(keepends=True)[1]
    monkeypatch.setattr(inputs, "PLANT_CATALOGUE_SHA256", panel.sha(duplicate))
    with pytest.raises(ValueError, match="duplicate"):
        inputs._plant_catalogue(duplicate)


@pytest.mark.parametrize("width", [1, 4, 5, 7])
def test_catalogue_rejects_incomplete_and_overlong_rows(monkeypatch, width):
    header, row = (ROOT / inputs.PLANT_CATALOGUE).read_bytes().splitlines()[:2]
    raw = header + b"\n" + b"\t".join((row.split(b"\t") + [b"extra"])[:width]) + b"\n"
    monkeypatch.setattr(inputs, "PLANT_CATALOGUE_SHA256", panel.sha(raw))
    with pytest.raises(ValueError, match="field count"):
        inputs._plant_catalogue(raw)


def test_manifest_survives_sparse_checkout_and_ignores_local_edits(tmp_path):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture.invalid",
                        "-c", "commit.gpgSign=false", *args], cwd=tmp_path, check=True)

    path = tmp_path / inputs.PLANT_CATALOGUE
    path.parent.mkdir(parents=True)
    raw = (ROOT / inputs.PLANT_CATALOGUE).read_bytes()
    path.write_bytes(raw)
    assert inputs._catalogue_bytes(tmp_path, inputs.PLANT_CATALOGUE) == raw
    git("init", "-q", "-b", "fixture")
    git("add", "--", inputs.PLANT_CATALOGUE)
    git("commit", "-qm", "Fixture manifest")
    git("sparse-checkout", "set", "--cone", "scripts")
    assert not path.exists()
    assert inputs._catalogue_bytes(tmp_path, inputs.PLANT_CATALOGUE) == raw
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"uncommitted replacement")
    assert inputs._catalogue_bytes(tmp_path, inputs.PLANT_CATALOGUE) == raw


def test_selector_starts_without_an_installed_catalogue(tmp_path):
    folder = tmp_path / "scripts/adhoc"
    folder.mkdir(parents=True)
    for name in ("select_plant_pfam.py", "plant_panel_inputs.py"):
        shutil.copyfile(ROOT / "scripts/adhoc" / name, folder / name)
    result = subprocess.check_output([sys.executable, "-I", folder / "select_plant_pfam.py", "--help"],
                                     cwd=tmp_path)
    assert b"--panel" in result


def test_scanner_supports_all_catalogue_models():
    for acc, row in inputs.PLANT_MODELS.items():
        assert inputs.PILOT_MODELS[acc] == (row["slug"], row["model_sha256"])
        assert (acc in inputs.FAMILY_MODELS) == (row["category"] == "family")


@pytest.mark.parametrize("revision", [select.BASE, panel.REVISION])
def test_all_plant_pins_resolved_to_empty_traits_at_run_time(revision):
    # A later canonical promotion must not rewrite the historical denominator.
    exists = subprocess.run(["git", "--no-replace-objects", "cat-file", "-e", revision],
                            cwd=ROOT, capture_output=True)
    if exists.returncode:
        pytest.skip(f"Fetch original PTM commit {revision} to verify historical trait bytes")
    for acc, row in inputs.PLANT_MODELS.items():
        path = f"data/traits/sequence/{row['category']}/pfam/{row['slug']}.yaml"
        raw = inputs._git_blob(ROOT, revision, path)
        assert hashlib.sha256(raw).hexdigest() == row["trait_sha256"]
        record = yaml.safe_load(raw)
        assert record["identifier"] == "Pfam:" + acc.split(".")[0]
        assert not record.get("canonical_examples")
        assert any(s["synonym_type"] == "EXACT_SYNONYM" for s in record["synonyms"])


def test_new_mapping_binds_current_bytes_while_frozen_panel_rejects_drift(tmp_path, monkeypatch):
    acc = "PF28667.1"
    row = inputs.PLANT_MODELS[acc]
    model = tmp_path / "test.hmm"
    model.write_bytes(b"HMMER3/f [test]\nNAME  PTAC12\nACC   PF28667.1\nLENG  4\nALPH  amino\nGA    5 6;\n//\n")
    monkeypatch.setitem(inputs.PILOT_MODELS, acc, (row["slug"], panel.sha(model.read_bytes())))
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    original = inputs._git_blob

    def changed(repo, commit, path):
        if path == inputs.CATALOGUE:
            return original(repo, commit, path)
        return yaml.safe_dump({
            "identifier": "Pfam:PF28667", "trait_axis": "SEQUENCE", "term_kind": "CLASS",
            "trait_category": "SEQ_" + row["category"].upper(),
            "synonyms": [{"synonym_type": "EXACT_SYNONYM", "synonym_text": "PTAC12"}],
            "canonical_examples": [{"protein_id": PID}],
        }).encode()

    monkeypatch.setattr(inputs, "_git_blob", changed)
    (mapping, _), = inputs.load_models(ROOT, revision, [model])
    assert mapping["trait_sha256"] == panel.sha(changed(ROOT, revision, mapping["trait_path"]))
    with pytest.raises(ValueError, match="differs from the reviewed panel mapping"):
        panel.check_panel_trait(mapping)


def test_lead_is_never_a_hit_without_alignment():
    mapping = {"model_accession": "PF28667.1", "trait_id": "Pfam:PF28667",
               "model_name": "PTAC12", "model_length": 527}
    info, tables = panel.partition(mapping, [], {}, {}, "test")
    assert info["recovered_pairs"] == 0 and info["lead_pairs"] == len(info["missing_leads"]) == 3
    assert not any(tables.values())
    assert panel.example_row(mapping, info, tables, {})["protein_id"] == ""


def test_example_prefers_model_span_among_nonfragment_leads():
    acc = "PF28667.1"
    mapping = {"model_accession": acc, "trait_id": "Pfam:PF28667", "model_name": "PTAC12", "model_length": 527}
    info, tables = panel.partition(mapping, [], {}, {}, "test")
    records = {}
    first, second, third = inputs.PLANT_MODELS[acc]["lead_ids"]
    for pid, end, score, flag in ((first, 527, "900", "1"), (second, 525, "101", "0"),
                                  (third, 523, "200", "0"), (PID, 527, "999", "0")):
        records[pid] = [{"protein_id": pid, "representative_id": pid, "fragment": flag}]
        tables["occurrences"].append({
            "protein_id": pid, "sequence_length": 600, "uniprot_release": "2026_04", "sequence_version": 1,
            "evidence_class": "ISA", "occurrence_id": f"test-{pid}",
            "model_accession": acc, "trait_id": mapping["trait_id"], "intervals": [{"start": 8, "end": end + 7}],
        })
        tables["evidence"].append({"occurrence_id": f"test-{pid}", "native": {
            "target_name": pid, "target_length": 600, "query_accession": acc, "query_length": 527,
            "hmm_from": 1, "hmm_to": end, "alignment_from": 8, "alignment_to": end + 7,
            "domain_score_bits": score,
        }})
    result = panel.example_row(mapping, info, tables, records)
    assert (result["protein_id"], result["alignment_from"], result["alignment_to"]) == (second, 8, 532)
    evidence = tables["evidence"]
    with pytest.raises(ValueError, match="evidence disagrees"):
        panel.example_row(mapping, info, dict(tables, evidence=evidence[::-1]), records)
    for change in ({"occurrence_id": "wrong"}, {"native": dict(evidence[1]["native"], alignment_from=9)},
                   {"native": dict(evidence[1]["native"], query_accession="PF00001.1")},
                   {"native": dict(evidence[1]["native"], target_name=third)}):
        changed = evidence.copy()
        changed[1] = changed[1] | change
        with pytest.raises(ValueError, match="evidence disagrees"):
            panel.example_row(mapping, info, dict(tables, evidence=changed), records)


def test_example_export_requires_replay(monkeypatch, tmp_path):
    monkeypatch.setattr(panel, "controls", lambda: {})
    monkeypatch.setattr(panel, "load_models", lambda *args: [({"model_accession": "PF28667.1"}, b"")])
    monkeypatch.setattr(sys, "argv", ["scan", "--panel", str(tmp_path), "--executable", "hmmsearch",
                                     "--model", "model.hmm", "--output", "results", "--examples"])
    with pytest.raises(SystemExit) as error:
        panel.main()
    assert error.value.code == 2


def test_published_examples_cover_catalogue_once_and_stay_within_bounds():
    path = ROOT / "data/methods/plant-pfam-examples.tsv"
    assert panel.sha(path.read_bytes()) == "9de2f080a8a555a0cf0aa00d82c47cbf374a5108644a6a0b7f2cf37e9917e385"
    with path.open(encoding="ascii") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert len(rows) == 40 and len({r["protein_id"] for r in rows}) == 32
    totals = {"lead_pairs": 118, "recovered_pairs": 118, "isa_pairs": 245, "isa_occurrences": 253,
              "additional_sequences": 184, "discovery_alignments": 187}
    for column, expected in totals.items():
        assert sum(int(r[column]) for r in rows) == expected
    assert [r["model_accession"] for r in rows] == sorted(inputs.PLANT_MODELS)
    assert len({r["occurrence_id"] for r in rows}) == len(rows)
    for row in rows:
        acc = row["model_accession"]
        leads = inputs.PLANT_MODELS[acc]["lead_ids"]
        assert row["trait_id"] == "Pfam:" + acc.split(".")[0]
        assert row["protein_id"] in leads
        assert row["evidence_class"] == "ISA" and row["uniprot_release"] == "2026_04"
        assert int(row["lead_pairs"]) == int(row["recovered_pairs"]) == len(leads)
        assert len(leads) <= int(row["isa_pairs"]) <= int(row["isa_occurrences"])
        assert 1 <= int(row["alignment_from"]) <= int(row["alignment_to"]) <= int(row["sequence_length"])
        assert 1 <= int(row["hmm_from"]) <= int(row["hmm_to"]) <= int(row["model_length"])
