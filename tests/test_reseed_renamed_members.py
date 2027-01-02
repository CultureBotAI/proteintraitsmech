"""A release can rename a family while its reviewed record keeps the same accession."""

import gzip
import json
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import go_hierarchy
import seed_interpro_members
import seed_panther


@pytest.mark.parametrize("source", ["hamap", "panther"])
@pytest.mark.parametrize("apply", [False, True], ids=["preview", "apply"])
def test_renamed_member_preserves_review(tmp_path, monkeypatch, capsys, source, apply):
    traits = tmp_path / "traits"
    xml = tmp_path / "interpro.xml.gz"
    xml.write_bytes(gzip.compress(b"<interprodb/>\n"))

    if source == "hamap":
        seeder = seed_interpro_members
        args = ["--db", "hamap"]
        raw = tmp_path / "hamap.jsonl"
        raw.write_text(json.dumps({"accession": "MF_00001", "name": "Original family",
                                   "type": "family", "integrated": None}) + "\n")
        monkeypatch.setattr(seeder, "TRAITS_DIR", traits)
        monkeypatch.setattr(seeder, "MEMBERS_DIR", tmp_path)
    else:
        seeder = seed_panther
        args = []
        raw = tmp_path / "families.tsv"
        raw.write_text("PTHR12345\tOriginal family\n")
        ontology = tmp_path / "go.obo"
        ontology.write_text("format-version: 1.2\n")
        monkeypatch.setattr(go_hierarchy, "GO_OBO", ontology)
        monkeypatch.setattr(seeder, "RAW", raw)
        monkeypatch.setattr(seeder, "OUT_DIR", traits / "sequence/family/panther")
    monkeypatch.setattr(seeder, "INTERPRO", xml)

    def run(*options):
        monkeypatch.setattr(sys, "argv", [seeder.__file__, *args, *options])
        assert seeder.main() == 0
        return capsys.readouterr().out

    run("--apply")
    path, = traits.rglob("*.yaml")
    record = yaml.safe_load(path.read_bytes())
    reviewed = {
        "definition": "A reviewed family definition.",
        "definition_source": "Independent review fixture",
        "mapping_status": "REVIEWED",
        "curation_history": [{"timestamp": "2026-12-01T12:00:00Z", "curator": "fixture",
                              "action": "Reviewed the family definition."}],
    }
    before = yaml.safe_dump({**record, **reviewed}, sort_keys=False).encode()
    path.write_bytes(before)
    raw.write_text(raw.read_text().replace("Original family", "Renamed family"))

    if apply:
        run("--force", "--apply")
        assert list(traits.rglob("*.yaml")) == [path]
        result = yaml.safe_load(path.read_bytes())
    else:
        result = yaml.safe_load(run("--force"))
        assert list(traits.rglob("*.yaml")) == [path]
        assert path.read_bytes() == before
    assert result["identifier"] == record["identifier"]
    assert result["label"] == "Renamed family"
    assert {key: result[key] for key in reviewed} == reviewed
