"""Convert verified #1776 discovery receipts into native selector input, 2026-12-15.

Input is the original one- or four-protein JSON produced from Swiss-Prot 2026_03.
Output is candidate JSONL for the two registry-backed Arabidopsis reactions or
the single missing-reference control. A second dated pass needs a native
observation plan, its verified receipt, and the original response body.
"""

import argparse
import json
from pathlib import Path
import sys

import yaml

from stage_calvin_rhea_examples import BASE, ROOT, check, digest, historical_trait_bytes

sys.path.insert(0, str(ROOT / "scripts"))
from cross_mech_proteins import CANDIDATE_RESOLUTION_REASONS  # noqa: E402
from fetch_uniprot_registry import entry_fragment_status, verify_fetch_receipt  # noqa: E402
from ground_uniprot_examples import derive_candidate_id  # noqa: E402
from uniprot_membership_snapshot import (  # noqa: E402
    SWISSPROT_ENTRY_TYPE, expected_mapping_method, extract_entry_memberships, fact_evidence_failure,
)

SOURCE_BATCH = "calvin-rhea-2026-03"
CANARY = "50cddd5077849ea3a536e9031d6da19808ca24dcf457811cd06f872e48d6dbb7"
PANEL = "bcfb0938c6b37d25cb17c1952fbb7f205f02d276c13c763299511c61f5dc1e8c"
LIVE_RELEASE = "2026_04"
# SHA-256s of separately saved official response bodies, reproduced against the fetch receipts.
RESPONSES = {
    ("UniProtKB:O03042",): "ab285f60154efbdda422baf58a14e3103a6f402973db7cecae32ad32df76ac77",
    ("UniProtKB:O03042", "UniProtKB:P25697"): "7c3d807b0ace0f15b72ffae9ed6bb8c143ea9351214ff0306ffdb2b2526918d8",
    ("UniProtKB:P46283",): "f6fbc4541f1845613545e7b8ec7011894d267b4f0e1f3e3c234ccfd7950fa061",
}


def candidate(discovery, receipt_digest):
    trait = discovery["trait"]
    path = discovery["trait_path"]
    raw = historical_trait_bytes(ROOT, BASE, path)
    check(digest(raw) == discovery["trait_sha256"], f"{trait}: historical record mismatch")
    record = yaml.safe_load(raw)
    check(record["identifier"] == trait and record["definition_source"] == "Rhea",
          f"{trait}: source identifier mismatch")
    row = {
        "schema_version": 1, "batch": SOURCE_BATCH,
        "candidate_status": "CANDIDATE_PROTEIN", "qualification_status": "CANDIDATE_PROTEIN",
        "trait_id": trait, "record_path": path, "trait_axis": record["trait_axis"],
        "trait_category": record["trait_category"], "source_namespace": "RHEA",
        "source_trait_id": trait, "protein_id": discovery["protein"], "taxon_id": discovery["taxon"],
        "sequence_length": discovery["length"], "sequence_sha256": discovery["sequence_sha256"],
        "sequence_release": "2026_03", "source_release": "2026_03", "scope": discovery["scope"],
        "mapping_method": expected_mapping_method(trait), "evidence_source": "UniProtKB",
        "reasons": list(CANDIDATE_RESOLUTION_REASONS),
        "calvin_rhea_discovery": {
            "trait_revision": BASE, "record_sha256": discovery["trait_sha256"],
            "dat_record_sha256": discovery["dat_record_sha256"],
            "registry_row_sha256": discovery["registry_row_sha256"],
            "sequence_version": discovery["sequence_version"],
            "receipt_sha256": receipt_digest,
        },
    }
    row["candidate_id"] = derive_candidate_id(row)
    return row


def select(receipt_bytes, *, unregistered_canary=False):
    receipt_digest = digest(receipt_bytes)
    check(receipt_digest in {CANARY, PANEL}, "unexpected frozen Calvin-cycle discovery receipt")
    report = json.loads(receipt_bytes)
    if unregistered_canary:
        check(receipt_digest == PANEL, "P46283 canary needs the original four-protein discovery")
        rows = [row for row in report["rows"] if (row["protein"], row["trait"]) ==
                ("UniProtKB:P46283", "RHEA:17461") and row["holds"] == ["missing_registry_reference"]]
        check(len(rows) == 1, "P46283 has discovery holds beyond the absent reference")
        return [candidate(rows[0], receipt_digest)]
    return [candidate(row, receipt_digest) for row in report["rows"] if not row["holds"]]


def json_lines(raw):
    return [json.loads(line) for line in raw.splitlines()]


def dated_candidate(frozen, entry, reference, facts, provenance):
    protein = frozen["protein_id"]
    trait = frozen["trait_id"]
    sequence = entry["sequence"]["value"]
    checksum = digest(sequence.encode("ascii"))
    check(protein == f"UniProtKB:{entry['primaryAccession']}" == reference["protein_id"]
          and entry["organism"]["taxonId"] == 3702 and reference["taxon_id"] == "NCBITaxon:3702"
          and entry["entryType"] == SWISSPROT_ENTRY_TYPE and reference["reviewed"] is True
          and entry_fragment_status(entry) == (False, None) and reference["fragment"] is False,
          f"{protein}: reviewed full-length Arabidopsis identity differs")
    check(checksum == reference["sequence_sha256"] == frozen["sequence_sha256"]
          and reference["sequence"] == sequence
          and len(sequence) == entry["sequence"]["length"] == reference["sequence_length"]
          and reference["sequence_version"] == entry["entryAudit"]["sequenceVersion"]
          and reference["uniprot_release"] == LIVE_RELEASE, f"{protein}: source sequence differs")
    extracted = extract_entry_memberships(entry, protein_id=protein, sequence_sha256=checksum,
                                          uniprot_release=LIVE_RELEASE)
    matches = [fact for fact in extracted if fact["source_trait_id"] == trait]
    saved = [fact for fact in facts if fact["protein_id"] == protein and fact["source_trait_id"] == trait]
    check(len(matches) == 1 and saved == matches and fact_evidence_failure(matches[0]) is None,
          f"{protein}/{trait}: qualifying same-response catalytic fact differs")
    row = {
        **frozen, "batch": "calvin-rhea-2026-04", "source_trait_id": matches[0]["source_trait_id"],
        "protein_id": reference["protein_id"], "taxon_id": reference["taxon_id"],
        "source_release": matches[0]["uniprot_release"], "sequence_release": reference["uniprot_release"],
        "sequence_length": reference["sequence_length"], "sequence_sha256": checksum,
        "dated_uniprot_observation": {
            **provenance, "frozen_candidate_id": frozen["candidate_id"],
            "membership_id": matches[0]["membership_id"], "sequence_version": reference["sequence_version"],
        },
    }
    row["candidate_id"] = derive_candidate_id(row)
    check(row["candidate_id"] != frozen["candidate_id"], "dated observation retained frozen candidate ID")
    return row


def dated_selection(frozen_rows, verified, body):
    receipt = verified.receipt
    plan = verified.request_plan
    selected = json_lines(verified.candidate_jsonl_bytes)
    check(plan["source_batch"] == SOURCE_BATCH
          and {row["candidate_id"] for row in selected} == {row["candidate_id"] for row in frozen_rows}
          and len(selected) == len(frozen_rows), "observation plan must select the original frozen IDs")
    original_by_id = {row["candidate_id"]: row for row in frozen_rows}
    for row in selected:
        original = original_by_id[row["candidate_id"]]
        check(all(row.get(key) == value for key, value in original.items() if key != "batch")
              and row.get("source_batch") == original["batch"],
              "observation selector changed frozen discovery provenance")
    body_digest = digest(body)
    target_ids = sorted(row["protein_id"] for row in frozen_rows)
    check(body_digest == RESPONSES.get(tuple(target_ids)),
          "unexpected original UniProt source response bytes")
    check(receipt["acquisition_mode"] == "UNIPROT_REST" and receipt["network_action_performed"] is True
          and receipt["expected_uniprot_release"] == receipt["observed_uniprot_release"] == LIVE_RELEASE
          and receipt["outputs"]["blocked_registry"]["row_count"] == 0, "unverified release or blocked targets")
    response, = receipt["response_rows"]
    check(response["response_body_sha256"] == body_digest
          and response["response_body_sha256_basis"] == "HTTP_RESPONSE_BODY_BYTES"
          and response["response_release"] == LIVE_RELEASE and response["response_status"] == 200,
          "observation receipt differs from original official response")
    references = json_lines(verified.protein_registry_jsonl_bytes)
    entries = json.loads(body)["results"]
    check(sorted(row["protein_id"] for row in references) == target_ids
          and sorted(f"UniProtKB:{entry['primaryAccession']}" for entry in entries) == target_ids,
          "observed accessions differ from the bounded Calvin-cycle cohort")
    by_id = {row["protein_id"]: row for row in references}
    by_accession = {entry["primaryAccession"]: entry for entry in entries}
    provenance = {
        "response_sha256": body_digest, "receipt_sha256": verified.receipt_sha256,
        "request_plan_id": plan["request_plan_id"], "release": LIVE_RELEASE,
    }
    facts = json_lines(verified.membership_registry_jsonl_bytes)
    return [dated_candidate(row, by_accession[row["protein_id"].split(":")[1]],
                            by_id[row["protein_id"]], facts, provenance) for row in frozen_rows]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--observation-plan", type=Path)
    parser.add_argument("--observation-receipt", type=Path)
    parser.add_argument("--observation-response", type=Path)
    parser.add_argument("--unregistered-canary", action="store_true",
                        help="select only P46283/RHEA:17461 for fresh-reference staging")
    args = parser.parse_args()
    observations = (args.observation_plan, args.observation_receipt, args.observation_response)
    if any(observations) and not all(observations):
        parser.error("provide the observation plan, receipt and original HTTP response together")
    rows = select(args.receipt.read_bytes(), unregistered_canary=args.unregistered_canary)
    if all(observations):
        verified = verify_fetch_receipt(receipt_path=args.observation_receipt,
                                        request_plan_path=args.observation_plan)
        rows = dated_selection(rows, verified, args.observation_response.read_bytes())
    for row in rows:
        print(json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


if __name__ == "__main__":
    main()
