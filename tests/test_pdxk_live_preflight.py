"""CI routing for the single native PDXK replay. The source fetcher tests its own transport."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import check_pdxk_live as live  # noqa: E402
from grounding_registry_layout import shard_name  # noqa: E402


@pytest.mark.parametrize(
    "path",
    [
        "/etc/passwd",
        "../data/traits/input.yaml",
        "https://host.example/test.yaml",
        "--pdxk-source-root",
        "data/private/test.yaml",
    ],
)
def test_installed_wrapper_accepts_only_repository_trait_paths(path):
    with pytest.raises(ValueError):
        live.validator_args([live.VALIDATOR, "--allow-missing", path], ROOT)
    assert live.validator_args([live.VALIDATOR], ROOT) == []
    trait = "data/traits/structure/metal_site/metal-binding-site.yaml"
    assert live.validator_args([live.VALIDATOR, "--allow-missing", trait], ROOT) == [
        "--allow-missing",
        trait,
    ]


def test_workflow_fetches_only_for_original_installed_evidence(tmp_path):
    part = tmp_path / live.EVIDENCE / shard_name(live.NATIVE_EVIDENCE)
    part.parent.mkdir(parents=True)
    assert not live.native_installed(tmp_path)
    part.write_text(json.dumps({"evidence_id": "another", "comment": live.NATIVE_EVIDENCE}) + "\n")
    assert not live.native_installed(tmp_path)
    with part.open("a") as stream:
        stream.write(json.dumps({"evidence_id": live.NATIVE_EVIDENCE}) + "\n")
    assert live.native_installed(tmp_path)


def test_unavailable_fetch_discards_all_transient_work(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(live, "prepare_sparse", lambda path: path.mkdir())
    monkeypatch.setattr(live, "restore_selected_target", lambda path: None)

    def unavailable(argv, **options):
        assert Path(argv[2]).name == "fetch_pdxk_native_receipts.py"
        assert argv[-1] == "--runner-temp"
        destination = Path(argv[-2])
        assert destination.is_relative_to(tmp_path) and not destination.exists()
        assert options["stdout"] == options["stderr"] == subprocess.DEVNULL
        raise subprocess.CalledProcessError(2, argv)

    monkeypatch.setattr(subprocess, "run", unavailable)
    with pytest.raises(subprocess.CalledProcessError):
        live.main([])
    assert not list(tmp_path.iterdir())


def test_installed_mode_validates_after_stage_removed(tmp_path, monkeypatch):
    stage = tmp_path / "checkout" / live.STAGE
    stage.mkdir(parents=True)
    # Exercise path plumbing; native scientific replay is tested with the full pinned inputs.
    (stage / "resolved.jsonl").write_bytes(b"test-only path marker")
    roots = [tmp_path / name for name in ("sources", "receipts")]

    approval = tmp_path / "independently-pinned.tsv"
    monkeypatch.setattr(
        live, "materialize_registered_review", lambda area, ledger: (approval, "a" * 64)
    )

    def validate(argv, **options):
        assert argv[2:] == [live.VALIDATOR, "--out", live.os.devnull, "--quiet"]
        assert not stage.exists()
        assert options["env"]["PDXK_VERIFIED_APPROVAL_LEDGER"] == str(approval)
        assert options["env"]["PDXK_VERIFIED_APPROVAL_SHA256"] == "a" * 64
        assert options["env"]["PDXK_VERIFIED_SOURCE_ROOT"] == str(roots[0])
        assert options["env"]["PDXK_VERIFIED_RECEIPT_ROOT"] == str(roots[1])
        ledger = Path(options["env"]["PDXK_VERIFIED_RESOLUTION_LEDGER"])
        assert ledger.read_bytes() == b"test-only path marker"
        return subprocess.CompletedProcess(argv, 1)

    monkeypatch.setattr(subprocess, "run", validate)
    assert live.validate_installed(tmp_path, stage, *roots, []) == 1
