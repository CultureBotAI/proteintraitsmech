"""Replay one native PDXK selection in temporary CI storage (#821, #858, #1401).

Date: 2026-12-06. Inputs: the fixed-source fetch_pdxk_native_receipts.py CLI,
retained public snapshots, and an existing RUNNER_TEMP. Without arguments the
script tests a three-record installation copy. When wrapping the standalone
validator it provisions the same inputs for full scans and changes to the three
PDXK records when the native occurrence is installed.
Outputs: exit status, a fixed failure stage and aggregate semantic counts.
Provider responses and free-text diagnostics remain ephemeral.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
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
from pdxk_fixture_promotion import TARGET_RECORDS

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


class ReplayStageError(Exception):
    """Only fixed, public stage names may reach the workflow log."""


@contextmanager
def replay_stage(name):
    try:
        yield
    except Exception:
        raise ReplayStageError(name) from None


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
            or path.suffix.lower() not in {".yml", ".yaml"}
            or not (repo / path).resolve().is_relative_to(repo / "data/traits")
        ):
            raise ValueError("invalid changed-record path")
    return argv[1:]


def scans_pdxk_records(args):
    if not args:
        return True
    targets = {(REPO / path).resolve() for path in TARGET_RECORDS}
    return any((REPO / path).resolve() in targets for path in args[1:])


def fetch_failure_stage(stderr):
    # Startup errors can include paths or tracebacks. Only the complete, closed
    # diagnostic emitted by the fixed fetcher is suitable for a public log.
    match = re.fullmatch(
        rb"PDXK_FETCH ([A-Za-z0-9_.-]{1,32}) "
        rb"(http-[1-5][0-9]{2}|transport|timeout|size-limit|checksum|archive|"
        rb"historical-capture|mapping-changed|local-io|destination|unexpected-exit)\n",
        stderr or b"",
    )
    if match:
        from pdxk_verified_receipt import SOURCE_FILES

        source, category = (field.decode("ascii") for field in match.groups())
        if source == "setup" or source in SOURCE_FILES:
            return f"source retrieval ({source}, {category})"
    return "source retrieval (fetcher, unexpected-exit)"


def fetch_success_mode(stdout):
    from fetch_pdxk_native_receipts import SIFTS_CORROBORATED, SIFTS_EXACT, VERIFIED_SOURCES

    for mode in (SIFTS_EXACT, SIFTS_CORROBORATED):
        if stdout == f"{VERIFIED_SOURCES}\n{mode}\n".encode():
            return mode
    raise ReplayStageError("source retrieval (fetcher, unexpected-exit)")


def stage_original(area):
    checkout, sources, receipts = area / "checkout", area / "sources", area / "receipts"
    prepare_sparse(checkout)
    receipts.mkdir(mode=0o700)
    # Resolving against a later *installed* YAML would alter the original resolution.
    # Recover its actual 4,090-byte preimage, shared by both genuine selections.
    restore_selected_target(checkout)
    env = {k: v for k, v in os.environ.items() if k not in REPLAY_ENV}
    try:
        fetched = subprocess.run(
            [
                sys.executable,
                "-B",
                REPO / "scripts/fetch_pdxk_native_receipts.py",
                sources,
                "--runner-temp",
            ],
            cwd=REPO,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
    except subprocess.CalledProcessError as exc:
        raise ReplayStageError(fetch_failure_stage(exc.stderr)) from None
    except OSError:
        raise ReplayStageError("source retrieval (fetcher, launch)") from None
    print(fetch_success_mode(fetched.stdout), flush=True)
    with replay_stage("source resolution"):
        subprocess.run(
            [
                sys.executable,
                "-B",
                "scripts/stage_pdxk_site_canary.py",
                "--apply",
                "--evidence-dir",
                sources,
                "--pdxk-receipt-root",
                receipts,
            ],
            cwd=checkout,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
    stage = checkout / STAGE
    with replay_stage("original selection verification"):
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
    result = subprocess.run(
        [sys.executable, "-B", VALIDATOR, *args, "--out", os.devnull],
        env={**{k: v for k, v in os.environ.items() if k not in REPLAY_ENV}, **replay},
        cwd=REPO,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    if result.returncode:
        # Only fixed labels and numeric values from the normal validator summary
        # are public. A child traceback, finding message or path is never forwarded.
        counts = []
        for label in (b"semantic findings", b"files scanned"):
            match = re.search(rb"^" + label + rb": ([0-9]{1,12})$", result.stderr, re.MULTILINE)
            if match is not None:
                counts.append(f"{label.decode()}: {int(match[1])}")
        summary = f" ({', '.join(counts)})" if counts else ""
        print(f"Installed UniProt grounding validation failed{summary}.", file=sys.stderr)
    return result.returncode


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
    repository = os.environ.get("GITHUB_REPOSITORY", "").lower()
    upstream = repository == "culturebotai/proteintraitsmech"
    event = os.environ.get("GITHUB_EVENT_NAME")
    ref = os.environ.get("GITHUB_REF", "")
    try:
        payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_bytes())
        source_repo = payload["repository"]
        if (
            not re.fullmatch(r"[\w.-]+/[\w.-]+", repository, re.ASCII)
            or source_repo["full_name"].lower() != repository
            or (not upstream and source_repo.get("fork") is not True)
        ):
            return "denied"
        if event in {"push", "workflow_dispatch"}:
            branch_or_tag = re.fullmatch(r"refs/(heads|tags)/(.+)", ref)
            if branch_or_tag is None:
                return "denied"
            if event == "push" and (branch_or_tag[1] != "heads" or payload["ref"] != ref):
                return "denied"
            if event == "workflow_dispatch" and payload["ref"] not in {ref, branch_or_tag[2]}:
                return "denied"
            if upstream and ref == "refs/heads/main":
                if event == "push" and payload["after"] != os.environ["GITHUB_SHA"]:
                    return "denied"
                return "live"
            return "offline"
        if event == "merge_group":
            group = payload["merge_group"]
            if (
                ref.startswith("refs/heads/gh-readonly-queue/main/")
                and group["head_ref"] == ref
                and group["base_ref"] == "refs/heads/main"
                and payload["action"] == "checks_requested"
                and group["head_sha"] == os.environ["GITHUB_SHA"]
            ):
                return "live" if upstream else "offline"
        if event == "pull_request":
            pr = payload["pull_request"]
            number = payload["number"]
            head = pr["head"]["repo"]["full_name"].lower()
            if (
                type(number) is int
                and number > 0
                and ref == f"refs/pull/{number}/merge"
                and pr["base"]["repo"]["full_name"].lower() == repository
                and re.fullmatch(r"[\w.-]+/[\w.-]+", head, re.ASCII)
            ):
                return "offline"
    except (AttributeError, KeyError, OSError, TypeError, ValueError):
        pass
    return "denied"


def run(argv):
    mode = native_execution_mode()
    if mode == "denied":
        raise ReplayStageError("workflow event verification")
    hosted = os.environ.get("GITHUB_ACTIONS") == "true"
    if argv:
        args = validator_args(argv, REPO)
        # A changed-record scan still validates the durable registries against
        # the published selection. Only PDXK changes need new provider inputs.
        live_scan = mode == "live" and scans_pdxk_records(args)
        if live_scan and not native_installed(REPO):
            if hosted:
                raise ReplayStageError("installed native evidence lookup")
            live_scan = False
        if not live_scan:
            env = {k: v for k, v in os.environ.items() if k not in REPLAY_ENV}
            if hosted:
                print("PDXK grounding uses the published selection offline.", flush=True)
            return subprocess.run(
                [sys.executable, "-B", VALIDATOR, *args], env=env, cwd=REPO
            ).returncode
    if mode != "live":
        raise ReplayStageError("live replay authorization")
    if hosted:
        with replay_stage("workflow revision verification"):
            revision = os.environ["GITHUB_SHA"]
            checked_out = subprocess.check_output(
                ["git", "rev-parse", "--verify", "HEAD"], cwd=REPO, stderr=subprocess.DEVNULL
            )
            if (
                not re.fullmatch(r"[0-9a-f]{40}", revision)
                or checked_out.strip() != revision.encode()
            ):
                raise ValueError("workflow revision differs from checkout")
    parent = Path(os.environ["RUNNER_TEMP"])
    if not parent.is_absolute() or not parent.is_dir() or parent.resolve().is_relative_to(REPO):
        raise ValueError("expected temporary storage outside the checkout")
    with TemporaryDirectory(dir=parent.resolve(), prefix="pdxk-transient-") as temp:
        area = Path(temp)
        checkout, stage, sources, receipts = stage_original(area)
        if argv:
            with replay_stage("published selection verification"):
                verify_published_selection(stage / "resolved.jsonl")
            with replay_stage("installed grounding validation"):
                status = validate_installed(area, stage, sources, receipts, args)
                if status:
                    return status
        else:
            with replay_stage("native installation rehearsal"):
                run_native_promoter_fixture(
                    area / "fixture-checkout", stage, source_root=sources, receipt_root=receipts
                )
                run_installed(checkout, stage, source_root=sources, receipt_root=receipts)
        if hosted:
            print(f"PDXK live source verification passed for commit {revision}.")
        return 0


def main(argv):
    try:
        return run(argv)
    except ReplayStageError as exc:
        print(f"PDXK {exc} failed.", file=sys.stderr)
    except Exception:
        print("PDXK validation setup failed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
