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
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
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

    monkeypatch.setenv("PDXK_VERIFIED_APPROVAL_LEDGER", "external-review")
    monkeypatch.setenv("PDXK_VERIFIED_APPROVAL_SHA256", "a" * 64)

    def validate(argv, **options):
        assert argv[2:] == [live.VALIDATOR, "--out", live.os.devnull, "--quiet"]
        assert not stage.exists()
        assert "PDXK_VERIFIED_APPROVAL_LEDGER" not in options["env"]
        assert "PDXK_VERIFIED_APPROVAL_SHA256" not in options["env"]
        assert options["env"]["PDXK_VERIFIED_SOURCE_ROOT"] == str(roots[0])
        assert options["env"]["PDXK_VERIFIED_RECEIPT_ROOT"] == str(roots[1])
        ledger = Path(options["env"]["PDXK_VERIFIED_RESOLUTION_LEDGER"])
        assert ledger.read_bytes() == b"test-only path marker"
        return subprocess.CompletedProcess(argv, 1)

    monkeypatch.setattr(subprocess, "run", validate)
    assert live.validate_installed(tmp_path, stage, *roots, []) == 1


def test_live_installed_reconstruction_must_equal_the_released_original(tmp_path):
    from qualifying_resolution import RELEASED_NATIVE_RESOLUTION

    rebuilt = tmp_path / "rebuilt.jsonl"
    rebuilt.write_bytes(RELEASED_NATIVE_RESOLUTION.read_bytes())
    live.verify_published_selection(rebuilt)
    rebuilt.write_bytes(rebuilt.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="live source replay differs"):
        live.verify_published_selection(rebuilt)


@pytest.mark.parametrize(
    "repository,event,ref,permitted",
    [
        ("CultureBotAI/proteintraitsmech", "push", "refs/heads/feat/pdxk-public-preflight", True),
        ("CultureBotAI/proteintraitsmech", "workflow_dispatch", "refs/heads/main", True),
        ("CultureBotAI/proteintraitsmech", "pull_request", "refs/pull/42/merge", False),
        ("CultureBotAI/proteintraitsmech", "pull_request_target", "refs/heads/main", False),
        ("another/proteintraitsmech", "push", "refs/heads/main", False),
        ("CultureBotAI/proteintraitsmech", "workflow_dispatch", "refs/heads/unreviewed", False),
        (
            "CultureBotAI/proteintraitsmech",
            "merge_group",
            "refs/heads/gh-readonly-queue/main",
            False,
        ),
        (
            "CultureBotAI/proteintraitsmech",
            "merge_group",
            "refs/heads/gh-readonly-queue/main/pr-42-demo",
            True,
        ),
    ],
)
def test_hosted_native_policy_and_fail_closed_installed_gate(
    monkeypatch, repository, event, ref, permitted
):
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_REF", ref)
    monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)
    assert (live.native_execution_mode() == "live") is permitted
    if not permitted:
        monkeypatch.delenv("RUNNER_TEMP", raising=False)
        monkeypatch.setattr(live, "native_installed", lambda repo: True)
        assert live.main([live.VALIDATOR]) == 1
        assert live.main([]) == 1


@pytest.mark.parametrize(
    "head,base,mode",
    [
        ("CultureBotAI/proteintraitsmech", "CultureBotAI/proteintraitsmech", "live"),
        ("fork/proteintraitsmech", "CultureBotAI/proteintraitsmech", "offline"),
        ("CultureBotAI/proteintraitsmech", "other/project", "denied"),
    ],
)
def test_pull_request_source_replay_is_scoped_to_upstream(tmp_path, monkeypatch, head, base, mode):
    event_file = tmp_path / "event.json"
    event_file.write_text(
        json.dumps(
            {
                "number": 42,
                "pull_request": {
                    "head": {"repo": {"full_name": head}},
                    "base": {"repo": {"full_name": base}},
                },
            }
        )
    )
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", "CultureBotAI/proteintraitsmech")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_REF", "refs/pull/42/merge")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
    assert live.native_execution_mode() == mode
    if mode == "offline":
        monkeypatch.setattr(live, "native_installed", lambda _: True)
        monkeypatch.setenv("PDXK_VERIFIED_SOURCE_ROOT", "untrusted input")

        def validate(args, **options):
            assert args[2:] == [live.VALIDATOR]
            assert not set(options["env"]).intersection(live.REPLAY_ENV)
            return subprocess.CompletedProcess(args, 1)

        monkeypatch.setattr(subprocess, "run", validate)
        assert live.main([]) == 1
        assert live.main([live.VALIDATOR]) == 1


def test_workflow_places_native_fetch_only_in_trusted_ref_job():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/pdxk-public-preflight.yml").read_text())
    events = workflow.get("on", workflow.get(True))
    assert set(events["push"]["branches"]) == {"main", "feat/pdxk-public-preflight"}
    assert "pull_request" in events and "pull_request_target" not in events
    jobs = workflow["jobs"]
    assert not any("check_pdxk_live.py" in s.get("run", "") for s in jobs["offline"]["steps"])
    native = jobs["native"]
    assert "github.repository == 'CultureBotAI/proteintraitsmech'" in native["if"]
    assert "github.event.pull_request.head.repo.full_name == github.repository" in native["if"]
    assert "github.event.pull_request.base.repo.full_name == github.repository" in native["if"]
    assert (
        "(github.event_name == 'push' || github.event_name == 'workflow_dispatch')" in native["if"]
    )
    assert (
        "(github.ref == 'refs/heads/main' || github.ref == 'refs/heads/feat/pdxk-public-preflight')"
        in native["if"]
    )
    assert any("check_pdxk_live.py" in s.get("run", "") for s in native["steps"])
    assert all("upload-artifact" not in s.get("uses", "") for s in native["steps"])
