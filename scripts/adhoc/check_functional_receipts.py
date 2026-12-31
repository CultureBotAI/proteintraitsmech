"""Read-only #1997 follow-up, 2026-12-31. Cross-check discovery against old local fetches.

Input: private M5 inventory and native batches at their original relative paths.
Output: private pair overlap and provenance on stdout. Never authorizes reuse.
"""

import argparse
import json
from pathlib import Path

import screen_functional_examples as screen
from fetch_uniprot_registry import verify_fetch_receipt
from uniprot_membership_snapshot import fact_evidence_failure, find_exact_membership

ROOT = Path(__file__).resolve().parents[2]
BATCHES = ROOT / "reports/uniprot-grounding/review-batches"
INVENTORY = "b8b5cccf037c97f6ff93c1ac968ca61f615fa2b4b70e4110a1ab5d7920674064"
RECEIPTS = {
    "p19787-rhea23196-001": "c3f6d5b3989e4b8c0e13d7adadfbfaff8384bf73faae2738a42174c991991722",
    "duf-leads-review-001": "c887b02da2737faa2de2d1cb12b4aa97f0d676b8303c6d87dca70f7c7a56483a",
    "cross-mech-canary-002": "48ec97e58ea9a1cf2905c3afa3ea87bcb0034531d5e8c3e7d310adc2cc5a9db9",
    "cross-mech-examples-002": "f007f739b70f1f3f8d5e865a0071893c97f6cdafb0e6e5afd1b6f2ccd08bc8bd",
}


def counts(inventory, verified, refs):
    receipt = verified.receipt
    screen.check(receipt["network_action_performed"] is True
                 and verified.request_plan["acquisition_mode"] == "UNIPROT_REST"
                 and receipt["expected_uniprot_release"] == receipt["observed_uniprot_release"]
                 == screen.RELEASE, "not a verified same-release acquisition")
    candidates = {row["candidate_id"]: row for row in (
        json.loads(line) for line in verified.candidate_jsonl_bytes.splitlines())}
    original = {(row["protein_id"], row["trait_id"]) for row in candidates.values()}
    facts = {}
    for line in verified.membership_registry_jsonl_bytes.splitlines():
        row = json.loads(line)
        facts.setdefault((row["protein_id"], row["source_trait_id"]), []).append(row)
    matches = []
    for item in inventory:
        pid, trait = key = (item["protein"], item["trait"])
        if key not in facts:
            continue
        fact = find_exact_membership(facts[key], protein_id=pid, source_trait_id=trait,
                                     uniprot_release=screen.RELEASE,
                                     sequence_sha256=refs[pid]["sequence_sha256"])
        if fact is None or fact_evidence_failure(fact) is not None:
            continue
        matches.append({"protein": pid, "trait": trait, "disposition": item["disposition"],
                        "original_pair": key in original, "membership_id": fact["membership_id"]})
    return {"batch": receipt["batch_id"], "receipt_sha256": verified.receipt_sha256,
            "inventory_pairs": len(inventory), "matches": matches}


def paired_plant_screen(pairs):
    """Measure reuse of one accession across both queues, excluding the held control."""
    by_protein = {}
    for item in pairs:
        if (item["disposition"] == "screened" and item["status"] == "DISCOVERY_ONLY"
                and item["protein"] != screen.PID and item["trait"] not in screen.CONTROL
                and item["taxon"] == screen.TAXON):
            by_protein.setdefault(item["protein"], set()).add(item["trait"])
    both = [ids for ids in by_protein.values()
            if {tid.split(":")[0] for tid in ids} == {"GO", "RHEA"}]
    traits = set().union(*both)
    return {"proteins": len(both),
            "distinct_traits": {k: sum(tid.startswith(k + ":") for tid in traits) for k in screen.TRACKS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("stage", choices=("control", "all"))
    args = parser.parse_args()
    raw = args.inventory.read_bytes()
    screen.check(screen.digest(raw) == INVENTORY, "inventory digest mismatch")
    inventory = json.loads(raw)
    screen.check(inventory["inputs"]["script"] == screen.digest(Path(screen.__file__).read_bytes())
                 and screen.summary(inventory["pairs"]) == inventory["counts"], "inventory mismatch")
    refs = screen.read_registry()
    batches = []
    for batch, expected in RECEIPTS.items():
        verified = verify_fetch_receipt(
            receipt_path=BATCHES / (batch + ".uniprot_fetch_receipt.json"),
            request_plan_path=BATCHES / (batch + ".uniprot_fetch_plan.json"),
        )
        screen.check(verified.receipt["batch_id"] == batch and verified.receipt_sha256 == expected,
                     "unexpected batch or receipt")
        batches.append(counts(inventory["pairs"], verified, refs))
        if args.stage == "control":
            break
    matched = [row for b in batches for row in b["matches"]]
    result = {"batches": batches, "inventory_sha256": INVENTORY,
              "distinct_pairs": len({(m["protein"], m["trait"]) for m in matched}),
              "distinct_traits": len({m["trait"] for m in matched}),
              "screened_pairs": len({(m["protein"], m["trait"]) for m in matched
                                     if m["disposition"] == "screened"}),
              "plant_overlap": paired_plant_screen(inventory["pairs"])}
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
