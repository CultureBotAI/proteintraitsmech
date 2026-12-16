"""Control comparison and native result replay using only synthetic scan output."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adhoc import verify_pfam_isa_control as verify  # noqa: E402
import pfam_isa_inputs as inputs  # noqa: E402
import test_pfam_isa_hmmer as hmmer_fixture  # noqa: E402
from test_enolase_specificity_panel import ANNOTATION, HIT_MAIN, HIT_ROW, HIT_TABLE, SCORED  # noqa: E402
from test_scan_pfam_isa import ACCESSION, _case  # noqa: E402


def test_expected_case_members_and_intervals():
    targets, psbx = verify.control("psbx")
    assert targets == {"UniProtKB:P51197": (1, "9c31295dc615b7f174143ecdcc1ecea8d9d9e387015304c2f01918bb6417e8c1")}
    assert psbx == {("PF06596.17", "UniProtKB:P51197"): [(1, 39, "65.9", 1, 39)]}
    _, canary = verify.control("canary")
    assert canary == {("PF00113.29", "UniProtKB:P06733"): [(143, 430, "497.3")]}
    targets, panel = verify.control("panel")
    assert len(targets) == 5 and len(panel) == 10
    assert sum(len(domains) for domains in panel.values()) == 4
    assert sum(not domains for domains in panel.values()) == 6
    targets, luciferase = verify.control("luciferase")
    assert list(targets) == ["UniProtKB:O77206"]
    assert [pair[:2] for pair in luciferase["PF10285.15", "UniProtKB:O77206"]] == [
        (191, 486), (568, 863), (944, 1239),
    ]


def test_control_replays_bounds_score_and_installed_index(tmp_path, monkeypatch):
    output = tmp_path / "test-generation"
    _case(tmp_path, monkeypatch)(output, "--apply")
    pid = "UniProtKB:P00001"
    pins = {pid: (1, hashlib.sha256(b"A" * 20).hexdigest())}
    wanted = {(ACCESSION, pid): [(2, 7, "22.0")]}
    monkeypatch.setattr(verify, "control", lambda _: (pins, wanted))
    summary = verify.verify_control("synthetic", output)
    assert summary["run_id"] == json.loads((output / "manifest.json").read_bytes())["run_id"]
    assert summary["occurrence_ids"] == [verify.rows(output / "index.jsonl.gz")[0]["occurrence_id"]]
    wanted[ACCESSION, pid] = [(2, 7, "20.0")]
    with pytest.raises(ValueError, match="domain bits"):
        verify.verify_control("synthetic", output)
    wanted[ACCESSION, pid] = [(2, 7, "22.0")]
    (output / "index.jsonl.gz").write_bytes(b"bad")
    with pytest.raises(ValueError, match="reconstruction"):
        verify.verify_control("synthetic", output)


def _psbx_case(tmp_path, monkeypatch, **taxon_changes):
    # Keep the production taxon and span checks, but use the tiny synthetic scan.
    launch = _case(tmp_path, monkeypatch)
    registry = tmp_path / "registry.jsonl"
    target = json.loads(registry.read_text())
    target.update(taxon_id="NCBITaxon:2787", taxon_label="Porphyra purpurea")
    target.update(taxon_changes)
    registry.write_text(inputs.canonical_json(target) + "\n")
    pid = target["protein_id"]
    pins = {pid: (1, target["sequence_sha256"])}
    domains = [(2, 7, "22.0", 1, 6)]
    monkeypatch.setattr(verify, "control", lambda _: (pins, {(ACCESSION, pid): domains}))
    output = tmp_path / "psbx"
    launch(output, "--apply")
    return output, domains


def test_psbx_replays_and_checks_native_model_span(tmp_path, monkeypatch):
    output, domains = _psbx_case(tmp_path, monkeypatch)
    assert verify.verify_control("psbx", output)["counts"]["occurrences"] == 1
    domains[0] = (2, 7, "22.0", 2, 6)
    with pytest.raises(ValueError, match="model spans"):
        verify.verify_control("psbx", output)


@pytest.mark.parametrize(("field", "value"), [
    ("taxon_id", "NCBITaxon:2788"), ("taxon_label", "Pyropia yezoensis"),
])
def test_psbx_rejects_mislabeled_taxon(tmp_path, monkeypatch, field, value):
    output, _ = _psbx_case(tmp_path, monkeypatch, **{field: value})
    with pytest.raises(ValueError, match="frozen red-algal taxon"):
        verify.verify_control("psbx", output)


def test_zein_control_pins_one_family_pair_and_two_model_spans():
    pins, expected = verify.control("zein")
    pid = "UniProtKB:P02859"
    assert pins == {pid: (1, "71873aff92383572461c6a58978c671f5de9ff32bbbac1b2c0b736c6ecfbc41f")}
    assert expected == {("PF01559.22", pid): [(23, 146, "172.9", 1, 133),
                                               (147, 234, "124.4", 159, 246)]}


def test_zein_control_rejects_different_installed_cohort(tmp_path, monkeypatch):
    output = tmp_path / "other-control"
    _case(tmp_path, monkeypatch)(output, "--apply")
    with pytest.raises(ValueError, match="frozen sequence identity"):
        verify.verify_control("zein", output)


@pytest.fixture
def zein_generation(tmp_path, monkeypatch):
    # Exercise native replay and the scientific checker with a tiny two-span model.
    # The real Pfam member and Swiss-Prot sequence pins are exercised by the M5 canary.
    annotations = (
        "1 ! 22.0 0.0 1e-06 2e-06 1 3 [. 2 7 .. 1 8 [. 0.97\n"
        "   2 ! 21.0 0.0 1e-06 2e-06 4 6 .] 10 15 .. 9 16 .. 0.97"
    )
    two_domains = SCORED.replace("1.1 1", "2.0 2")
    main = HIT_MAIN.replace(SCORED, two_domains).replace(ANNOTATION, annotations)
    monkeypatch.setattr(hmmer_fixture, "HIT_MAIN", main)
    first = HIT_ROW.replace("1 1 1e-06", "1 2 1e-06").replace("1 6 2 7", "1 3 2 7")
    second = (HIT_ROW.replace("1 1 1e-06", "2 2 1e-06")
              .replace("22.0", "21.0")
              .replace("1 6 2 7 1 8", "4 6 10 15 9 16"))
    monkeypatch.setattr(hmmer_fixture, "HIT_TABLE", HIT_TABLE.replace(HIT_ROW, first + "\n" + second))
    launch = _case(tmp_path, monkeypatch)
    registry = tmp_path / "registry.jsonl"
    target = json.loads(registry.read_text())
    target.update(taxon_id="NCBITaxon:4577", taxon_label="Zea mays")
    registry.write_text(inputs.canonical_json(target) + "\n")
    pair = (ACCESSION, target["protein_id"])
    pins = {target["protein_id"]: (1, target["sequence_sha256"])}
    expected = {pair: [(2, 7, "22.0", 1, 3), (10, 15, "21.0", 4, 6)]}
    monkeypatch.setattr(verify, "control", lambda _: (pins, expected))
    model_digest = hashlib.sha256((tmp_path / f"{ACCESSION}.hmm").read_bytes()).hexdigest()
    monkeypatch.setattr(verify, "ZEIN_MODEL_SHA256", model_digest)

    output = tmp_path / "original"
    launch(output, "--apply")
    return launch, output, expected, pair


def test_zein_checks_both_native_spans_and_model_digest(zein_generation, monkeypatch):
    _, output, expected, pair = zein_generation
    assert verify.verify_control("zein", output)["counts"]["occurrences"] == 2
    expected[pair][1] = (10, 15, "21.0", 3, 6)
    with pytest.raises(ValueError, match="model spans"):
        verify.verify_control("zein", output)
    monkeypatch.setattr(verify, "ZEIN_MODEL_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="zein model"):
        verify.verify_control("zein", output)


def test_zein_control_replays_a_revised_catalogue(zein_generation, tmp_path, monkeypatch):
    launch, output, _, _ = zein_generation
    # An unrelated change to the catalogue changes its receipt and mapping ID.
    # The HMM, its scientific expectation and both native coordinates remain valid.
    git_blob = inputs._git_blob

    def revised_blob(repo, revision, path):
        blob = git_blob(repo, revision, path)
        return blob + b"\n# Independent catalogue maintenance\n" if path == inputs.CATALOGUE else blob

    monkeypatch.setattr(inputs, "_git_blob", revised_blob)
    revised = tmp_path / "revised"
    launch(revised, "--apply")
    original_model = json.loads((output / "plan.json").read_text())["models"][0]
    revised_model = json.loads((revised / "plan.json").read_text())["models"][0]
    assert original_model["mapping_sha256"] != revised_model["mapping_sha256"]
    assert verify.verify_control("zein", revised)["counts"]["hit_targets"] == 1


@pytest.mark.parametrize(("field", "value"), [("taxon_id", "NCBITaxon:4558"), ("taxon_label", "Sorghum bicolor")])
def test_zein_control_rejects_mislabeled_taxon(zein_generation, tmp_path, field, value):
    launch, _, _, _ = zein_generation
    registry = tmp_path / "registry.jsonl"
    row = json.loads(registry.read_text())
    row[field] = value
    registry.write_text(inputs.canonical_json(row) + "\n")
    output = tmp_path / "other-taxon"
    launch(output, "--apply")
    with pytest.raises(ValueError, match="frozen maize taxon"):
        verify.verify_control("zein", output)
