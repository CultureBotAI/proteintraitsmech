"""Protect the input, idempotence and assay identity of the ACTN1 pilot editor."""

import hashlib
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import curate_actn1_calcium_affinity as editor
from record_io import append_to_section, extract_block, replace_block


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
    measurement, mutant = record["experimental_binding_affinities"]
    assert (measurement["target_protein_id"], measurement["partner_id"]) == (
        "UniProtKB:P12814", "CHEBI:29108",
    )
    assert (measurement["value"], measurement["unit"], measurement["replicates"]) == (
        104.2, "MICROMOLAR", 7,
    )
    assert measurement["uncertainty"]["value"] == 15.4
    assert measurement["evidence"]["reference"] == "DOI:10.1038/srep27383"
    assert (mutant["value"], mutant["unit"], mutant["replicates"]) == (82.2, "MICROMOLAR", 8)
    assert (mutant["uncertainty"]["kind"], mutant["uncertainty"]["value"]) == ("SD", 12.9)
    assert "D800A" in mutant["target_material"] and "3d" in mutant["source_locator"]
    assert "PDB:2N8Y" not in mutant["evidence"]["notes"]
    for row in (measurement, mutant):
        params = {p["name"]: p["value"] for p in row["assay_parameters"]}
        assert "2 or 4 µL" in params["injection_volume"]
        assert "Usually 5 minutes" in params["injection_interval"]
        assert "1.5 mM DTT" in row["limitations"]
    assert [entry["llm_assisted"] for entry in record["curation_history"]] == [True, True]
    stripped = installed.replace(extract_block(installed, "experimental_binding_affinities"), "")
    stripped = stripped.replace(extract_block(installed, "curation_history"), "")
    assert stripped == (
        original.replace("mapping_status: SEEDED", "mapping_status: PROPOSED")
    )
    assert editor.main(["--apply"]) == 0
    assert path.read_text() == installed

    # Replay from the prior release of this editor. Only its exact pinned bytes
    # are authorized for the update to a PROPOSED record.
    prior = append_to_section(stripped, "experimental_binding_affinities",
                              yaml.safe_dump({"experimental_binding_affinities": [measurement]}))
    prior = append_to_section(prior, "curation_history", editor.HISTORY)
    monkeypatch.setattr(editor, "WT_ONLY_SHA256", hashlib.sha256(prior.encode()).hexdigest())
    path.write_text(prior + "# unrelated curation\n")
    with pytest.raises(SystemExit):
        editor.main(["--apply"])
    assert path.read_text().endswith("# unrelated curation\n")
    path.write_text(prior)
    assert editor.main(["--apply"]) == 0
    assert path.read_text() == installed

    partial = replace_block(installed, "curation_history", "")
    path.write_text(partial)
    with pytest.raises(SystemExit):
        editor.main(["--apply"])
    assert path.read_text() == partial
