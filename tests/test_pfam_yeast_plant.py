"""#1954 follow-up, 2026-12-28. Offline checks of the yeast and plant pilot catalogue."""

import hashlib
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
from adhoc import verify_yeast_plant_pfam as replay  # noqa: E402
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


def test_pilot_matches_curated_profile_identities():
    assert set(inputs.YEAST_PLANT_MODELS) == set(EXPECTED)
    assert builder.YEAST_PLANT == {model.split(".")[0] for model in EXPECTED}
    assert sum(len(v["lead_ids"]) for v in inputs.YEAST_PLANT_MODELS.values()) == 8
    for acc, (name, proteins) in EXPECTED.items():
        item = inputs.YEAST_PLANT_MODELS[acc]
        assert item["lead_ids"] == tuple("UniProtKB:" + pid for pid in proteins)
        assert inputs.PILOT_MODELS[acc] == (item["slug"], item["model_sha256"])
        assert (acc in inputs.FAMILY_MODELS) == (item["category"] == "family")
        path = f"data/traits/sequence/{item['category']}/pfam/{item['slug']}.yaml"
        raw = inputs._git_blob(ROOT, "HEAD", path)
        record = yaml.safe_load(raw)
        assert record["identifier"] == "Pfam:" + acc.split(".")[0]
        assert record["trait_category"] == "SEQ_" + item["category"].upper()
        assert any(s["synonym_type"] == "EXACT_SYNONYM" and s["synonym_text"] == name
                   for s in record["synonyms"])


def test_registry_is_restricted_to_pinned_leads_and_exact_sequences():
    pid = "UniProtKB:Q07541"
    acc = replay.CONTROL
    pin = inputs.YEAST_PLANT_MODELS[acc]
    target = dict(protein_id=pid, taxon_id="NCBITaxon:1", sequence_length=3,
                  sequence_version=2, sequence_sha256=hashlib.sha256(b"MST").hexdigest(),
                  reviewed_primary_nonfragment=True)
    model = dict(accession=acc, profile_sha256=pin["model_sha256"], trait_sha256=pin["trait_sha256"],
                 targets=[target])
    fasta = {pid: [b">sp|Q07541|TEST_YEAST Test OS=Test OX=1 PE=1 SV=2\n", b"MST\n"]}
    assert json.loads(replay.project(model, fasta))["sequence_sha256"] == target["sequence_sha256"]
    for bad in ([], [target, target], [target | {"protein_id": pid + "-1"}]):
        with pytest.raises(ValueError, match="catalogue drift"):
            replay.project(model | {"targets": bad}, fasta)
    for key in ("taxon_id", "sequence_version", "sequence_length", "sequence_sha256", "reviewed_primary_nonfragment"):
        with pytest.raises(ValueError, match="target drift"):
            replay.project(model | {"targets": [target | {key: None}]}, fasta)


def test_no_missing_extra_repeated_or_shifted_intervals_or_scores():
    native = dict(target_name="lead", alignment_from=2, alignment_to=11, hmm_from=1, hmm_to=10,
                  domain_score_bits="37.0", full_sequence_score_bits="39.5")
    expected = [dict(protein_id="lead", alignment_from="2", alignment_to="11", hmm_from="1", hmm_to="10",
                     domain_bits="37", sequence_bits="39.5")]
    rows = [{"native": native}]
    assert replay.compare(rows, expected) == 1
    for altered in ([], rows * 2, rows + [{"native": native | {"target_name": "extra"}}]):
        with pytest.raises(ValueError):
            replay.compare(altered, expected)
    for key in native:
        with pytest.raises(ValueError):
            replay.compare([{"native": native | {key: 0}}], expected)
    with pytest.raises(ValueError):
        replay.compare(rows, expected * 2)


def test_expansion_requires_control_and_verification_requires_receipt(monkeypatch, tmp_path):
    flags = ["replay", "rest", "--out", str(tmp_path), "--source", ".", "--fasta", ".", "--hmmsearch", "."]
    monkeypatch.setattr(sys, "argv", flags)
    with pytest.raises(ValueError, match="missing or unexpected digest"):
        replay.main()
    monkeypatch.setattr(sys, "argv", flags + ["--verify", "--control-sha256", "a" * 64, "--plan-sha256", "b" * 64])
    with pytest.raises(ValueError, match="original receipt digest"):
        replay.main()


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
