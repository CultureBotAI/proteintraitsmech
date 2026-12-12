"""Rehearse the offline PDXK stage and its diagnostic guards (#1401, #1408, #1409).

Date: 2026-12-06 UTC.
Inputs: a ProteinTraitsMech checkout, eight pinned captures in --evidence-dir,
a new --scratch directory, and optionally a frozen completed --compare-stage.
Outputs: private stage, receipt, CLI logs, input/output digests and proof.json
under --scratch. Only a separately copied historical validator and disposable
copies of its inputs are used for the optional #1409 baseline reproduction.
Run with the project's molecular extra. The helper calls the repository scripts
with the active interpreter and has no fetch or promotion step.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from pdxk_installed_preflight import TARGET, restore_selected_target
from pdxk_report_aliases import run_report_aliases

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
from pdxk_verified_receipt import SOURCE_FILES, _directory  # noqa: E402
from pdxk_public_site import PROVIDER_SOURCE  # noqa: E402
from qualifying_resolution import NATIVE_RESOLUTION_SHA256  # noqa: E402

STAGE = Path("reports/uniprot-grounding/pdxk-site-canary")
CAPTURE = Path("data/grounding_snapshots/pdxk-4en4/site-capture-uniprot-2026_04")
REVIEWED_HEAD = "c94ccefe9503ad1a888fc3ff3f8d8000f47732a1"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage_hashes(stage: Path) -> dict[str, str]:
    return {p.name: sha256(p) for p in sorted(stage.iterdir()) if p.is_file()}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def stage_evidence_dir(stage: Path) -> Path:
    def locator_fields(pairs):
        # Inspect the pair count before a JSON decoder can collapse duplicate keys.
        require(len(pairs) == 1 and pairs[0][0] == "evidence_dir", "invalid inputs.json fields")
        return dict(pairs)

    locator = json.loads((stage / "inputs.json").read_bytes(), object_pairs_hook=locator_fields)
    require(
        isinstance(locator, dict) and isinstance(locator["evidence_dir"], str),
        "invalid inputs.json locator",
    )
    value = locator["evidence_dir"]
    path = Path(value)
    # The stager writes the direct absolute spelling. A historical directory can
    # belong to another host, so validate its syntax without resolving or opening it.
    require(
        path.is_absolute()
        and ".." not in path.parts
        and "\x00" not in value
        and str(path) == value,
        "invalid inputs.json evidence directory",
    )
    return path


def compare_stage(
    stage: Path, copied: Path, cold: dict[str, str], frozen: Path | None
) -> list[str] | None:
    require(
        stage_evidence_dir(stage) == copied, "stage source locator differs from supplied copies"
    )
    if frozen is None:
        return None
    stage_evidence_dir(frozen)
    old = stage_hashes(frozen)
    require(set(old) == set(cold), "frozen and current stage have different output files")
    differences = sorted(name for name in cold if cold[name] != old[name])
    require(set(differences) <= {"inputs.json"}, f"frozen stage differs: {differences}")
    return differences


def copy_inputs(evidence: Path, dest: Path) -> dict[str, str]:
    dest.mkdir(mode=0o700)
    digests = {}
    for name in SOURCE_FILES:
        source = evidence / name
        require(
            source.is_file() and not source.is_symlink(), f"expected a regular source: {source}"
        )
        shutil.copyfile(source, dest / name)
        digests[name] = sha256(source)
        require(digests[name] == sha256(dest / name), f"source changed while copying: {name}")
    return digests


def prepare_checkout(dest: Path) -> None:
    """Give the native scripts their expected paths without moving an existing stage."""
    tracked = subprocess.check_output(
        [
            "git",
            "ls-files",
            "-z",
            "--",
            ":(glob)scripts/*.py",
            str(Path(PROVIDER_SOURCE).parent),
            "data/grounding/protein_registry.jsonl",
            str(CAPTURE),
        ],
        cwd=REPO,
    )
    for raw in tracked.split(b"\0"):
        if raw:
            name = Path(raw.decode())
            (dest / name.parent).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / name, dest / name)
    (dest / TARGET.parent).mkdir(parents=True, exist_ok=True)
    restore_selected_target(dest)


def rehearse(evidence: Path, scratch: Path, compare: Path | None, baseline: bool) -> dict:
    require(not scratch.is_relative_to(evidence), "choose scratch outside the native sources")
    if compare:
        require(not scratch.is_relative_to(compare), "choose scratch outside the prior stage")
    if scratch.is_relative_to(REPO):
        require(scratch.is_relative_to(REPO / ".temp"), "use .temp for private in-checkout output")
    scratch.mkdir(mode=0o700, parents=True, exist_ok=False)
    checkout = scratch / "checkout"
    prepare_checkout(checkout)
    stage = checkout / STAGE
    receipts = scratch / "receipts"
    receipts.mkdir(mode=0o700)
    copied = scratch / "sources"
    raw_sha = copy_inputs(evidence, copied)
    commands = []

    def run(label, argv, expected=0):
        command = [sys.executable, "-B", *map(str, argv)]
        result = subprocess.run(command, cwd=checkout, capture_output=True)
        (scratch / f"{label}.log").write_bytes(result.stdout + result.stderr)
        commands.append({"label": label, "argv": command, "exit": result.returncode})
        require(result.returncode == expected, f"unexpected exit {result.returncode}: {label}.log")

    stage_args = [
        "scripts/stage_pdxk_site_canary.py",
        "--evidence-dir",
        copied,
        "--pdxk-receipt-root",
        receipts,
        "--apply",
    ]
    require(not stage.exists() and not list(receipts.iterdir()), "cold stage must start empty")
    run("cold", stage_args)
    cold = stage_hashes(stage)
    require(cold["resolved.jsonl"] == NATIVE_RESOLUTION_SHA256, "historical resolution changed")
    disposition = json.loads((stage / "disposition.json").read_bytes())
    require(
        disposition["qualification_status"] == "QUALIFIED"
        and disposition["qualified_proteins"] == disposition["qualified_evidence"] == 1
        and not disposition["semantic_findings"]
        and not disposition["reasons"],
        "expected exactly one qualified staging row",
    )
    receipt_sha = disposition["receipt_sha256"]
    receipt = receipts / (receipt_sha + ".json")
    require(sha256(receipt) == receipt_sha, "receipt digest differs from its locator")
    run("warm", stage_args)
    require(stage_hashes(stage) == cold and sha256(receipt) == receipt_sha, "warm replay changed")

    differences = compare_stage(stage, copied, cold, compare)

    standalone = scratch / "standalone"
    standalone.mkdir(mode=0o700)
    relocated_sources = standalone / "sources"
    relocated_receipts = standalone / "receipts"
    inputs = ("qualified-proteins.jsonl", "qualified-evidence.jsonl")
    for name in inputs:
        shutil.copyfile(stage / name, standalone / name)
    copied.rename(relocated_sources)
    receipts.rename(relocated_receipts)
    away = scratch / "completed-stage"
    stage.rename(away)
    validator = checkout / "scripts/validate_uniprot_grounding.py"
    args = [
        validator,
        TARGET,
        "--registry",
        standalone / inputs[0],
        "--evidence-registry",
        standalone / inputs[1],
    ]
    private = ["--pdxk-source-root", relocated_sources, "--pdxk-receipt-root", relocated_receipts]
    try:
        missing = relocated_sources / "4en4_2.json"
        withheld = standalone / "withheld"
        for label, roots, expected in (
            ("private", private, 0),
            ("missing-source", private, 1),
            ("without-roots", [], 1),
            ("restored", private, 0),
        ):
            findings = standalone / f"{label}.tsv"
            if label == "missing-source":
                missing.rename(withheld)
            try:
                run(label, [*args, *roots, "--out", findings], expected)
            finally:
                if withheld.exists():
                    withheld.rename(missing)
            with findings.open() as handle:
                codes = [row["code"] for row in csv.DictReader(handle, delimiter="\t")]
            require(
                codes == ([] if expected == 0 else ["metalpdb_provider_receipt_required"]),
                f"unexpected standalone findings for {label}: {codes}",
            )
        run(
            "read-only",
            [
                "scripts/stage_pdxk_site_canary.py",
                "--evidence-dir",
                relocated_sources,
                "--pdxk-receipt-root",
                relocated_receipts,
            ],
        )
        read_only = json.loads((scratch / "read-only.log").read_bytes())
        require(
            read_only["verified_reference_evidence_id"] == disposition["qualified_evidence_id"]
            and not stage.exists(),
            "read-only replay changed the stage or evidence identity",
        )
    finally:
        away.rename(stage)
        relocated_receipts.rename(receipts)
        relocated_sources.rename(copied)

    alias_args = dict(
        scratch=scratch,
        source_root=copied,
        receipt_root=receipts,
        protein_registry=standalone / inputs[0],
        evidence_registry=standalone / inputs[1],
        trait=checkout / TARGET,
    )
    aliases = run_report_aliases(**alias_args, validator=validator)
    historical = None
    if baseline:
        archived = scratch / "reviewed-validator.py"
        archived.write_bytes(
            subprocess.check_output(
                ["git", "show", f"{REVIEWED_HEAD}:scripts/validate_uniprot_grounding.py"], cwd=REPO
            )
        )
        historical = run_report_aliases(**alias_args, validator=archived, baseline=True)["manifest"]
    require(all(sha256(evidence / name) == pin for name, pin in raw_sha.items()), "source changed")
    require(stage_hashes(stage) == cold and sha256(receipt) == receipt_sha, "stage changed")
    return {
        "source_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPO, text=True
        ).strip(),
        "tracked_files_clean": not subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=no"], cwd=REPO
        ),
        "source_root": str(evidence),
        "source_sha256": raw_sha,
        "receipt_root": str(receipts),
        "stage": str(stage),
        "disposition": disposition,
        "cold_warm_stage_sha256": cold,
        "compare_stage_differences": differences,
        "commands": commands,
        "report_aliases": aliases["manifest"],
        "historical_report_aliases": historical,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True, help="new private output directory")
    parser.add_argument(
        "--compare-stage", type=Path, help="prior completed stage to compare read-only"
    )
    parser.add_argument(
        "--reproduce-historical-aliases",
        action="store_true",
        help="also run the reviewed c94ccefe950 validator on disposable copies",
    )
    args = parser.parse_args()
    scratch = args.scratch.resolve()
    try:
        proof = rehearse(
            _directory(args.evidence_dir),
            scratch,
            args.compare_stage.resolve(strict=True) if args.compare_stage else None,
            args.reproduce_historical_aliases,
        )
        manifest = scratch / "proof.json"
        manifest.write_text(json.dumps(proof, indent=2) + "\n")
        print(f"Verified offline PDXK replay. Proof: {manifest}")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
