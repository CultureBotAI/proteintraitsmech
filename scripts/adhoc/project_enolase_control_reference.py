#!/usr/bin/env python3
"""Extract the ENO2 panel control from its verified UniProt fetch (#1453, 2026-12-09).

Read the original request plan and complete local fetch generation. Write one
original registry row and its path-independent provenance to a new directory.
"""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fetch_uniprot_registry import RegistryBuildError, verify_fetch_receipt  # noqa: E402

PROTEIN_ID = "UniProtKB:P09104"
FETCH_RECEIPT_SHA256 = "8ea0e089db185c67868433b729e6c227b239dbc9e64e1d2b37799e58ac0f3f11"


def project_control(request_plan: Path, fetch_receipt: Path, output_dir: Path) -> None:
    verified = verify_fetch_receipt(receipt_path=fetch_receipt, request_plan_path=request_plan)
    if verified.receipt_sha256 != FETCH_RECEIPT_SHA256:
        raise ValueError("expected the original existing-example-network-002 UniProt receipt")

    # The verifier checks every row, the unique target IDs and the request-response
    # associations. Consume its captured bytes without reopening the source registry.
    for number, raw in enumerate(
        verified.protein_registry_jsonl_bytes.splitlines(keepends=True), 1
    ):
        row = json.loads(raw)
        if row["protein_id"] == PROTEIN_ID:
            break
    else:
        raise ValueError(f"{PROTEIN_ID} missing from the verified registry")

    request = next(r for r in verified.request_plan["requests"] if PROTEIN_ID in r["protein_ids"])
    response = next(
        r for r in verified.receipt["response_rows"] if r["request_id"] == request["request_id"]
    )
    provenance = {
        "schema_version": 1,
        "protein_id": PROTEIN_ID,
        "uniprot_release": row["uniprot_release"],
        "sequence_version": row["sequence_version"],
        "sequence_sha256": row["sequence_sha256"],
        "acquisition_mode": verified.receipt["acquisition_mode"],
        "source_batch": verified.receipt["batch_id"],
        "request_plan_sha256": verified.request_plan_sha256,
        "fetch_receipt_sha256": verified.receipt_sha256,
        "response_body_sha256": response["response_body_sha256"],
        "response_body_sha256_basis": response["response_body_sha256_basis"],
        "source_registry_sha256": verified.output_sha256s["protein_registry"],
        "source_registry_line": number,
        "projected_registry_sha256": hashlib.sha256(raw).hexdigest(),
    }
    with tempfile.TemporaryDirectory(dir=output_dir.parent) as temp:
        stage = Path(temp) / "control"
        stage.mkdir()
        (stage / "protein_registry.jsonl").write_bytes(raw)
        (stage / "provenance.json").write_text(
            json.dumps(provenance, indent=2) + "\n", encoding="utf-8"
        )
        output_dir.mkdir()
        try:
            stage.replace(output_dir)
        except OSError:
            output_dir.rmdir()
            raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request-plan", type=Path, required=True)
    parser.add_argument("--fetch-receipt", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        project_control(args.request_plan, args.fetch_receipt, args.output_dir)
    except (OSError, ValueError, RegistryBuildError) as error:
        parser.exit(1, f"control projection failed: {error}\n")


if __name__ == "__main__":
    main()
