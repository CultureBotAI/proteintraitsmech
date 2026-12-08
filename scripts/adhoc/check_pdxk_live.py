"""Replay one native PDXK selection in temporary CI storage (#821, #858, #1401).

Date: 2026-12-06. Inputs: the fixed-source fetch_pdxk_native_receipts.py CLI,
retained public snapshots, and an existing RUNNER_TEMP. Without arguments the
script tests a three-record installation copy. When wrapping the standalone
validator it provisions the same inputs only for an installed native occurrence.
Outputs: exit status only during native replay. All native data is ephemeral.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from pdxk_installed_preflight import (
    EVIDENCE,
    REPLAY_ENV,
    prepare_sparse,
    restore_selected_target,
    run_installed,
    run_native_promoter_fixture,
)

REPO = Path(__file__).resolve().parents[2]
VALIDATOR = "scripts/validate_uniprot_grounding.py"
NATIVE_EVIDENCE = "ug-evidence:72fba8beed277bd3df48073abb42ede3b6c92f568f937cce29622961967af456"
STAGE = Path("reports/uniprot-grounding/pdxk-site-canary")
EXPECTED = {
    "candidate_id": "ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f",
    "qualified_evidence_id": NATIVE_EVIDENCE,
    "receipt_sha256": "c98e733953751985b2fbd89f0a083f6a0bf6faea30c85ee500dc8f1603335404",
    "resolution_digest": "40a82fc12efc2d4a321eeee80e064f6ec254e894bc5b383022933e283c1576ac",
    "qualification_status": "QUALIFIED",
}


def native_installed(repo):
    from grounding_registry_layout import shard_name

    shard = repo / EVIDENCE / shard_name(NATIVE_EVIDENCE)
    return shard.exists() and any(
        json.loads(line)["evidence_id"] == NATIVE_EVIDENCE
        for line in shard.read_bytes().splitlines()
    )


def validator_args(argv, repo):
    """Limit this workflow entry to the normal complete or changed-record scan."""
    if argv == [VALIDATOR]:
        return []
    if argv[:2] != [VALIDATOR, "--allow-missing"] or len(argv) < 3:
        raise ValueError("expected the standalone validator and repository-relative trait paths")
    for arg in argv[2:]:
        path = Path(arg)
        if (
            path.is_absolute()
            or ".." in path.parts
            or path.suffix not in {".yml", ".yaml"}
            or not (repo / path).resolve().is_relative_to(repo / "data/traits")
        ):
            raise ValueError("invalid changed-record path")
    return argv[1:]


def stage_original(area):
    checkout, sources, receipts = area / "checkout", area / "sources", area / "receipts"
    prepare_sparse(checkout)
    receipts.mkdir(mode=0o700)
    # Resolving against a later *installed* YAML would alter the original resolution.
    # Recover its actual 4,090-byte preimage, shared by both genuine selections.
    restore_selected_target(checkout)
    commands = (
        (REPO, [REPO / "scripts/fetch_pdxk_native_receipts.py", sources, "--runner-temp"]),
        (
            checkout,
            [
                "scripts/stage_pdxk_site_canary.py",
                "--apply",
                "--evidence-dir",
                sources,
                "--pdxk-receipt-root",
                receipts,
            ],
        ),
    )
    env = {k: v for k, v in os.environ.items() if k not in REPLAY_ENV}
    for cwd, args in commands:
        subprocess.run(
            [sys.executable, "-B", *args],
            cwd=cwd,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    stage = checkout / STAGE
    disposition = json.loads((stage / "disposition.json").read_bytes())
    if any(disposition.get(k) != v for k, v in EXPECTED.items()):
        raise ValueError("original selection or resolution differs")
    return checkout, stage, sources, receipts


def validate_installed(area, stage, sources, receipts, args):
    # Keep only the original resolved generation and the independently rebuilt
    # provider receipt. The ordinary installed validator cannot consult the stage.
    ledger = area / "selected-resolution.jsonl"
    (stage / "resolved.jsonl").rename(ledger)
    shutil.rmtree(stage)
    # The child uses its independently governed approval register.
    # A hosted provider fetch cannot create a reviewer decision.
    replay = {
        "PDXK_VERIFIED_SOURCE_ROOT": str(sources),
        "PDXK_VERIFIED_RECEIPT_ROOT": str(receipts),
        "PDXK_VERIFIED_RESOLUTION_LEDGER": str(ledger),
    }
    return subprocess.run(
        [sys.executable, "-B", VALIDATOR, *args, "--out", os.devnull, "--quiet"],
        env={**{k: v for k, v in os.environ.items() if k not in REPLAY_ENV}, **replay},
        cwd=REPO,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    ).returncode


def verify_published_selection(rebuilt):
    """The released resolver file and clearance must match the independent CI reconstruction."""
    from pdxk_fixture_promotion import verify_registered_redistribution
    from qualifying_resolution import (
        NATIVE_RESOLUTION_SHA256,
        RELEASED_NATIVE_RESOLUTION,
        _pinned_resolution,
    )

    selected = _pinned_resolution(RELEASED_NATIVE_RESOLUTION, NATIVE_RESOLUTION_SHA256)
    if rebuilt.read_bytes() != RELEASED_NATIVE_RESOLUTION.read_bytes():
        raise ValueError("live source replay differs from the released native selection")
    verify_registered_redistribution(selected)


def native_execution_mode():
    """Select independent source replay or verification of the published selection."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return "denied" if os.environ.get("CI") else "live"
    repository = "culturebotai/proteintraitsmech"
    if os.environ.get("GITHUB_REPOSITORY", "").lower() != repository:
        return "denied"
    event = os.environ.get("GITHUB_EVENT_NAME")
    ref = os.environ.get("GITHUB_REF", "")
    if event in {"push", "workflow_dispatch"} and ref in {
        "refs/heads/main",
        "refs/heads/feat/pdxk-public-preflight",
    }:
        return "live"
    if event == "merge_group" and ref.startswith("refs/heads/gh-readonly-queue/main/"):
        return "live"
    if event == "pull_request":
        try:
            payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
            pr = payload["pull_request"]
            if ref == f"refs/pull/{payload['number']}/merge" and (
                pr["base"]["repo"]["full_name"].lower() == repository
            ):
                return (
                    "live" if pr["head"]["repo"]["full_name"].lower() == repository else "offline"
                )
        except (AttributeError, KeyError, OSError, TypeError, ValueError):
            pass
    return "denied"


def main(argv):
    mode = native_execution_mode()
    if argv:
        args = validator_args(argv, REPO)
        if not native_installed(REPO) or mode == "offline":
            env = {k: v for k, v in os.environ.items() if k not in REPLAY_ENV}
            return subprocess.run(
                [sys.executable, "-B", VALIDATOR, *args], env=env, cwd=REPO
            ).returncode
    if mode != "live":
        return 1
    parent = Path(os.environ["RUNNER_TEMP"])
    if not parent.is_absolute() or not parent.is_dir() or parent.resolve().is_relative_to(REPO):
        raise ValueError("expected temporary storage outside the checkout")
    with TemporaryDirectory(dir=parent.resolve(), prefix="pdxk-transient-") as temp:
        area = Path(temp)
        checkout, stage, sources, receipts = stage_original(area)
        if argv:
            verify_published_selection(stage / "resolved.jsonl")
            return validate_installed(area, stage, sources, receipts, args)
        run_native_promoter_fixture(
            area / "fixture-checkout", stage, source_root=sources, receipt_root=receipts
        )
        run_installed(checkout, stage, source_root=sources, receipt_root=receipts)
        return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        # No provider response, derived row, private source path or diagnostic leaves the runner.
        sys.exit(1)
