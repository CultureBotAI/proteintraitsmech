"""Exercise the frozen plant model catalogue and lead comparison after #1840, 2026-12-19."""

import csv
import gzip
import hashlib
from pathlib import Path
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
    assert inputs._plant_catalogue(raw) == inputs.PLANT_MODELS
    with pytest.raises(ValueError, match="digest"):
        inputs._plant_catalogue(raw + b"\n")
    duplicate = raw + raw.splitlines(keepends=True)[1]
    monkeypatch.setattr(inputs, "PLANT_CATALOGUE_SHA256", panel.sha(duplicate))
    with pytest.raises(ValueError, match="duplicate"):
        inputs._plant_catalogue(duplicate)


def test_all_plant_pins_resolve_to_empty_traits():
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    for acc, row in inputs.PLANT_MODELS.items():
        assert inputs.PILOT_MODELS[acc] == (row["slug"], row["model_sha256"])
        assert (acc in inputs.FAMILY_MODELS) == (row["category"] == "family")
        path = f"data/traits/sequence/{row['category']}/pfam/{row['slug']}.yaml"
        raw = inputs._git_blob(ROOT, revision, path)
        assert hashlib.sha256(raw).hexdigest() == row["trait_sha256"]
        record = yaml.safe_load(raw)
        assert record["identifier"] == "Pfam:" + acc.split(".")[0]
        assert not record.get("canonical_examples")
        assert any(s["synonym_type"] == "EXACT_SYNONYM" for s in record["synonyms"])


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
        })
        tables["evidence"].append({"native": {
            "hmm_from": 1, "hmm_to": end, "alignment_from": 8, "alignment_to": end + 7,
            "domain_score_bits": score,
        }})
    result = panel.example_row(mapping, info, tables, records)
    assert (result["protein_id"], result["alignment_from"], result["alignment_to"]) == (second, 8, 532)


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
    with path.open(encoding="ascii") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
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
