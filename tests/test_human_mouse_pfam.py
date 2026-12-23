"""Offline tests for the paired human/mouse follow-up to #1865, 2026-12-22."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pfam_isa_inputs as inputs  # noqa: E402
from adhoc import scan_plant_panel as panel  # noqa: E402
from adhoc import select_pfam_species_pairs as select  # noqa: E402
from adhoc import select_plant_pfam as original  # noqa: E402
from adhoc import summarize_all_taxa_pfam as report  # noqa: E402

CONTROL = "PF30674.1"
HUMAN, MOUSE = report.PAIRED_TAXA
P1, P2 = inputs.PAIRED_MODELS[CONTROL]["lead_ids"]
MAPPING = dict(trait_id="Pfam:PF30674", model_accession=CONTROL, model_name="CCDC186_N", model_length=197)


def representative(pid, taxon):
    return dict(protein_id=pid, representative_id=pid, taxon_id=taxon, sequence_version="1",
                sequence_sha256="a" * 64, length="500", fragment="0", source_files=panel.SWISS, database="sp")


def test_selector_requires_both_taxa_and_rejects_ambiguous_or_duplicate_rows():
    human, mouse = representative(P1, HUMAN), representative(P2, MOUSE)
    candidates = {"PF30674": dict(name="CCDC186_N", proteins=[P1, P2])}
    assert select.PAIR == {HUMAN, MOUSE}
    assert select.paired(candidates, select.lead_taxa(candidates, [human, mouse])) == [
        dict(key="PF30674", name="CCDC186_N", leads=2, taxa=2)]
    assert not select.paired(candidates, {P1: HUMAN, P2: HUMAN})
    for rows in ([human], [human, mouse, mouse], [human, dict(mouse, representative_id=P1)],
                 [human, dict(mouse, fragment="1")], [human, dict(mouse, database="tr")]):
        with pytest.raises(ValueError):
            select.lead_taxa(candidates, rows)


def test_followup_deduplicates_overlapping_groups_and_distinguishes_proteins_from_taxa():
    candidates = {k: dict(proteins=v) for k, v in {"a": "12", "b": "13", "c": "224", "d": "35"}.items()}
    taxa = dict(zip("12345", [HUMAN, MOUSE, "NCBITaxon:3702", MOUSE, "NCBITaxon:559292"], strict=True))
    result = select.followup(candidates, taxa, {"a"})
    assert result["remaining"] == 3
    assert result["groups"]["animals"] == dict(any_lead=2, multiple_proteins=1, multiple_taxa=0)
    assert result["groups"]["union"] == dict(any_lead=3, multiple_proteins=3, multiple_taxa=2)
    profiles = {k: dict(v, name=k) for k, v in candidates.items()}
    profiles["duplicate"] = dict(name="dup", proteins=["1", "1"])
    assert [m["key"] for m in select.reference_models(profiles, taxa, {"a"})] == ["b", "d", "c"]


@pytest.mark.parametrize("mode", [[], ["--plan"]])
def test_control_cannot_silently_expand_to_all_profiles(mode, monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["select", "--leads", "leads", "--panel", "panel", "--only", "", *mode])
    with pytest.raises(SystemExit) as error:
        select.main()
    assert error.value.code == 2 and "one unversioned" in capsys.readouterr().err


def test_catalogue_is_disjoint_and_bound_to_the_first_panel():
    raw = (ROOT / inputs.PAIRED_CATALOGUE).read_bytes()
    prior = inputs.ORIGINAL_MODELS.union(inputs.PLANT_MODELS, inputs.STRUCTURE_MODELS, inputs.ALL_TAXA_MODELS)
    assert inputs._catalogue(raw, inputs.PAIRED_CATALOGUE_SHA256, prior) == inputs.PAIRED_MODELS
    assert len(inputs.PAIRED_MODELS) == 106
    assert sum(row["category"] == "family" for row in inputs.PAIRED_MODELS.values()) == 24
    for acc, row in inputs.PAIRED_MODELS.items():
        assert len(set(row["lead_ids"])) >= 2
        assert (acc in inputs.FAMILY_MODELS) == (row["category"] == "family")
    with pytest.raises(ValueError, match="digest"):
        inputs._catalogue(raw + b"\n", inputs.PAIRED_CATALOGUE_SHA256, prior)
    with pytest.raises(ValueError, match="duplicate"):
        inputs._catalogue(raw, inputs.PAIRED_CATALOGUE_SHA256, prior.union({"PF30674.2"}))


@pytest.mark.parametrize("revision", [select.BASE, panel.REVISION])
def test_empty_traits_still_agree_at_selector_and_scanner_revisions(revision):
    if subprocess.run(["git", "--no-replace-objects", "cat-file", "-e", revision],
                      cwd=ROOT, capture_output=True).returncode:
        pytest.skip(f"Fetch original PTM commit {revision} for historical byte verification")
    keys = {k.split(".")[0] for k in inputs.PAIRED_MODELS}
    records = dict(original.traits(keys, revision))
    assert records.keys() == keys
    for acc, row in inputs.PAIRED_MODELS.items():
        rec = records[acc.split(".")[0]]
        assert rec["sha256"] == row["trait_sha256"]
        assert rec["path"] == f"data/traits/sequence/{row['category']}/pfam/{row['slug']}.yaml"


@pytest.mark.parametrize("other", ["PF28355.1", "PF22773.2", "PF28667.1", "PF06596.17"])
def test_cannot_replay_as_an_older_panel_or_mix_cohorts(tmp_path, other):
    models = [(MAPPING, b"")]
    assert panel.catalogue_pins(models) == {"paired_catalogue_sha256": inputs.PAIRED_CATALOGUE_SHA256}
    with pytest.raises(ValueError, match="separately"):
        panel.catalogue_pins(models + [({"model_accession": other}, b"")])
    with pytest.raises(ValueError, match="catalogue pins"):
        panel.execute(tmp_path, None, models, {}, {"all_taxa_catalogue_sha256": inputs.ALL_TAXA_CATALOGUE_SHA256},
                      {}, None, verify=True)


def test_do_not_transfer_evidence_to_another_species():
    records = {P1: [representative(P1, HUMAN)], P2: [representative(P2, MOUSE)]}
    occurrence = dict(trait_id=MAPPING["trait_id"], model_accession=CONTROL, protein_id=P1,
                      sequence_length=500, sequence_version=1, sequence_sha256="a" * 64, uniprot_release="2026_04",
                      evidence_class="ISA", occurrence_id="one", intervals=[{"start": 100, "end": 280}])
    native = dict(target_name=P1, target_length=500, query_accession=CONTROL, query_length=197,
                  alignment_from=100, alignment_to=280, hmm_from=5, hmm_to=185, domain_score_bits="100")
    tables = dict(occurrences=[occurrence], evidence=[dict(occurrence_id="one", native=native)])
    human, mouse = [panel.example_row(MAPPING, {}, tables, records, target_taxon=t) for t in (HUMAN, MOUSE)]
    assert human["taxon_id"] == HUMAN and human["protein_id"] == P1
    assert mouse["target_taxon_id"] == MOUSE
    assert not any(mouse[k] for k in ("protein_id", "taxon_id", "occurrence_id", "sequence_sha256", "alignment_to"))
    report.check_species([human, mouse], {P1}, records)
    with pytest.raises(ValueError, match="requested species"):
        report.check_species([human, dict(human, target_taxon_id=MOUSE)], {P1, P2}, records)
    with pytest.raises(ValueError, match="without a measured"):
        report.check_species([human, dict(mouse, protein_id=P2)], {P1}, records)


def test_summary_counts_a_model_once_and_rejects_an_edited_table(tmp_path, monkeypatch):
    out = tmp_path / "screen"
    folder = out / CONTROL
    folder.mkdir(parents=True)
    for name in ("model.hmm", "main.out", "stderr.log", "hits.domtblout"):
        (folder / name).write_bytes(b"")
    (tmp_path / "unique.fasta").write_bytes(b"")
    (tmp_path / "accessions.tsv").write_bytes(b"protein_id\n")
    models = [(dict(MAPPING, model_sha256="a" * 64), b"")]
    plan = dict(fasta_sha256=panel.sha(b""), accessions_sha256=panel.sha(b"protein_id\n"),
                executable_sha256="b" * 64, **panel.catalogue_pins(models))
    search = dict(model_sha256="a" * 64, executable_sha256="b" * 64, domtblout_sha256=panel.sha(b""),
                  hit_count=0, started_at="2026-12-22T01:00:00+00:00", finished_at="2026-12-22T01:00:02+00:00")
    monkeypatch.setattr(panel, "run_search", lambda **kwargs: ([], search))
    monkeypatch.setattr(panel, "replay_search", lambda **kwargs: [])
    args = out, tmp_path, models, {}, plan, {}, None
    panel.execute(*args, verify=False)
    rows = []
    panel.execute(*args, verify=True, report=rows)
    path = tmp_path / "examples.tsv"
    path.write_text(panel.example_tsv(rows))
    totals = panel.execute(*args, verify=True, report=[], summarize_from=path)
    assert totals["traits_without_paired_leads"] == 1 and totals["lead_pairs"] == 2
    assert totals["examples"] == 0 and totals["native_seconds"] == 2
    assert "true" not in json.dumps(totals) and "false" not in json.dumps(totals)
    path.write_text(panel.example_tsv([rows[0], dict(rows[1], target_taxon_id=HUMAN)]))
    with pytest.raises(ValueError, match="differs from reconstruction"):
        panel.execute(*args, verify=True, report=[], summarize_from=path)
