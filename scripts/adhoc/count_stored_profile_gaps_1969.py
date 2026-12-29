"""PTM #1969 follow-up, 2026-12-29. Count metadata gaps after all reservations.

Inputs are the private refreshed inventory and 14-position preflight plan, plus
the unchanged registry. Emit aggregate counts only, with no eligibility decision.
Run plan, control, then full with the saved control digest. No database calls.
"""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = "dac160816bd16a5b92b437f88b2b53ce7786c9b5b4a330d3e18857fbfb7eb1e6"
TAXA = {"NCBITaxon:559292", "NCBITaxon:3702"}


def pinned(path, expected):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"changed input {path.name}")
    return raw


def summarize(rows, proteins, excluded, avoided):
    """Each trait counts once. Both flags must occur on the same example."""
    counts = defaultdict(Counter)
    seen = set()
    for row in rows:
        trait = row["trait_id"]
        if trait in seen:
            raise ValueError("duplicate trait")
        seen.add(trait)
        matches = {r["protein_id"] for r in row["matches"] if r["profile"] is True and r["stored"] is True}
        if not matches:
            continue
        total = counts[row["source"]]
        total["stored"] += 1
        if trait in excluded:
            total["reserved_trait"] += 1
            continue
        available = {proteins[pid] for pid in matches - avoided if pid in proteins}
        if not available:
            total["no_remaining_reference"] += 1
        elif available & TAXA:
            total["yeast_or_arabidopsis"] += 1
        else:
            total["other_taxa_only"] += 1
    return dict(counts)


def report(lane, stage, control_sha256=None):
    folder = lane / "preflight/plan"
    plan = json.loads(pinned(folder / "plan.json", PLAN))
    hashes = plan["files"]
    reserved = json.loads(pinned(folder / "proposal.json", hashes["proposal.json"]))
    excluded = set(pinned(folder / "excluded-traits.txt", hashes["excluded-traits.txt"]).decode().splitlines())
    avoided = set(pinned(folder / "avoided-carriers.txt", hashes["avoided-carriers.txt"]).decode().splitlines())
    excluded.update(r["trait_id"] for r in reserved)
    avoided.update(r["protein_id"] for r in reserved)
    if stage == "plan":
        return dict(plan_sha256=PLAN, excluded_traits=len(excluded), avoided_proteins=len(avoided))
    if stage == "full" and sha256(encoded(report(lane, "control"))).hexdigest() != control_sha256:
        raise ValueError("control mismatch")
    name = stage + ".json"
    index = json.loads(pinned(lane / "inventory" / name, plan["index_sha256"][name]))
    registry = pinned(ROOT / "data/grounding/protein_registry.jsonl", index["registry_sha256"])
    proteins = {r["protein_id"]: r["taxon_id"] for r in map(json.loads, registry.splitlines())
                if r["reviewed"] is True and r["uniprot_release"] == "2026_03"}
    by_source = summarize(index["rows"], proteins, excluded, avoided)
    totals = sum(by_source.values(), Counter())
    if (index["base"] != plan["base"] or index["stage"] != stage
            or len(index["rows"]) != index["counts"]["match"]
            or totals["stored"] != index["stored_profile_traits"]
            or (stage == "full" and {k: v["stored"] for k, v in by_source.items()} != index["stored_by_source"])):
        raise ValueError("inventory mismatch")
    return dict(stage=stage, plan_sha256=PLAN, totals=totals, by_source=by_source)


def encoded(data):
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lane", type=Path)
    parser.add_argument("stage", choices=["plan", "control", "full"])
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    if (args.stage == "full") != bool(args.control_sha256):
        parser.error("only full requires the control digest")
    print(encoded(report(args.lane, args.stage, args.control_sha256)).decode(), end="")
