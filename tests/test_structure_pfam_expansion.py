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
