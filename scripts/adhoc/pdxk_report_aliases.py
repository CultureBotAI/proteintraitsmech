"""Rehearse PDXK findings-report collisions for issue #1409 (2026-12-06 UTC).

Inputs are the private native captures and receipt, staged qualified registries,
target trait, standalone validator, and a private scratch directory. The caller
receives the results and a manifest path; the per-case copies, stderr, and
results.json stay inside a new private scratch subdirectory. Baseline mode
checks the historical overwrite on disposable copies only.
"""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import mkdtemp

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from pdxk_verified_receipt import PROVIDER_SOURCE_PREFIX, SOURCE_FILES, receipt_path  # noqa: E402


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _report_target(case: str, area: Path, site: Path, receipt: Path) -> tuple[Path, Path | None]:
    """Return the report destination and the copied input it aliases, if any."""
    report = area / "findings.tsv"
    # The original #1409 rehearsal exercised each kind of alias for the
    # deposited legacy PDB and the digest-named receipt.
    input_files = {
        "pdb": site.with_name("4EN4.pdb"),
        "receipt": receipt,
        "site": site,
        "uniprot": site.with_name("O00764.json"),
    }
    method, _, name = case.partition("_")
    if name in input_files:
        target = input_files[name]
        if method == "direct":
            return target, target
        if method == "symlink":
            report.symlink_to(target)
            return report, target
        if method == "hardlink":
            os.link(target, report)
            return report, target
    if case == "directory_symlink_receipt":
        alias = area / "receipt-alias"
        alias.symlink_to(receipt.parent, target_is_directory=True)
        return alias / receipt.name, receipt
    if case == "case_variant_source":
        return area / site.parent.name.upper() / site.name.upper(), site
    if case == "co_located":
        return site.parent / report.name, None
    if case == "outside_namesake":
        return area / site.name, None
    if case == "separate":
        return report, None
    raise ValueError(f"unknown alias case {case}")


def run_report_aliases(
    *,
    scratch: Path,
    source_root: Path,
    receipt_root: Path,
    protein_registry: Path,
    evidence_registry: Path,
    trait: Path,
    validator: Path,
    baseline: bool = False,
) -> dict:
    """Run the CLI on fresh copies. Raise on a failed case after saving the private results."""
    (evidence,) = [json.loads(row) for row in evidence_registry.read_bytes().splitlines()]
    digest = evidence["provider_entry_sha256"]
    receipt = receipt_path(receipt_root, digest)
    if evidence["provider_source"] != PROVIDER_SOURCE_PREFIX + digest or _sha256(receipt) != digest:
        raise ValueError("staged evidence does not identify the supplied receipt")
    scratch = scratch.resolve(strict=True)
    if any(scratch.is_relative_to(root.resolve()) for root in (source_root, receipt_root)):
        raise ValueError("choose private scratch outside the native and receipt directories")

    work = Path(mkdtemp(prefix="pdxk-report-aliases-", dir=scratch))
    originals = {
        **{Path("sources") / name: source_root / name for name in SOURCE_FILES},
        Path("receipts") / receipt.name: receipt,
        Path("qualified-proteins.jsonl"): protein_registry,
        Path("qualified-evidence.jsonl"): evidence_registry,
        Path("trait.yaml"): trait,
    }
    original_hashes = {str(name): _sha256(file) for name, file in originals.items()}
    results = []
    validator = validator.resolve(strict=True)
    for case in (
        "separate",
        "co_located",
        "outside_namesake",
        "direct_pdb",
        "symlink_pdb",
        "hardlink_pdb",
        "direct_receipt",
        "symlink_receipt",
        "hardlink_receipt",
        "direct_site",
        "symlink_uniprot",
        "directory_symlink_receipt",
        "case_variant_source",
    ):
        area = work / case
        for name, original in originals.items():
            copy = area / name
            copy.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(original, copy)
        site = area / "sources/4en4_2.json"
        report, collides = _report_target(case, area, site, area / "receipts" / receipt.name)
        if case == "case_variant_source" and not (report.exists() and report.samefile(site)):
            results.append({"case": case, "skipped": "filesystem distinguishes case"})
            continue

        # An archived validator can be passed as a single script. Import its repo
        # helpers from this checkout when they do not live beside the archived script.
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join(filter(None, (str(SCRIPTS), os.getenv("PYTHONPATH")))),
        }
        cli = [
            sys.executable,
            "-B",
            str(validator),
            str(area / "trait.yaml"),
            "--registry",
            str(area / "qualified-proteins.jsonl"),
            "--evidence-registry",
            str(area / "qualified-evidence.jsonl"),
            "--pdxk-source-root",
            str(site.parent),
            "--pdxk-receipt-root",
            str(area / "receipts"),
            "--out",
            str(report),
        ]
        run = subprocess.run(cli, capture_output=True, env=env)
        (area / "stderr.txt").write_bytes(run.stderr)
        after = {str(name): _sha256(area / name) for name in originals}
        changed = [name for name in original_hashes if original_hashes[name] != after[name]]
        expected_changes = [str(collides.relative_to(area))] if baseline and collides else []
        if collides is None or baseline:
            valid = (
                run.returncode == 0 and b"semantic findings: 0" in run.stderr and report.is_file()
            )
            if valid:
                lines = report.read_bytes().splitlines()
                valid = len(lines) == 1 and lines[0].startswith(b"file\ttrait_id\t")
        else:
            valid = run.returncode == 2 and b"--out aliases a protected PDXK" in run.stderr
        results.append(
            {
                "case": case,
                "exit_code": run.returncode,
                "report": str(report.relative_to(area)),
                "sha256_after": after,
                "changed_files": changed,
                "passed": valid and changed == expected_changes,
            }
        )

    original_after = {str(name): _sha256(path) for name, path in originals.items()}
    summary = {
        "manifest": str(work / "results.json"),
        "validator_sha256": _sha256(validator),
        "baseline": baseline,
        "input_sha256_before": original_hashes,
        "input_sha256_after": original_after,
        "cases": results,
    }
    (work / "results.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n")
    failed = [row["case"] for row in results if row.get("passed") is False]
    if failed or original_hashes != original_after:
        raise ValueError(f"PDXK report rehearsal failed {failed}; see {summary['manifest']}")
    return summary
