"""Protect the input, idempotence and assay identity of the ACTN1 pilot editor."""

import hashlib
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import curate_actn1_calcium_affinity as editor
from record_io import replace_block


def test_apply_once_without_rewriting_other_fields(tmp_path, monkeypatch):
    path = tmp_path / "go0005509.yaml"
    original = (
        'identifier: GO:0005509\nlabel: "calcium ion binding"  # retain formatting\n'
        'trait_axis: FUNCTION\nmapping_status: SEEDED\nlicense: CC-BY 4.0\n'
    )
    path.write_text(original)
    monkeypatch.setattr(editor, "TARGET", path)
    monkeypatch.setattr(editor, "INPUT_SHA256", hashlib.sha256(original.encode()).hexdigest())

    assert editor.main([]) == 0
    assert path.read_text() == original
    assert editor.main(["--apply"]) == 0
    installed = path.read_text()
    record = yaml.safe_load(installed)
    assert record["mapping_status"] == "PROPOSED"
    [measurement] = record["experimental_binding_affinities"]
    assert (measurement["target_protein_id"], measurement["partner_id"]) == (
        "UniProtKB:P12814", "CHEBI:29108",
    )
    assert (measurement["value"], measurement["unit"], measurement["replicates"]) == (
        104.2, "MICROMOLAR", 7,
    )
    assert measurement["uncertainty"]["value"] == 15.4
    assert measurement["evidence"]["reference"] == "DOI:10.1038/srep27383"
    assert record["curation_history"][0]["llm_assisted"] is True
    assert installed.replace(editor.OBSERVATION, "").replace(editor.HISTORY, "") == (
        original.replace("mapping_status: SEEDED", "mapping_status: PROPOSED")
    )
    assert editor.main(["--apply"]) == 0
    assert path.read_text() == installed

    partial = replace_block(installed, "curation_history", "")
    path.write_text(partial)
    with pytest.raises(SystemExit):
        editor.main(["--apply"])
    assert path.read_text() == partial
