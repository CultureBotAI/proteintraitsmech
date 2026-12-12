"""Reproduce the mechanical PDXK staging observation for #1393/#1401/#1408, 2026-12-05.

Inputs: a completed qualified stage, the eight native captures and the matching receipt.
Outputs: native inspection, unadjudicated observation, validation and promoter dry-run log
in a new .temp subdirectory. Run from the repository with its Python environment.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shlex
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from pdxk_verified_receipt import SOURCE_FILES, receipt_path  # noqa: E402
from qualifying_resolution import NATIVE_RESOLUTION_SHA256, _pinned_resolution  # noqa: E402
from stage_pdxk_site_canary import verified_review_resolution  # noqa: E402

STAGE_FILES = (
    "resolved.jsonl",
    "qualified-proteins.jsonl",
    "qualified-evidence.jsonl",
    "review.tsv",
    "mapping.jsonl",
    "crosswalk.json",
    "disposition.json",
    "selected.jsonl",
    "selector.json",
    "request-plan.json",
    "fetch-receipt.json",
)
GATE = "approval TSV contains no decision=APPROVED rows"


def inspection_directory(source, names, destination):
    """record_review hashes worktree-relative paths. Copy only the named external files."""
    if source.is_relative_to(ROOT):
        return source.relative_to(ROOT)
    destination.mkdir(mode=0o700)
    for name in names:
        original = source / name
        if original.is_symlink() or not original.is_file():
            raise ValueError(f"expected a regular input: {original}")
        copied = destination / name
        copied.write_bytes(original.read_bytes())
        if copied.read_bytes() != original.read_bytes():
            raise ValueError(f"inspection copy differs from {original}")
    return destination.relative_to(ROOT)


def native(command, log, expected=0):
    args = [sys.executable, *map(str, command)]
    result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if result.returncode != expected:
        raise ValueError(
            f"{command[0]} {command[1]} returned {result.returncode}: {result.stderr.strip()}"
        )
    log.write_text(result.stderr if expected else result.stdout, encoding="utf-8")
    return shlex.join(args)


def observation(inspection, checks, row, resolved, start, finish):
    target = row["candidate_id"]
    summary = (
        "The qualified PDXK reference-site occurrence retains its blank native review template."
    )
    return {
        "schema_version": "1.0.0",
        "review_id": finish.strftime("%Y%m%dT%H%M%SZ-pdxk-staging-observation"),
        "kind": "record",
        "repository": inspection["repository"],
        "title": "PDXK staging observation",
        "started_at": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "finished_at": finish.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "reviewer": {
            "identity": "inspect_pdxk_staging.py",
            "kind": "deterministic",
            "independence": "not_applicable",
            "independence_basis": "Automated native gate replay.",
        },
        "skill": "ground-protein-example",
        "completion": "completed",
        "verdict": "pass_with_limitations",
        "native_verdict": "QUALIFIED_UNADJUDICATED",
        "scientific_review": False,
        "summary": summary,
        "scope": {
            "description": "One staged human PDXK reference-site occurrence.",
            "selection": target,
            "coverage": "full",
            "population_size": 1,
            "reviewed_target_ids": [target],
        },
        "source": inspection["source"],
        "targets": inspection["targets"],
        "checks": [
            {
                "check_id": key,
                "name": name,
                "command": command,
                "status": "passed",
                "exit_code": code,
                "expected_exit_code": code,
                "required": True,
                "summary": note,
                "target_ids": [target],
                "evidence_ids": ["stage"],
            }
            for key, name, command, code, note in checks
        ],
        "evidence": [
            {
                "evidence_id": "stage",
                "kind": "validation",
                "reference": str(resolved),
                "locator": "candidate_id=" + target,
                "accessed_at": finish.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "support": "supports",
                "summary": summary,
            }
        ],
        "assessments": [
            {
                "assessment_id": "review-state",
                "area": "grounding",
                "topic": "Native staging and review state",
                "outcome": "supported",
                "summary": summary,
                "target_ids": [target],
                "evidence_ids": ["stage"],
            }
        ],
        "findings": [],
        "actions": [],
        "limitations": [
            "This observation covers the original blank review template. The subsequent curator decision is recorded separately.",
            "The structural observation covers the reference protein. Variant effect needs separate evidence.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True)
    parser.add_argument("--pdxk-source-root", type=Path, required=True)
    parser.add_argument("--pdxk-receipt-root", type=Path, required=True)
    parser.add_argument(
        "--scratch", type=Path, required=True, help="fresh private directory under .temp"
    )
    args = parser.parse_args()
    start = datetime.now(timezone.utc)
    stage, source, receipts = (
        p.resolve(strict=True) for p in (args.stage, args.pdxk_source_root, args.pdxk_receipt_root)
    )
    scratch = args.scratch.resolve()
    if not scratch.is_relative_to(ROOT / ".temp") or any(
        scratch.is_relative_to(p) for p in (stage, source, receipts)
    ):
        parser.error(
            "--scratch must be a new directory under the worktree's .temp, outside the inputs"
        )
    scratch.mkdir(mode=0o700, parents=True, exist_ok=False)
    stage = inspection_directory(stage, STAGE_FILES, scratch / "stage")
    disposition = json.loads((ROOT / stage / "disposition.json").read_bytes())
    if disposition["qualification_status"] != "QUALIFIED":
        raise ValueError("expected a completed qualified PDXK stage")
    name = receipt_path(receipts, disposition["receipt_sha256"]).name
    receipts = inspection_directory(receipts, [name], scratch / "receipts")
    source = inspection_directory(source, SOURCE_FILES, scratch / "sources")
    row = verified_review_resolution(
        ROOT / stage, disposition, source_root=ROOT / source, receipt_root=ROOT / receipts
    )
    resolved = stage / "resolved.jsonl"
    if row != _pinned_resolution(ROOT / resolved, NATIVE_RESOLUTION_SHA256):
        raise ValueError("stage differs from the pinned historical PDXK selection")
    preimage = row["record_preimage"].encode("utf-8")
    if hashlib.sha256(preimage).hexdigest() != row["record_sha256"]:
        raise ValueError("historical record differs from the selected record digest")
    historical_record = scratch / "metal-binding-site.yaml"
    historical_record.write_bytes(preimage)
    review = stage / "review.tsv"
    before = (ROOT / review).read_bytes()
    target = {
        "target_id": row["candidate_id"],
        "path": str(resolved),
        "label": "Human PDXK reference metal-binding site",
        "kind": "snapshot_row",
        "selector": "candidate_id=" + row["candidate_id"],
        "semantic_digest": {
            "algorithm": "ground_uniprot_examples._resolution_digest",
            "sha256": row["resolution_digest"],
            "description": "Digest of the native resolver row.",
        },
        "ownership_note": "The native resolver and receipt verifier own this staged occurrence.",
    }
    targets = scratch / "targets.yaml"
    targets.write_text(yaml.safe_dump({"targets": [target]}), encoding="utf-8")
    inputs = [stage / f for f in STAGE_FILES if f != resolved.name]
    inputs += [source / f for f in SOURCE_FILES]
    inputs += [
        receipts / name,
        historical_record.relative_to(ROOT),
        "schema/record_review.yaml",
        "src/proteintraitsmech/schema/proteintraitsmech.yaml",
    ]
    inspection_file = scratch / "inspection.json"
    inspect = ["scripts/record_review.py", "inspect", "--targets", targets]
    for path in inputs:
        inspect.extend(["--input", path])
    inspect_command = native(inspect, inspection_file)
    dry_log = scratch / "promoter-dry-run.log"
    dry_command = native(
        [
            "scripts/ground_uniprot_examples.py",
            "promote",
            "--resolved",
            resolved,
            "--approved",
            review,
        ],
        dry_log,
        expected=2,
    )
    if dry_log.read_text().strip() != f"ERROR: {GATE}" or (ROOT / review).read_bytes() != before:
        raise ValueError(f"promoter blank-review gate or review bytes changed; see {dry_log}")
    checks = [
        (
            "inspect",
            "Native input inspection",
            inspect_command,
            0,
            "Hashed the stage, receipt and native inputs.",
        ),
        ("blank-review", "Promoter dry-run", dry_command, 2, GATE),
    ]
    report = observation(
        json.loads(inspection_file.read_bytes()),
        checks,
        row,
        resolved,
        start,
        datetime.now(timezone.utc),
    )
    report_file = scratch / "unadjudicated-review.yaml"
    report_file.write_text(yaml.safe_dump(report, sort_keys=False), encoding="utf-8")
    validated = scratch / "validation.json"
    native(["scripts/record_review.py", "validate", report_file], validated)
    print(validated.read_text().strip())
    print(dry_log.read_text().strip())
    print(row["resolution_digest"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError) as exc:
        sys.exit(str(exc))
