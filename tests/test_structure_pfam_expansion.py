"""Check the #1845 cell architecture follow-up and reproducible ISA exports, 2026-12-19."""

import csv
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

ENTRY = b"""ID   SAMPLE Reviewed; 4 AA.
AC   Q9Y7Z8; P12345;
DT   01-JAN-2026, sequence version 1.
DE   RecName: Full=Myosin-1;
OC   Eukaryota; Fungi;
OX   NCBI_TaxID=284812;
DR   Pfam; PF22773; Myo1_CA; 1.
SQ   SEQUENCE 4 AA;
     AAAA"""
PID = "UniProtKB:Q9Y7Z8"


def test_selection_is_taxon_bounded_and_does_not_change_plant_scope():
    assert not select.leads([ENTRY], set())
    assert not select.leads([ENTRY], {b"PF21486"}, "structure")
    for taxon in (b"284812", b"559292", b"9606", b"10090"):
        row = ENTRY.replace(b"284812", taxon)
        match = select.leads([row], set(), "structure")
        assert match == {PID: ({b"PF22773"}, taxon.decode(), "1", 4, panel.sha(b"AAAA"))}
    for row in (ENTRY.replace(b"284812", b"2848120"), ENTRY.replace(b"Myosin-1", b"Unrelated protein"),
                ENTRY.replace(b"Fungi", b"Viridiplantae").replace(b"284812", b"3702"),
                ENTRY.replace(b"Myosin-1;", b"Myosin-1; Flags: Fragment;")):
        assert not select.leads([row], set(), "structure")


def test_structure_models_are_distinct_and_enabled_in_schema():
    prior = inputs.ORIGINAL_MODELS.union(inputs.PLANT_MODELS)
    raw = (ROOT / inputs.STRUCTURE_CATALOGUE).read_bytes()
    assert inputs._catalogue(raw, inputs.STRUCTURE_CATALOGUE_SHA256, prior) == inputs.STRUCTURE_MODELS
    with pytest.raises(ValueError, match="digest"):
        inputs._catalogue(raw + b"\n", inputs.STRUCTURE_CATALOGUE_SHA256, prior)
    with pytest.raises(ValueError, match="duplicate"):
        inputs._catalogue(raw, inputs.STRUCTURE_CATALOGUE_SHA256, prior.union({"PF22773.1"}))
    schema = yaml.safe_load((ROOT / "src/proteintraitsmech/schema/isa_occurrence.yaml").read_bytes())
    keys = schema["enums"]["PfamPilotTrait"]["permissible_values"]
    assert set(keys) == {"Pfam:" + acc.split(".")[0] for acc in inputs.PILOT_MODELS}
    assert len(inputs.STRUCTURE_MODELS) == 28
    assert "PF30846" not in {acc.split(".")[0] for acc in inputs.STRUCTURE_MODELS}
    for acc, row in inputs.STRUCTURE_MODELS.items():
        assert inputs.PILOT_MODELS[acc] == (row["slug"], row["model_sha256"])
        assert (acc in inputs.FAMILY_MODELS) == (row["category"] == "family")


@pytest.mark.parametrize("revision", [select.STRUCTURE_BASE, panel.REVISION])
def test_structure_digest_and_emptiness_at_historical_revisions(revision):
    if subprocess.run(["git", "--no-replace-objects", "cat-file", "-e", revision],
                      cwd=ROOT, capture_output=True).returncode:
        pytest.skip(f"Fetch original PTM commit {revision} for historical byte verification")
    keys = {acc.split(".")[0] for acc in inputs.STRUCTURE_MODELS}
    records = dict(select.traits(keys, revision))
    assert records.keys() == keys
    for acc, row in inputs.STRUCTURE_MODELS.items():
        record = records[acc.split(".")[0]]
        assert record["path"] == f"data/traits/sequence/{row['category']}/pfam/{row['slug']}.yaml"
        assert record["sha256"] == row["trait_sha256"]


def test_cross_reference_without_alignment_does_not_emit_an_example():
    mapping = {"trait_id": "Pfam:PF22773", "model_accession": "PF22773.2",
               "model_name": "Myo1_CA", "model_length": 32}
    info, tables = panel.partition(mapping, [], {}, {}, "test")
    assert info["missing_leads"] == [PID]
    row = panel.example_row(mapping, info, tables, {}, include_metadata=True)
    assert row["lead_pairs"] == 1 and row["recovered_pairs"] == row["isa_pairs"] == 0
    assert row["occurrence_id"] == row["protein_id"] == ""
    assert row["missing_lead_ids"] == PID and row["sequence_sha256"] == row["taxon_id"] == ""


def test_duplicate_model_reports_selected_cohort(tmp_path, monkeypatch):
    leads = tmp_path / "leads.json"
    raw = b'{"candidates":{"PF22773":{}}}'
    leads.write_bytes(raw)
    monkeypatch.setattr(build, "STRUCTURE_SHA256", panel.sha(raw))
    monkeypatch.setattr(sys, "argv", ["build", "--cohort", "structure", str(leads), "archive",
                                      "PF22773", "PF22773"])
    with pytest.raises(ValueError, match="distinct eligible structure profiles"):
        build.main()


def test_replay_instructions_name_the_structure_and_scanner_commits():
    text = (ROOT / "research/structure-pfam-expansion.md").read_text(encoding="utf-8")
    instructions = text.split("## Reproduce the run", 1)[1]
    assert select.STRUCTURE_BASE in instructions and panel.REVISION in instructions


@pytest.mark.parametrize("other", ["PF28667.1", "PF06596.17", "PF07444.17"])
@pytest.mark.parametrize("mode", [[], ["--apply"], ["--verify"], ["--verify", "--examples"]])
def test_mixed_cohort_rejected_before_reading_panel(monkeypatch, capsys, other, mode):
    models = [({"model_accession": key}, b"") for key in ("PF22773.2", other)]
    monkeypatch.setattr(panel, "controls", lambda: {})
    monkeypatch.setattr(panel, "load_models", lambda *args: models)
    monkeypatch.setattr(sys, "argv", ["scan", "--panel", "panel", "--model", "one", "--model", "two",
                                      "--executable", "hmmsearch", "--output", "results", *mode])
    with pytest.raises(SystemExit) as error:
        panel.main()
    assert error.value.code == 2
    assert "run cell architecture models separately" in capsys.readouterr().err


def test_replay_rejects_mixed_and_mismatched_pins(tmp_path):
    plant = {"plant_catalogue_sha256": inputs.PLANT_CATALOGUE_SHA256}
    structure = {"structure_catalogue_sha256": inputs.STRUCTURE_CATALOGUE_SHA256}
    models = [({"model_accession": "PF22773.2"}, b"")]
    assert panel.catalogue_pins(models) == structure
    assert panel.catalogue_pins([({"model_accession": "PF28667.1"}, b"")]) == plant
    assert panel.catalogue_pins([({"model_accession": "PF06596.17"}, b"")]) == {}
    for plan in ({}, plant, plant | structure, {"structure_catalogue_sha256": "bad"}):
        with pytest.raises(ValueError, match="catalogue pins"):
            panel.execute(tmp_path, None, models, {}, plan, {}, None, verify=True)


@pytest.mark.parametrize(("acc", "prefix", "width"), [
    ("PF28667.1", "plant-panel:", 21), ("PF22773.2", "structure-panel:", 24),
    ("PF28355.1", "all-taxa-panel:", 24),
])
def test_single_cohort_run_and_export_keep_their_identity(tmp_path, monkeypatch, acc, prefix, width):
    # A zero-hit run exercises the prefix and complete header without a native search.
    source = tmp_path / "source"
    source.mkdir()
    (source / "unique.fasta").write_bytes(b"")
    (source / "accessions.tsv").write_bytes(b"protein_id\n")
    (tmp_path / acc).mkdir()
    mapping = {"model_accession": acc, "trait_id": "Pfam:" + acc.split(".")[0],
               "model_name": "fixture", "model_length": 8, "model_sha256": "1" * 64}
    models = [(mapping, b"")]
    plan = {"fasta_sha256": panel.sha(b""), "accessions_sha256": panel.sha(b"protein_id\n"),
            "executable_sha256": "2" * 64, **panel.catalogue_pins(models)}
    receipt = {"executable_sha256": plan["executable_sha256"], "model_sha256": mapping["model_sha256"]}
    monkeypatch.setattr(panel, "run_search", lambda **kwargs: ([], receipt))
    report = []
    summary = panel.execute(tmp_path, source, models, {}, plan, {}, None, verify=False, report=report)
    assert summary["run_id"].startswith(prefix)
    row, = report
    assert len(row) == width
    assert ("missing_lead_ids" in row) == (width == 24)


def test_selected_example_binds_the_representative_to_the_occurrence():
    acc = "PF22773.2"
    mapping = {"trait_id": "Pfam:PF22773", "model_accession": acc, "model_name": "Myo1_CA", "model_length": 32}
    digest = panel.sha(b"A" * 40)
    rep = {"protein_id": PID, "representative_id": PID, "database": "sp", "source_files": panel.SWISS,
           "length": "40", "sequence_version": "1", "sequence_sha256": digest, "fragment": "0",
           "taxon_id": "NCBITaxon:284812"}
    occurrence = {"trait_id": mapping["trait_id"], "model_accession": acc, "protein_id": PID,
                  "sequence_length": 40, "sequence_version": 1, "sequence_sha256": digest,
                  "uniprot_release": "2026_04", "evidence_class": "ISA", "occurrence_id": "test-id",
                  "intervals": [{"start": 3, "end": 34}]}
    native = {"target_name": PID, "target_length": 40, "query_accession": acc, "query_length": 32,
              "alignment_from": 3, "alignment_to": 34, "hmm_from": 1, "hmm_to": 32, "domain_score_bits": "51"}
    tables = {"occurrences": [occurrence], "evidence": [{"occurrence_id": "test-id", "native": native}]}
    info = {"lead_pairs": 1, "recovered_pairs": 1, "isa_pairs": 1, "isa_occurrences": 1,
            "additional_sequences": 0, "discovery_alignments": 0, "missing_leads": []}
    row = panel.example_row(mapping, info, tables, {PID: [rep]}, include_metadata=True)
    assert (row["taxon_id"], row["sequence_sha256"], row["missing_lead_ids"]) == (rep["taxon_id"], digest, "")
    for change in ({"sequence_sha256": "0" * 64}, {"sequence_version": "2"}, {"length": "41"},
                   {"taxon_id": ""}, {"database": "tr"}):
        with pytest.raises(ValueError, match="representative metadata"):
            panel.example_row(mapping, info, tables, {PID: [rep | change]}, include_metadata=True)


def test_review_table_matches_catalogue_and_myo1_control():
    path = ROOT / "data/methods/structure-pfam-examples.tsv"
    assert panel.sha(path.read_bytes()) == "f5e830106427d307e467332478f5ad8eb30794260f0f34f2cf4ee2b51913ff52"
    with path.open(encoding="ascii") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert [row["model_accession"] for row in rows] == sorted(inputs.STRUCTURE_MODELS)
    totals = {"lead_pairs": 60, "recovered_pairs": 60, "isa_pairs": 137, "isa_occurrences": 140,
              "additional_sequences": 397, "discovery_alignments": 430}
    for key, total in totals.items():
        assert sum(int(row[key]) for row in rows) == total
    distinct = set()
    for row in rows:
        acc = row["model_accession"]
        assert row["trait_id"] == "Pfam:" + acc.split(".")[0]
        leads = set(inputs.STRUCTURE_MODELS[acc]["lead_ids"])
        missing = set(filter(None, row["missing_lead_ids"].split(",")))
        assert missing <= leads
        assert int(row["lead_pairs"]) == len(leads)
        assert int(row["recovered_pairs"]) == len(leads - missing)
        assert len(leads - missing) <= int(row["isa_pairs"]) <= int(row["isa_occurrences"])
        if missing == leads:
            assert not any(row[key] for key in ("protein_id", "occurrence_id", "evidence_class", "taxon_id"))
            continue
        assert row["protein_id"] in leads - missing
        assert row["taxon_id"] in {"NCBITaxon:" + t.decode() for t in select.STRUCTURE_TAXA}
        assert inputs.SHA256_RE.fullmatch(row["sequence_sha256"])
        assert row["evidence_class"] == "ISA" and row["uniprot_release"] == "2026_04"
        assert 1 <= int(row["alignment_from"]) <= int(row["alignment_to"]) <= int(row["sequence_length"])
        assert 1 <= int(row["hmm_from"]) <= int(row["hmm_to"]) <= int(row["model_length"])
        assert row["occurrence_id"].startswith("ptm-isa:") and row["occurrence_id"] not in distinct
        distinct.add(row["occurrence_id"])
    control, = (row for row in rows if row["model_accession"] == "PF22773.2")
    assert (control["protein_id"], control["taxon_id"]) == (PID, "NCBITaxon:284812")
    assert (control["alignment_from"], control["alignment_to"], control["domain_score_bits"]) == (
        "1190", "1217", "53.3",
    )
    assert len(distinct) == 28
