"""Portable replay of the one real O00764 generation and its failure boundaries."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pdxk_fetch_generation as generation  # noqa: E402
import stage_pdxk_site_canary as canary  # noqa: E402


@pytest.fixture
def stage(tmp_path, monkeypatch):
    # Reanchor native v2 paths to a clean disposable checkout.
    root = tmp_path.resolve()
    monkeypatch.setattr(generation.fetch, "REPO_ROOT", root)
    monkeypatch.setattr(generation.fetch, "DEFAULT_OUT_DIR", root / "reports/uniprot-grounding")
    directory = root / generation.STAGE_PATH
    directory.mkdir(parents=True)
    shutil.copyfile(generation.CAPTURE_DIR / generation.PLAN, directory / generation.PLAN)
    return directory


def test_capture_pins_actual_rest_generation():
    items = generation._capture_bundle(generation.CAPTURE_DIR)
    receipt = json.loads(items["fetch-receipt.json"].raw)
    assert receipt["acquisition_mode"] == "UNIPROT_REST"
    assert receipt["network_action_performed"] is True
    assert receipt["request_count"] == receipt["target_count"] == 1
    assert receipt["response_rows"][0]["response_status"] == 200
    assert receipt["observed_uniprot_release"] == "2026_04"
    assert json.loads(items["fetched-protein.jsonl"].raw)["protein_id"] == "UniProtKB:O00764"


@pytest.mark.parametrize(
    "name", ["manifest.json", "selector.json", *generation.OUTPUTS.values(), generation.PLAN]
)
def test_corrupt_capture_rejected_before_install(tmp_path, stage, name):
    directory = tmp_path.resolve() / "capture"
    shutil.copytree(generation.CAPTURE_DIR, directory)
    path = directory / name
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="digest mismatch"):
        generation.install_generation(stage, directory)
    assert list(stage.iterdir()) == [stage / generation.PLAN]


def test_manifest_cannot_supply_another_filename(tmp_path, stage, monkeypatch):
    directory = tmp_path.resolve() / "capture"
    shutil.copytree(generation.CAPTURE_DIR, directory)
    manifest = directory / "manifest.json"
    obj = json.loads(manifest.read_bytes())
    obj["files"]["../elsewhere"] = obj["files"].pop("fetch-blocked.tsv")
    manifest.write_text(json.dumps(obj) + "\n")
    # Exercise the allowlist independently of the outer immutable pin.
    monkeypatch.setattr(
        generation, "MANIFEST_SHA256", hashlib.sha256(manifest.read_bytes()).hexdigest()
    )
    with pytest.raises(ValueError, match="unexpected files"):
        generation.install_generation(stage, directory)


def test_different_plan_or_selection_cannot_install_any_outputs(stage):
    plan_path = stage / generation.PLAN
    original = plan_path.read_bytes()
    plan_path.write_bytes(original + b"\n")
    with pytest.raises(ValueError, match="request plan"):
        generation.install_generation(stage)
    plan_path.write_bytes(original)
    (stage / "selected.jsonl").write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="selected.jsonl"):
        generation.install_generation(stage)
    assert not any((stage / filename).exists() for filename in generation.OUTPUTS.values())


@pytest.fixture
def selected_stage(stage):
    source = os.environ.get("PDXK_REPLAY_SELECTION_DIR")
    if not source:
        pytest.skip("exact private PDXK selector and selected candidate required")
    for name in ("selector.json", "selected.jsonl"):
        shutil.copyfile(Path(source) / name, stage / name)
    return stage


def test_real_installed_generation_is_idempotent_and_corruption_is_explicit(
    selected_stage, monkeypatch
):
    stage = selected_stage
    # Interrupt the real native install after the first registry lands.
    replace = generation.fetch._atomic_replace_bound

    def interrupt(output, raw, *, phase):
        if phase == "membership_registry":
            raise OSError("interrupted")
        return replace(output, raw, phase=phase)

    with monkeypatch.context() as scoped:
        scoped.setattr(generation.fetch, "_atomic_replace_bound", interrupt)
        with pytest.raises(ValueError, match="interrupted"):
            generation.install_generation(stage)
    partial = json.loads((stage / "fetch-receipt.json").read_bytes())
    assert partial["generation_pending"] is True
    assert (stage / "fetched-protein.jsonl").is_file()
    assert not (stage / "fetched-memberships.jsonl").exists()
    generation.preflight_generation(stage)
    generation.install_generation(stage)
    captures = generation._capture_bundle(generation.CAPTURE_DIR)
    for name, artifact in captures.items():
        assert (stage / name).read_bytes() == artifact.raw
    times = {name: (stage / name).stat().st_mtime_ns for name in captures}
    generation.install_generation(stage)
    assert times == {name: (stage / name).stat().st_mtime_ns for name in captures}
    (stage / "fetched-protein.jsonl").write_bytes(b"drift\n")
    with pytest.raises(ValueError, match="protein_registry"):
        generation.install_generation(stage)
    assert (stage / "fetched-protein.jsonl").read_bytes() == b"drift\n"

    receipt = stage / "fetch-receipt.json"
    receipt.write_bytes(b"{}\n")
    with pytest.raises(ValueError, match="installed PDXK fetch receipt"):
        generation.install_generation(stage)
    assert receipt.read_bytes() == b"{}\n"

    plan = json.loads(captures[generation.PLAN].raw)
    intended = json.loads(captures[receipt.name].raw)["receipt_id"]
    pending = generation.fetch._generation_pending_marker(plan=plan, intended_receipt_id=intended)
    receipt.write_text(generation.fetch._canonical_json(pending) + "\n")
    generation.install_generation(stage)
    assert receipt.read_bytes() == captures[receipt.name].raw


@pytest.mark.parametrize("marker", ["null", "kind only", "wrong plan", "wrong receipt", "none"])
def test_bad_boundary_preserves_partial_evidence_on_retry(stage, monkeypatch, marker):
    plan = json.loads((stage / generation.PLAN).read_bytes())
    expected = json.loads((generation.CAPTURE_DIR / "fetch-receipt.json").read_bytes())
    receipt = stage / "fetch-receipt.json"
    if marker == "null":
        receipt.write_bytes(b"null\n")
    elif marker == "kind only":
        receipt.write_text(json.dumps({"kind": generation.fetch.PENDING_KIND}) + "\n")
    elif marker != "none":
        if marker == "wrong plan":
            plan["request_plan_id"] = "uniprot-registry-fetch-plan:" + "0" * 64
        intended = expected["receipt_id"] if marker == "wrong plan" else "different-receipt"
        pending = generation.fetch._generation_pending_marker(
            plan=plan, intended_receipt_id=intended
        )
        receipt.write_text(generation.fetch._canonical_json(pending) + "\n")
    (stage / "fetched-protein.jsonl").write_bytes(b"partial\n")
    _assert_retry_preserves_generation(stage, monkeypatch)


def _assert_retry_preserves_generation(stage, monkeypatch):
    def contents():
        return {f.name: f.read_bytes() for f in stage.iterdir() if f.name != ".lock"}

    original = contents()
    monkeypatch.setattr(canary, "STAGE", stage)
    monkeypatch.setattr(
        canary, "read_reference", lambda: pytest.fail("retry passed a broken receipt")
    )
    assert canary.main(["--evidence-dir", str(stage.parent), "--apply"]) == 2
    assert contents() == original


@pytest.mark.parametrize(
    "missing",
    [
        "request-plan.json",
        "selected.jsonl",
        "selector.json",
        "fetched-protein.jsonl",
        "fetched-memberships.jsonl",
        "fetch-blocked.tsv",
        "fetch-receipt.json",
    ],
)
def test_missing_bound_input_or_output_is_preserved_on_completed_retry(
    selected_stage, monkeypatch, missing
):
    stage = selected_stage
    generation.install_generation(stage)
    generation.preflight_generation(stage)
    (stage / missing).unlink()
    _assert_retry_preserves_generation(stage, monkeypatch)
