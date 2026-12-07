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


def materialize_registered_review(area, ledger):
    """Reconstruct an independently registered future decision, without publishing its TSV."""
    from ground_uniprot_examples import render_review_tsv
    from qualifying_resolution import selected_approval_receipt

    selected = json.loads(ledger.read_bytes())
    receipt = selected_approval_receipt(None, None, selected)
    approval = area / "verified-approval.tsv"
    approval.write_bytes(
        render_review_tsv(
            [selected], interpro={}, approvals={selected["candidate_id"]: receipt["row"]}
        ).encode()
    )
    return approval, receipt["ledger_sha256"]


def validate_installed(area, stage, sources, receipts, args):
    # Keep only the original resolved generation and the independently rebuilt
    # provider receipt. The ordinary installed validator cannot consult the stage.
    ledger = area / "selected-resolution.jsonl"
    (stage / "resolved.jsonl").rename(ledger)
    shutil.rmtree(stage)
    approval, approval_digest = materialize_registered_review(area, ledger)
    replay = {
        "PDXK_VERIFIED_APPROVAL_LEDGER": str(approval),
        "PDXK_VERIFIED_APPROVAL_SHA256": approval_digest,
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


def trusted_native_execution():
    """A hosted live read requires the upstream reviewed branch or the default branch."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return not os.environ.get("CI")
    return (
        os.environ.get("GITHUB_REPOSITORY", "").lower() == "culturebotai/proteintraitsmech"
        and os.environ.get("GITHUB_EVENT_NAME") in {"push", "workflow_dispatch"}
        and os.environ.get("GITHUB_REF")
        in {
            "refs/heads/main",
            "refs/heads/feat/pdxk-public-preflight",
        }
    )


def main(argv):
    if argv:
        args = validator_args(argv, REPO)
        if not native_installed(REPO):
            env = {k: v for k, v in os.environ.items() if k not in REPLAY_ENV}
            return subprocess.run(
                [sys.executable, "-B", VALIDATOR, *args], env=env, cwd=REPO
            ).returncode
    if not trusted_native_execution():
        return 1
    parent = Path(os.environ["RUNNER_TEMP"])
    if not parent.is_absolute() or not parent.is_dir() or parent.resolve().is_relative_to(REPO):
        raise ValueError("expected temporary storage outside the checkout")
    with TemporaryDirectory(dir=parent.resolve(), prefix="pdxk-transient-") as temp:
        area = Path(temp)
        checkout, stage, sources, receipts = stage_original(area)
        if argv:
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
