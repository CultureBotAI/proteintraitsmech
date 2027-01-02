import hashlib
import importlib
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
repair = importlib.import_module("repair_example_taxa")


def test_only_the_merged_example_changes(tmp_path, monkeypatch, capsys):
    table = tmp_path / "merged.tsv"
    table.write_text("old_taxon_id\tcurrent_taxon_id\nNCBITaxon:12\tNCBITaxon:34\n")
    monkeypatch.setattr(repair, "TABLE_SHA256", hashlib.sha256(table.read_bytes()).hexdigest())
    path = tmp_path / "example.yaml"
    text = """identifier: Pfam:PF00001
label: example
definition: NCBITaxon:12 stays in the source text.
trait_axis: SEQUENCE
trait_category: SEQ_DOMAIN
term_kind: CLASS
canonical_examples:
- protein_id: UniProtKB:P12345
  protein_label: first
  taxon_id: NCBITaxon:12
  note: 'Source: example'
- protein_id: UniProtKB:P12346
  protein_label: second
  taxon_id: NCBITaxon:3470597
  note: unchanged
"""
    path.write_text(text)
    args = [str(table), str(path)]
    repair.main(args)
    assert path.read_text() == text
    log = capsys.readouterr().out
    assert "NCBITaxon:12" in log and "NCBITaxon:34" in log and "NCBITaxon:3470597" in log
    repair.main([*args, "--apply"])
    edited = path.read_text()
    expected = yaml.safe_load(text)
    example = expected["canonical_examples"][0]
    example["taxon_id"] = "NCBITaxon:34"
    example["note"] += " Source taxon ID before NCBI merge: NCBITaxon:12."
    assert yaml.safe_load(edited) == expected
    repair.main([*args, "--apply"])
    assert path.read_text() == edited
    table.write_text(table.read_text() + "NCBITaxon:12\tNCBITaxon:56\n")
    with pytest.raises(SystemExit):
        repair.main([*args, "--apply"])
    assert path.read_text() == edited
