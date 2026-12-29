"""PTM M5 after #1969, 2026-12-29. Replay the approved singleton, then the sealed 14.

Use Python -B with --dry-run, --archive, --inventory, --work-root and --profiles
as for m5_interpro_prefix_1969. The private sibling batch/ receives plan.json,
control.json, full.json, repeat.json and aggregate.json. Inspect plan and supply
--batch-plan-sha256 for control. Verify the saved control and add --control-sha256
for full, then add --full-sha256 for repeat. No installation or role assessment.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path

import m5_interpro_batch_1966 as prior
import m5_interpro_prefix_1969 as prefix
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

pilot, io = prefix.pilot, prefix.io
LANE = "82837a10e7c02843c0417ed4f3f90fe2ce3eed91be0a5ecb7b97b577a9fc896d"
PLAN = "b90b5b1436951fc1e955a1e6e1ff7a584f4faf15119b90e44b1464252f6e19cc"
CONTROL = "07ea61aefa457a0b05d0e17a7cb4280af92788dfe2e9ee8b93f9777d558cc9fc"
COUNT = 14


def accepted(state):
    """Verify only the current workspace seal and its approved candidate receipts."""
    sealed = io.verify_manifest(ROOT.parent, LANE)
    pilot.verify_plan(ROOT.parent / "preflight/plan", PLAN, state.files)
    raw = sealed["preflight/control.json"]
    check(raw == sealed["preflight/repeat.json"] and digest(raw) == CONTROL, "prior control drift")
    first, = json.loads(raw)["rows"]
    plan = json.loads(state.files["plan.json"])
    check(len(state.items) == plan["visits"] == COUNT and plan["exhausted"] is True
          and equal_json(state.items, json.loads(state.files["proposal.json"]))
          and all(first[k] == v for k, v in state.items[0].items()), "scope changed")
    return first


def plan_bytes(state):
    return serialized(dict(base=prefix.BASE, tree=prefix.inv.TREE, lane_sha256=LANE, plan_sha256=PLAN,
                           proposal_sha256=digest(state.files["proposal.json"]), control_sha256=CONTROL,
                           code=prefix.guard(), launcher=digest(io.read(Path(__file__).resolve())),
                           test=digest(io.read(ROOT / "tests/test_m5_interpro_batch_1969.py")),
                           visits=len(state.items), sources=prefix.q.HASHES, history=state.exclusions.totals,
                           subject_holds=sorted(prior.SUBJECT), checks=0, backfill=False, writes=0))


def run(state, first, count, pin):
    check(len(state.items) == COUNT and count in (1, COUNT), "invalid scope")
    items = state.items[:count]
    records = pilot.a._records(prefix.BASE)
    hashes, blocked = prior.slots(items, state.exclusions, records)
    ids = {r["protein_id"] for r in items} - blocked.keys()
    sources = (*state.indexes, prefix.q.dat_index(state.paths["dat"], ids),
               prefix.q.fasta_index(state.paths["fasta"], ids))

    def evaluate(item):
        return pilot.inspect_one(item, state.exclusions, state.inventory[item["trait_id"]], sources, records)

    rows = prior.decisions(items, first, evaluate, hashes, blocked)

    def receipt(part, stage):
        return dict(stage=stage, base=prefix.BASE, plan_sha256=PLAN, sources=prefix.q.HASHES, rows=part,
                    examined=len(part), pending=COUNT - len(part), writes=0, promotions=0, approvals=0,
                    projected=sum(r["disposition"] == "identity_preview" for r in part), backfill=False)

    one = serialized(receipt(rows[:1], "control"))
    check(digest(one) == CONTROL, "singleton mismatch")
    if count == 1:
        return one
    # Keep direct record triggers distinct from the first origin recorded per carrier.
    triggers = []
    for item in items:
        path, _, _, doc = records(item["trait_id"])
        if pilot.tail.record_blocked(pilot.old, path, doc):
            triggers.append(item["rank"])
    full = receipt(rows, "full")
    return serialized(dict(full, control_sha256=CONTROL, batch_plan_sha256=pin, substitutions=False,
                           record_scope_ranks=triggers, held=len(rows) - full["projected"]))


def summary(raw):
    full = json.loads(raw)
    rows = full["rows"]
    held = [r for r in rows if r["disposition"] == "held"]
    kept = [r for r in rows if r["disposition"] == "identity_preview"]
    subject = {r["protein_id"] for r in held if r["reason"] in prior.SUBJECT}
    check(len(rows) == len(kept) + len(held) == COUNT and full["held"] == len(held)
          and full["projected"] == len(kept) and full["pending"] == 0
          and subject.isdisjoint(r["protein_id"] for r in kept)
          and set(full["record_scope_ranks"]) <= {r["rank"] for r in held}, "scope conflict")
    return serialized(dict(base=prefix.BASE, full_sha256=digest(raw), plan_sha256=PLAN,
                           batch_plan_sha256=full["batch_plan_sha256"], control_sha256=CONTROL,
                           checked=len(rows), projected=len(kept), held=len(held), remaining=0,
                           carriers=len({r["protein_id"] for r in rows}), subject_carriers=len(subject),
                           projected_carriers=len({r["protein_id"] for r in kept}),
                           held_reasons=dict(Counter(r["reason"] for r in held)),
                           direct_record_triggers=len(full["record_scope_ranks"]),
                           projected_by_taxon=dict(Counter(r["taxon_id"] for r in kept)),
                           unchanged_siblings=sum(r["unchanged_siblings"] for r in kept),
                           replay="byte-identical", substitutions=False, backfill=False, writes=0,
                           approvals=0, promotions=0, coverage_change=0, qualification_change=0,
                           role_claims=0, site_claims=0))


def gate(args, out, plan):
    check(args.stage in ("control", "full", "repeat") and digest(plan) == args.batch_plan_sha256,
          "wrong batch plan")
    io.save(out, "plan.json", plan, False)
    if args.stage != "control":
        check(args.control_sha256 == CONTROL, "wrong control pin")
        io.pinned(out / "control.json", CONTROL)
    if args.stage == "repeat":
        io.pinned(out / "full.json", args.full_sha256)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "full", "repeat"))
    parser.add_argument("--dry-run", required=True, action="store_true")
    for key in ("work-root", "profiles", "archive", "inventory"):
        parser.add_argument("--" + key, type=Path, required=True)
    for key in ("batch-plan", "control", "full"):
        parser.add_argument("--" + key + "-sha256")
    args = parser.parse_args()
    out = ROOT.parent / "batch"
    check(out == out.resolve() and bool(args.batch_plan_sha256) == (args.stage != "plan")
          and bool(args.control_sha256) == (args.stage in ("full", "repeat"))
          and bool(args.full_sha256) == (args.stage == "repeat"), "unexpected pins or directory")
    state = prefix.prepare(args, prefix.guard())
    first = accepted(state)
    plan = plan_bytes(state)
    if args.stage == "plan":
        out.mkdir(mode=0o700, exist_ok=True)
        io.save(out, "plan.json", plan, True)
        return
    gate(args, out, plan)
    raw = run(state, first, 1 if args.stage == "control" else COUNT, digest(plan))
    check(plan == plan_bytes(state) and equal_json(first, accepted(state)), "code or acceptance drift")
    gate(args, out, plan)
    io.save(out, args.stage + ".json", raw, True)
    if args.stage == "repeat":
        check(raw == io.pinned(out / "full.json", args.full_sha256), "full replay drift")
        io.save(out, "aggregate.json", summary(raw), True)


if __name__ == "__main__":
    main()
