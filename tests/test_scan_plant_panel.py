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
    (out / "summary.json").write_text("{}")
    with pytest.raises(ValueError, match="differs from reconstruction"):
        panel.execute(*args, verify=True)


def test_control_miss_or_changed_sequence_fails():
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
        panel.metadata(table, {"P"}, {"P": {"sequence": "AA"}})
