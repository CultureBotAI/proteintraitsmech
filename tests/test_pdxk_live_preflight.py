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


@pytest.mark.parametrize(
    "diagnostic,expected",
    [
        (b"PDXK_FETCH 4en4_2.json http-503\n", "4en4_2.json, http-503"),
        (b"PDXK_FETCH 4EN4.pdb checksum\n", "4EN4.pdb, checksum"),
        (b"PDXK_FETCH 4en4.xml.gz mapping-changed\n", "4en4.xml.gz, mapping-changed"),
        (b"PDXK_FETCH 4en4.xml.gz historical-capture\n", "4en4.xml.gz, historical-capture"),
        (b"PDXK_FETCH setup destination\n", "setup, destination"),
        (b"PDXK_FETCH private-filename checksum\n", "fetcher, unexpected-exit"),
        (b"PDXK_FETCH 4en4_2.json http-503\nprivate info", "fetcher, unexpected-exit"),
        (b"private provider error", "fetcher, unexpected-exit"),
    ],
)
def test_unavailable_fetch_discards_all_transient_work(
    tmp_path, monkeypatch, capsys, diagnostic, expected
):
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
        assert options["stdout"] == subprocess.PIPE and options["stderr"] == subprocess.PIPE
        raise subprocess.CalledProcessError(2, argv, stderr=diagnostic)

    monkeypatch.setattr(subprocess, "run", unavailable)
    assert live.main([]) == 1
    assert capsys.readouterr().err == f"PDXK source retrieval ({expected}) failed.\n"
    assert not list(tmp_path.iterdir())


def test_fetch_success_reports_only_one_recognized_sifts_verification_mode():
    from fetch_pdxk_native_receipts import SIFTS_CORROBORATED, SIFTS_EXACT, VERIFIED_SOURCES

    for mode in (SIFTS_EXACT, SIFTS_CORROBORATED):
        verified = f"{VERIFIED_SOURCES}\n{mode}\n".encode()
        assert live.fetch_success_mode(verified) == mode
        with pytest.raises(live.ReplayStageError, match="unexpected-exit"):
            live.fetch_success_mode(verified + b"untrusted provider notes\n")


@pytest.mark.parametrize("status", [0, 1, 2])
def test_installed_mode_validates_after_stage_removed(tmp_path, monkeypatch, capsys, status):
    stage = tmp_path / "checkout" / live.STAGE
    stage.mkdir(parents=True)
    # Exercise path plumbing; native scientific replay is tested with the full pinned inputs.
    (stage / "resolved.jsonl").write_bytes(b"test-only path marker")
    roots = [tmp_path / name for name in ("sources", "receipts")]

    monkeypatch.setenv("PDXK_VERIFIED_APPROVAL_LEDGER", "external-review")
    monkeypatch.setenv("PDXK_VERIFIED_APPROVAL_SHA256", "a" * 64)

    def validate(argv, **options):
        assert argv[2:] == [live.VALIDATOR, "--out", live.os.devnull]
        assert options["stdout"] == subprocess.DEVNULL and options["stderr"] == subprocess.PIPE
        assert not stage.exists()
        assert "PDXK_VERIFIED_APPROVAL_LEDGER" not in options["env"]
        assert "PDXK_VERIFIED_APPROVAL_SHA256" not in options["env"]
        assert options["env"]["PDXK_VERIFIED_SOURCE_ROOT"] == str(roots[0])
        assert options["env"]["PDXK_VERIFIED_RECEIPT_ROOT"] == str(roots[1])
        ledger = Path(options["env"]["PDXK_VERIFIED_RESOLUTION_LEDGER"])
        assert ledger.read_bytes() == b"test-only path marker"
        diagnostic = b"/private/source/notes: provider response\n"
        if status != 2:
            diagnostic += b"files scanned: 26\nsemantic findings: 2\n  unrelated_trait_failure: 2\n"
        return subprocess.CompletedProcess(argv, status, stderr=diagnostic)

    monkeypatch.setattr(subprocess, "run", validate)
    assert live.validate_installed(tmp_path, stage, *roots, []) == status
    assert (
        capsys.readouterr().err
        == {
            0: "",
            1: "Installed UniProt grounding validation failed (semantic findings: 2, files scanned: 26).\n",
            2: "Installed UniProt grounding validation failed.\n",
        }[status]
    )


def test_live_installed_reconstruction_must_equal_the_released_original(tmp_path):
    from qualifying_resolution import RELEASED_NATIVE_RESOLUTION

    rebuilt = tmp_path / "rebuilt.jsonl"
    rebuilt.write_bytes(RELEASED_NATIVE_RESOLUTION.read_bytes())
    live.verify_published_selection(rebuilt)
    rebuilt.write_bytes(rebuilt.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="live source replay differs"):
        live.verify_published_selection(rebuilt)


def test_unrelated_invalid_trait_reports_only_counts(tmp_path, monkeypatch, capsys):
    checkout = tmp_path / "checkout"
    live.prepare_sparse(checkout)
    monkeypatch.setattr(live, "REPO", checkout)
    relative = Path("data/traits/unrelated/private-marker.yaml")
    (checkout / relative).parent.mkdir(parents=True)
    (checkout / relative).write_text("qualification_status: [private-marker\n")
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "resolved.jsonl").write_text("private ledger marker")
    status = live.validate_installed(
        tmp_path,
        stage,
        tmp_path / "sources",
        tmp_path / "receipts",
        ["--allow-missing", str(relative)],
    )
    assert status == 1
    assert capsys.readouterr().err == (
        "Installed UniProt grounding validation failed (semantic findings: 1, files scanned: 1).\n"
    )


@pytest.mark.parametrize("extension", ["YAML", "YmL"])
def test_unrelated_changed_record_keeps_offline_diagnostics(
    tmp_path, monkeypatch, capfd, extension
):
    from validation_scope import choose_scope

    checkout = tmp_path / "checkout"
    live.prepare_sparse(checkout)
    monkeypatch.setattr(live, "REPO", checkout)
    monkeypatch.setattr(live, "native_execution_mode", lambda: "live")
    monkeypatch.setattr(live, "native_installed", lambda _: True)
    monkeypatch.setattr(
        live, "stage_original", lambda _: pytest.fail("unrelated change fetched sources")
    )
    monkeypatch.setenv("PDXK_VERIFIED_SOURCE_ROOT", "must not reach offline validation")
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    changed = f"data/traits/unrelated/changed-record.{extension}"
    (checkout / changed).parent.mkdir(parents=True)
    (checkout / changed).write_text("qualification_status: [\n")

    mode, paths = choose_scope([changed])
    assert mode == "changed" and paths == [changed]
    assert live.main([live.VALIDATOR, "--allow-missing", *paths]) == 1
    assert "yaml_error: 1" in capfd.readouterr().err
    report = checkout / "reports/uniprot-grounding/validation.tsv"
    assert changed in report.read_text()


@pytest.mark.parametrize(
    "changed",
    [
        [],
        *[[path] for path in sorted(live.TARGET_RECORDS)],
        ["data/traits/unrelated/control.yaml", *sorted(live.TARGET_RECORDS)],
    ],
)
def test_reconstruction_failure_names_only_the_public_stage(tmp_path, monkeypatch, capsys, changed):
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(live, "native_installed", lambda _: True)
    monkeypatch.setattr(live, "stage_original", lambda area: (area, area, area, area))

    def mismatch(_):
        raise ValueError("private source marker")

    monkeypatch.setattr(live, "verify_published_selection", mismatch)
    argv = [live.VALIDATOR, "--allow-missing", *changed] if changed else [live.VALIDATOR]
    assert live.main(argv) == 1
    assert capsys.readouterr().err == "PDXK published selection verification failed.\n"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "repository,event,ref,mode",
    [
        (
            "CultureBotAI/proteintraitsmech",
            "push",
            "refs/heads/feat/pdxk-public-preflight",
            "offline",
        ),
        ("CultureBotAI/proteintraitsmech", "push", "refs/heads/main", "live"),
        ("CultureBotAI/proteintraitsmech", "workflow_dispatch", "refs/heads/main", "live"),
        ("CultureBotAI/proteintraitsmech", "pull_request", "refs/pull/42/merge", "denied"),
        ("CultureBotAI/proteintraitsmech", "pull_request_target", "refs/heads/main", "denied"),
        ("another/proteintraitsmech", "push", "refs/heads/main", "offline"),
        ("CultureBotAI/proteintraitsmech", "workflow_dispatch", "refs/heads/unreviewed", "offline"),
        ("another/proteintraitsmech", "workflow_dispatch", "refs/heads/feature", "offline"),
        ("CultureBotAI/proteintraitsmech", "workflow_dispatch", "refs/tags/main", "offline"),
        ("another/proteintraitsmech", "push", "refs/tags/v1", "denied"),
        (
            "CultureBotAI/proteintraitsmech",
            "merge_group",
            "refs/heads/gh-readonly-queue/main",
            "denied",
        ),
        (
            "CultureBotAI/proteintraitsmech",
            "merge_group",
            "refs/heads/gh-readonly-queue/main/pr-42-demo",
            "live",
        ),
    ],
)
def test_hosted_native_policy_and_fail_closed_installed_gate(
    tmp_path, monkeypatch, repository, event, ref, mode
):
    monkeypatch.setenv("CI", "true")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", event)
    monkeypatch.setenv("GITHUB_REF", ref)
    monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    monkeypatch.setenv("GITHUB_SHA", "a" * 40)
    event_file = tmp_path / "event.json"
    payload = {
        "repository": {"full_name": repository, "fork": repository.startswith("another/")},
        "ref": ref.split("/", 2)[-1] if event == "workflow_dispatch" else ref,
        "action": "checks_requested",
        "after": "a" * 40,
        "merge_group": {"head_ref": ref, "base_ref": "refs/heads/main", "head_sha": "a" * 40},
    }
    event_file.write_text(json.dumps(payload))
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
    assert live.native_execution_mode() == mode
    if mode == "denied":
        assert live.main([live.VALIDATOR]) == 1
    elif mode == "offline":
        assert_offline_validator(monkeypatch)
    event_file.write_text("malformed payload")
    assert live.native_execution_mode() == "denied"


@pytest.mark.parametrize(
    "repository,head,base,mode",
    [
        (
            "CultureBotAI/proteintraitsmech",
            "CultureBotAI/proteintraitsmech",
            "CultureBotAI/proteintraitsmech",
            "offline",
        ),
        (
            "CultureBotAI/proteintraitsmech",
            "fork/proteintraitsmech",
            "CultureBotAI/proteintraitsmech",
            "offline",
        ),
        ("fork/proteintraitsmech", "fork/proteintraitsmech", "fork/proteintraitsmech", "offline"),
        (
            "CultureBotAI/proteintraitsmech",
            "CultureBotAI/proteintraitsmech",
            "other/project",
            "denied",
        ),
    ],
)
def test_pull_requests_only_validate_published_inputs(
    tmp_path, monkeypatch, repository, head, base, mode
):
    event_file = tmp_path / "event.json"
    event_file.write_text(
        json.dumps(
            {
                "number": 42,
                "repository": {"full_name": repository, "fork": repository.startswith("fork/")},
                "pull_request": {
                    "head": {"repo": {"full_name": head}},
                    "base": {"repo": {"full_name": base}},
                },
            }
        )
    )
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_REF", "refs/pull/42/merge")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
    assert live.native_execution_mode() == mode
    if mode == "offline":
        assert_offline_validator(monkeypatch)


def assert_offline_validator(monkeypatch):
    monkeypatch.setattr(
        live, "native_installed", lambda _: pytest.fail("offline route checked live inputs")
    )
    monkeypatch.setenv("PDXK_VERIFIED_SOURCE_ROOT", "untrusted input")

    def validate(args, **options):
        assert args[2:] == [live.VALIDATOR]
        assert not set(options["env"]).intersection(live.REPLAY_ENV)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", validate)
    assert live.main([]) == 1
    assert live.main([live.VALIDATOR]) == 0


@pytest.mark.parametrize(
    "payload_repository,payload_ref,is_fork",
    [
        ("another/project", "refs/heads/branch", True),
        ("fork/project", "refs/heads/other", True),
        ("fork/project", "refs/heads/branch", False),
    ],
)
def test_mismatched_branch_event_is_denied(
    tmp_path, monkeypatch, payload_repository, payload_ref, is_fork
):
    payload = {"ref": payload_ref, "repository": {"full_name": payload_repository, "fork": is_fork}}
    path = tmp_path / "event.json"
    path.write_text(json.dumps(payload))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
    monkeypatch.setenv("GITHUB_REPOSITORY", "fork/project")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "push")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/branch")
    assert live.native_execution_mode() == "denied"


@pytest.mark.parametrize(
    "installed,checkout_matches,event_matches,expected_failure",
    [
        (True, True, True, None),
        (False, True, True, "installed native evidence lookup"),
        (True, False, True, "workflow revision verification"),
        (True, True, False, "workflow event verification"),
    ],
)
def test_required_queue_replay_verifies_the_installed_workflow_revision(
    tmp_path, monkeypatch, capsys, installed, checkout_matches, event_matches, expected_failure
):
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    workflow_sha = revision if checkout_matches else "0" * 40
    queue_ref = "refs/heads/gh-readonly-queue/main/pr-42-demo"
    repository = "CultureBotAI/proteintraitsmech"
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps(
            {
                "repository": {"full_name": repository},
                "action": "checks_requested",
                "merge_group": {
                    "head_ref": queue_ref,
                    "base_ref": "refs/heads/main",
                    "head_sha": workflow_sha if event_matches else "1" * 40,
                },
            }
        )
    )
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_REPOSITORY", repository)
    monkeypatch.setenv("GITHUB_EVENT_NAME", "merge_group")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("GITHUB_REF", queue_ref)
    monkeypatch.setenv("GITHUB_SHA", workflow_sha)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setattr(live, "native_installed", lambda _: installed)
    verified = []

    def stage(area):
        assert expected_failure is None, "verification should fail before retrieving sources"
        return area, area, area, area

    monkeypatch.setattr(live, "stage_original", stage)
    monkeypatch.setattr(live, "verify_published_selection", verified.append)
    monkeypatch.setattr(live, "validate_installed", lambda *args: 0)

    status = live.main([live.VALIDATOR])
    out, err = capsys.readouterr()
    if expected_failure:
        assert status == 1 and err == f"PDXK {expected_failure} failed.\n"
        assert not verified and not out
    else:
        assert status == 0 and len(verified) == 1
        assert out == f"PDXK live source verification passed for commit {revision}.\n"


def test_workflow_places_native_fetch_only_in_trusted_ref_job():
    import yaml

    workflow = yaml.safe_load((ROOT / ".github/workflows/pdxk-public-preflight.yml").read_text())
    events = workflow.get("on", workflow.get(True))
    assert "main" in events["push"]["branches"]
    assert events["merge_group"] == {"types": ["checks_requested"]}
    assert "pull_request" in events and "pull_request_target" not in events
    jobs = workflow["jobs"]
    assert not any("check_pdxk_live.py" in s.get("run", "") for s in jobs["offline"]["steps"])
    native = jobs["native"]
    assert " ".join(native["if"].split()) == (
        "github.repository == 'CultureBotAI/proteintraitsmech' && "
        "((github.event_name == 'merge_group' && github.event.merge_group.base_ref == 'refs/heads/main') || "
        "((github.event_name == 'push' || github.event_name == 'workflow_dispatch') && "
        "github.ref == 'refs/heads/main'))"
    )
    (source_step,) = [s for s in native["steps"] if "check_pdxk_live.py" in s.get("run", "")]
    assert "if" not in source_step
    checkout = next(s for s in native["steps"] if s.get("uses", "").startswith("actions/checkout"))
    assert (
        "/data/grounding_snapshots/pdxk-4en4/sifts-2026-11-30/4en4.xml.gz"
        in checkout["with"]["sparse-checkout"].splitlines()
    )
    assert not native.get("continue-on-error") and not source_step.get("continue-on-error")
    assert all("upload-artifact" not in s.get("uses", "") for s in native["steps"])

    strict = yaml.safe_load((ROOT / ".github/workflows/validate-strict.yaml").read_text())
    required = strict["jobs"]["validate-strict"]
    (full_scan,) = [
        s
        for s in required["steps"]
        if s.get("name") == "UniProt grounding validation (full corpus)"
    ]
    assert full_scan["if"] == "steps.scope.outputs.mode == 'full'"
    assert "check_pdxk_live.py scripts/validate_uniprot_grounding.py" in full_scan["run"]
    assert not required.get("continue-on-error") and not full_scan.get("continue-on-error")
