"""Offline mixed-panel checks for the #1838 follow-up, 2026-12-19."""

import gzip
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from adhoc import scan_plant_panel as panel  # noqa: E402
from adhoc.compare_panel_psbx import compare  # noqa: E402
import pfam_isa_inputs as inputs  # noqa: E402
from pfam_isa_occurrence import SCHEMA  # noqa: E402
from test_enolase_specificity_panel import ACCESSION, NEGATIVE  # noqa: E402
from test_pfam_isa_hmmer import search_fixture  # noqa: E402


def test_schema_and_pinned_members_agree():
    traits = yaml.safe_load(SCHEMA.read_bytes())["enums"]["PfamPilotTrait"]["permissible_values"]
    assert set(traits) == {"Pfam:" + key.split(".")[0] for key in inputs.PILOT_MODELS}


@pytest.mark.parametrize("model", sorted(panel.NEW))
def test_new_mapping_matches_immutable_trait(tmp_path, monkeypatch, model):
    slug, pin = inputs.PILOT_MODELS[model]
    assert len(bytes.fromhex(pin)) == 32
    category = "domain" if model == "PF18240.9" else "family"
    path = f"data/traits/sequence/{category}/pfam/{slug}.yaml"
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    trait = yaml.safe_load(inputs._git_blob(ROOT, revision, path))
    name, = [s["synonym_text"] for s in trait["synonyms"] if s["synonym_type"] == "EXACT_SYNONYM"]
    fake = tmp_path / "profile.hmm"
    fake.write_text(f"HMMER3/f\nACC  {model}\nNAME  {name}\nALPH  amino\nLENG  2\nGA  9 8;\n//\n")
    with pytest.raises(ValueError, match="differs from pinned"):
        inputs.load_models(ROOT, revision, [fake])
    monkeypatch.setitem(inputs.PILOT_MODELS, model, (slug, panel.digest(fake)))
    (mapping, _), = inputs.load_models(ROOT, revision, [fake])
    assert mapping["trait_path"] == path and mapping["trait_id"] == trait["identifier"]


@pytest.mark.parametrize("kind", ["swiss", "tr", "isoform", "miss"])
def test_end_to_end_partition_and_replay(tmp_path, monkeypatch, kind):
    fixture = search_fixture(tmp_path, monkeypatch, hit=kind != "miss")
    source, out = tmp_path / "source", tmp_path / "result"
    source.mkdir()
    out.mkdir()
    fasta = fixture["raw_dir"].parent / "targets.fasta"
    (source / "unique.fasta").write_bytes(fasta.read_bytes())
    seq_digest = panel.sha(b"A" * 20)
    swiss = kind == "swiss"
    origin = panel.SWISS if swiss else "plant.fasta.gz"
    database = "tr" if kind == "tr" else "sp"
    version = "" if kind == "isoform" else "1"
    table = source / "accessions.tsv"
    table.write_text(
        "protein_id\trepresentative_id\tlength\tsequence_version\tsequence_sha256\tdatabase\tsource_files\n"
        f"{NEGATIVE}\t{NEGATIVE}\t20\t{version}\t{seq_digest}\t{database}\t{origin}\n"
        f"UniProtKB:P00002\t{NEGATIVE}\t20\t1\t{seq_digest}\ttr\tplant.fasta.gz\n"
    )
    plan = {key: fixture[key] for key in ("executable_sha256", "fasta_sha256")}
    plan["accessions_sha256"] = panel.digest(table)
    mapping = {"trait_id": "Pfam:PF03952", "model_accession": ACCESSION, "mapping_sha256": "1" * 64,
               "model_sha256": panel.sha(fixture["profile"]), "sequence_ga": 40.0, "domain_ga": 20.0}
    args = out, source, [(mapping, fixture["profile"])], fixture["targets"], plan, {}, fixture["executable"]
    summary = panel.execute(*args, verify=False)
    assert summary == panel.execute(*args, verify=True)
    info = summary["models"][ACCESSION]
    assert info["sequences"] == int(kind != "miss")
    assert info["accessions_including_aliases"] == (0 if kind == "miss" else 2)
    assert info["additional_sequences"] == int(kind in ("tr", "isoform"))
    assert info["isa_pairs"] == int(swiss)
    assert bool(summary["traits_gained_over_swiss"]) == (kind in ("tr", "isoform"))
    for name in ("evidence", "occurrences", "discovery"):
        with gzip.open(out / ACCESSION / f"{name}.jsonl.gz") as stream:
            rows = [json.loads(line) for line in stream]
        assert bool(rows) == (kind in ("tr", "isoform") if name == "discovery" else swiss)
        if name == "occurrences" and rows:
            assert {r["protein_id"] for r in rows} == {NEGATIVE}
        elif name != "occurrences" and rows:
            assert {r["run_id"] for r in rows} == {summary["run_id"]}
    if swiss:
        again = tmp_path / "repeat"
        repeated = panel.publish(again, args[1:])
        assert repeated["plan_sha256"] == summary["plan_sha256"]
        assert repeated["run_id"] != summary["run_id"]
        assert (out / ACCESSION / "occurrences.jsonl.gz").read_bytes() == (
            again / ACCESSION / "occurrences.jsonl.gz"
        ).read_bytes()
        (again / "orphan").mkdir()
        with pytest.raises(ValueError, match="unexpected or missing"):
            panel.execute(again, *args[1:], verify=True)
    (out / "summary.json").write_text("{}")
    with pytest.raises(ValueError, match="differs from reconstruction"):
        panel.execute(*args, verify=True)


def test_control_miss_fails():
    pins, expected = panel.control("psbx")
    (model, pid), = expected
    pin = pid, *pins[pid], expected[model, pid]
    with pytest.raises(ValueError, match="control domain mismatch"):
        panel.verify_control(pin, [], {})


def test_changed_panel_pin_fails_before_search(tmp_path):
    (tmp_path / "manifest.json").write_text("{}")
    with pytest.raises(ValueError, match="pinned"):
        panel.load_panel(tmp_path)


def test_alias_must_match_target_sequence(tmp_path):
    table = tmp_path / "table.tsv"
    table.write_text("representative_id\tlength\tsequence_sha256\nP\t2\tbad\n")
    with pytest.raises(ValueError, match="sequence differs"):
        panel.metadata(table, {"P"}, {"P": {"sequence": "AA"}}, panel.digest(table))


def test_changed_table_cannot_supply_alternate_review_flags(tmp_path):
    table = tmp_path / "accessions.tsv"
    table.write_text("database\ntr\n")
    checksum = panel.digest(table)
    table.write_text("database\nsp\n")
    with pytest.raises(ValueError, match="digest mismatch"):
        list(panel.accession_rows(table, checksum))


def test_failed_replay_never_publishes(tmp_path, monkeypatch):
    dest = tmp_path / "published"

    def fail_on_replay(stage, verify):
        assert not dest.exists()
        if verify:
            assert (stage / "plan.json").read_bytes()
            raise ValueError("replay failed")
        (stage / "plan.json").write_bytes(b"{}")

    monkeypatch.setattr(panel, "execute", fail_on_replay)
    with pytest.raises(ValueError, match="replay failed"):
        panel.publish(dest, ())
    assert not dest.exists()


def test_psbx_alias_comparison_and_version_check():
    rep = "UniProtKB:P00001"
    seq = panel.sha(b"AA")
    row = {"sequence_sha256": seq, "source_files": panel.SWISS, "database": "sp",
           "sequence_version": "1", "taxon_id": "NCBITaxon:1", "length": "2", "representative_id": rep}
    old = {acc: ("1", "1", ["AA"]) for acc in ["P00001", "P00002"]}
    current = {"UniProtKB:" + acc: dict(row, protein_id="UniProtKB:" + acc) for acc in old}
    args = [(acc, "1", 2, 1, 2) for acc in old], old, current, {(rep, seq, 2, 1, 2)}
    assert compare(*args) == {"exact_direct": 1, "exact_via_identical_sequence": 1}
    current[rep]["sequence_version"] = "2"
    with pytest.raises(ValueError, match="sequence identity differs"):
        compare(*args)
