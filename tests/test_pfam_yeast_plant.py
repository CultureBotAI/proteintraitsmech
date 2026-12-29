"""#1954 follow-up, 2026-12-28. Offline checks of the yeast and plant pilot catalogue."""

import hashlib
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from adhoc import audit_pfam_isa_coverage as published  # noqa: E402
from adhoc import build_plant_pfam_catalogue as builder  # noqa: E402
from adhoc import scan_plant_panel as panel  # noqa: E402
import pfam_isa_inputs as inputs  # noqa: E402

EXPECTED = {
    "PF28697.1": ("DGAT3_N", ("I1MRZ6", "K7LZ65", "Q9C5W0")),
    "PF28735.1": ("UQCR11", ("P48505", "Q94K78")),
    "PF30011.1": ("EXP1", ("Q07541",)),
    "PF30240.1": ("CIM1", ("Q12219",)),
    "PF30744.1": ("Pex17", ("P40155",)),
}


def test_pilot_matches_current_records_and_keeps_published_evidence_separate():
    assert set(inputs.YEAST_PLANT_MODELS) == set(EXPECTED)
    assert builder.YEAST_PLANT == {model.split(".")[0] for model in EXPECTED}
    assert "yeast-plant" not in published.EXAMPLES
    assert sum(len(v["lead_ids"]) for v in inputs.YEAST_PLANT_MODELS.values()) == 8
    for acc, (name, proteins) in EXPECTED.items():
        item = inputs.YEAST_PLANT_MODELS[acc]
        assert item["lead_ids"] == tuple("UniProtKB:" + pid for pid in proteins)
        assert inputs.PILOT_MODELS[acc] == (item["slug"], item["model_sha256"])
        assert (acc in inputs.FAMILY_MODELS) == (item["category"] == "family")
        path = f"data/traits/sequence/{item['category']}/pfam/{item['slug']}.yaml"
        raw = inputs._git_blob(ROOT, "HEAD", path)
        assert hashlib.sha256(raw).hexdigest() == item["trait_sha256"]
        record = yaml.safe_load(raw)
        assert record["identifier"] == "Pfam:" + acc.split(".")[0]
        assert record["trait_category"] == "SEQ_" + item["category"].upper()
        assert any(s["synonym_type"] == "EXACT_SYNONYM" and s["synonym_text"] == name
                   for s in record["synonyms"])
        assert not record.get("canonical_examples")


def test_distinct_catalogue_binding():
    models = [({"model_accession": acc}, b"") for acc in EXPECTED]
    pins = {"yeast_plant_catalogue_sha256": inputs.YEAST_PLANT_CATALOGUE_SHA256}
    assert panel.catalogue_pins(models) == pins
    assert panel.cohort_name(pins) == "yeast-plant"
    with pytest.raises(ValueError, match="separately"):
        panel.catalogue_pins(models + [({"model_accession": "PF06596.17"}, b"")])


@pytest.mark.parametrize("requested", [
    ["PF30011"], sorted(builder.YEAST_PLANT), ["PF30240"], ["PF30011", "PF30011"],
    ["PF30011", "PF28735"], [*sorted(builder.YEAST_PLANT), "PF00001"],
])
def test_builder_scope(tmp_path, monkeypatch, capsys, requested):
    candidates = {key: {"names": ["test"], "sha256": "a" * 64, "proteins": ["UniProtKB:Q07541"],
                        "path": f"data/traits/sequence/family/pfam/test-{key.lower()}.yaml"}
                  for key in builder.YEAST_PLANT | {"PF00001"}}
    source = tmp_path / "leads.json"
    source.write_text(json.dumps({"candidates": candidates}))
    monkeypatch.setattr(builder, "ALL_TAXA_SHA256", hashlib.sha256(source.read_bytes()).hexdigest())
    monkeypatch.setattr(builder, "inventory", lambda _, ids: {
        key: (key + ".1", "b" * 64, "test", "", "") for key in ids
    })
    args = ["builder", str(source), "unused", "--cohort", "yeast-plant", *requested]
    monkeypatch.setattr(sys, "argv", args)
    if requested == ["PF30011"] or requested == sorted(builder.YEAST_PLANT):
        builder.main()
        rows = capsys.readouterr().out.splitlines()
        assert [r.split(".")[0] for r in rows[1:]] == requested
    else:
        with pytest.raises(ValueError):
            builder.main()
    args[4] = "all-taxa"
    with pytest.raises(ValueError, match="multiple distinct|distinct eligible"):
        builder.main()
