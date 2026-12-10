#!/usr/bin/env python3
"""Project one exact ProteinReference for sequence analysis (#960, 2026-12-09).

Inputs are a canonical JSONL registry and one UniProtKB identifier. A new output
directory contains the original selected JSONL line and its provenance manifest.
"""

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from validate_sfld_hmmsearch_receipt import (  # noqa: E402
    DEFAULT_REGISTRY,
    _capture_regular_file,
    _MAX_BYTES,
    canonical_json,
)
from validate_uniprot_grounding import UNIPROT_RE, validate_protein_reference  # noqa: E402


def project_registry(
    registry: Path, protein_id: str, output_dir: Path, *, expected_row_sha256: str | None = None
) -> dict:
    """Install a one-protein cohort tied to a stable capture of the parent registry."""
    if not UNIPROT_RE.fullmatch(protein_id):
        raise ValueError(f"expected an exact UniProtKB identifier, got {protein_id!r}")
    capture = _capture_regular_file(
        registry.resolve(strict=True), label="registry", max_bytes=_MAX_BYTES["registry"]
    )
    previous_id = ""
    selected = None
    for number, raw in enumerate(capture.raw.splitlines(keepends=True), 1):
        row = json.loads(raw)
        if not isinstance(row, dict) or (canonical_json(row) + "\n").encode("ascii") != raw:
            raise ValueError(f"registry line {number} is not a canonical LF-terminated JSON row")
        findings = validate_protein_reference(row, path=capture.path, line=number)
        if findings:
            raise ValueError(f"registry line {number}: {findings[0].message}")
        if row["protein_id"] <= previous_id:
            raise ValueError(f"duplicate or out-of-order protein ID at registry line {number}")
        previous_id = row["protein_id"]
        if previous_id == protein_id:
            selected = (number, raw, row)
    if selected is None:
        raise ValueError(f"protein absent from registry: {protein_id}")
    line_number, selected_bytes, reference = selected
    projected_sha = hashlib.sha256(selected_bytes).hexdigest()
    if expected_row_sha256 is not None and projected_sha != expected_row_sha256:
        raise ValueError(f"registry row for {protein_id} differs from its expected SHA-256")
    manifest = {
        "schema_version": 1,
        "parent_registry_sha256": capture.sha256,
        "parent_registry_rows": number,
        "parent_line_number": line_number,
        "projected_registry_sha256": projected_sha,
        "protein_id": protein_id,
        "sequence_sha256": reference["sequence_sha256"],
        "uniprot_release": reference["uniprot_release"],
    }
    # Reserve the new name exclusively, then publish both staged files together.
    # Concurrent callers cannot overwrite a prior projection or an empty directory.
    with tempfile.TemporaryDirectory(dir=output_dir.parent) as staging:
        staged = Path(staging) / "cohort"
        staged.mkdir(mode=0o700)
        (staged / "protein_registry.jsonl").write_bytes(selected_bytes)
        (staged / "projection.json").write_bytes((canonical_json(manifest) + "\n").encode("ascii"))
        output_dir.mkdir(mode=0o700)
        try:
            staged.replace(output_dir)
        except OSError:
            output_dir.rmdir()
            raise
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--protein-id", required=True)
    parser.add_argument(
        "--expected-row-sha256", help="Pin the complete original JSONL row, including LF"
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = project_registry(
            args.registry,
            args.protein_id,
            args.output_dir,
            expected_row_sha256=args.expected_row_sha256,
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"registry projection failed: {error}\n")
    print(canonical_json(manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
