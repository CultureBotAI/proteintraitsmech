"""PTM M5 #1966, 2026-12-28. Replay the sealed InterPro control and 49 remaining slots.

Use Python -B, --dry-run, --work-root, --profiles, --index, --prior-plan,
--accepted (the approved preflight directory) and --out (fresh private sibling).
Run plan, then control with --batch-plan-sha256. Verify control.json against
the original before full with --control-sha256, then repeat with --full-sha256.
Each process verifies the original plan, accepted receipts and Git objects.
Output is private JSON only. No installation, role review, sites or backfill.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path

import m5_interpro_next50_1966 as pilot
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

io = pilot.io
PLAN = "3473541207421faf47c72b99e2da24e504736772035c434f4dc6fdf803b91f24"
CONTROL = "1b28c43e29e3b1fe08fdaa94eaca94324856af8a9cdc0cf227a2ecd05e29b52b"
SCRIPT = "scripts/adhoc/m5_interpro_batch_1966.py"
TEST = "tests/test_m5_interpro_batch_1966.py"
SUBJECT = {"record_scope", "source_scope", "excluded_source", "missing_function_context",
           "missing_eligible_profile"}


def guard():
    code = pilot.guard()
    check(Path(__file__).resolve() == ROOT / SCRIPT, "wrong batch launcher")
    return dict(code=code, wrapper=digest(io.read(ROOT / SCRIPT)), tests=digest(io.read(ROOT / TEST)))


def accepted(args, state):
    pilot.verify_plan(args.accepted / "plan", PLAN, state.files)
    pilot.check_original_plan(args.prior_plan.resolve(), state.files)
    raw = io.pinned(args.accepted / "control.json", CONTROL)
    check(raw == io.pinned(args.accepted / "repeat.json", CONTROL), "accepted repeat mismatch")
    one = json.loads(raw)
    first, = one["rows"]
    check(len(state.items) == pilot.COUNT == 50 and one["plan_sha256"] == PLAN
          and one["base"] == pilot.BASE and one["sources"] == pilot.q.HASHES
          and one["examined"] == one["projected"] == 1 and one["pending"] == len(state.items) - 1
          and all(first[k] == v for k, v in state.items[0].items()), "accepted control drift")
    return first


def exclusion_counts(state):
    totals = state.exclusions.totals
    return dict(historical_traits=len(state.exclusions.closed), previous_holds=totals["held"],
                prior_installed=totals["installed"], immediate_carriers=len(state.exclusions.blocked),
                combined_subject_carriers=totals["subject_union"], avoided_carriers=len(state.exclusions.avoid))


def plan_bytes(state, code):
    return serialized(dict(base=pilot.BASE, plan_sha256=PLAN, control_sha256=CONTROL,
                           proposal_sha256=digest(state.files["proposal.json"]), sources=pilot.q.HASHES,
                           count=len(state.items), candidate_checks=0, order=pilot.ORDER,
                           prior_exclusions=exclusion_counts(state), subject_holds=sorted(SUBJECT),
                           substitutions=False, backfill=False, writes=0, **code))


def slots(items, exclusions, records):
    """Screen record metadata first, so a later restricted record also blocks earlier siblings."""
    seen, paths, blocked, hashes = set(), set(), {}, {}
    for ordinal, item in enumerate(items, 1):
        trait, pid = pilot.pair(item)
        path = item["record_path"]
        check(item["rank"] == ordinal and trait not in seen and path not in paths,
              "reordered or duplicate slot")
        check(trait not in exclusions.closed and path not in exclusions.paths
              and pid not in exclusions.blocked and pid not in exclusions.avoid, "closed slot")
        seen.add(trait)
        paths.add(path)
        actual, oid, raw, doc = records(trait)
        check((actual, oid) == (path, item["blob"]) and doc["identifier"] == trait
              and doc["trait_axis"] == "SEQUENCE", "Git slot mismatch")
        hashes[ordinal] = digest(raw)
        if pilot.tail.record_blocked(pilot.old, path, doc):
            blocked.setdefault(pid, ordinal)
    return hashes, blocked


def decisions(items, first, evaluate, hashes, blocked):
    """Retain every slot. Suppress all projections for a carrier with any subject hold."""
    blocked = dict(blocked)

    def carry(item, origin):
        return dict(item, record_sha256=hashes[item["rank"]], disposition="held",
                    reason="same_carrier_subject_hold", subject_hold_rank=origin)

    def visit(item):
        pid = item["protein_id"]
        origin = blocked.get(pid)
        if origin and origin != item["rank"]:
            return carry(item, origin)
        row = evaluate(item)
        check(row["record_sha256"] == hashes[item["rank"]], "record hash mismatch")
        if origin:
            check(row.get("reason") == "record_scope" and row["disposition"] == "held",
                  "record exclusion drift")
        if row["disposition"] == "held" and row["reason"] in SUBJECT:
            blocked.setdefault(pid, item["rank"])
        return row

    rows = pilot.visit_prefix(items, visit, len(items), first)
    for i, row in enumerate(rows):
        origin = blocked.get(row["protein_id"])
        if origin and origin != row["rank"]:
            if row["disposition"] == "identity_preview":
                rows[i] = carry(items[i], origin)
            else:
                row["subject_hold_rank"] = origin
        if rows[i]["disposition"] == "held":
            check(set(rows[i]) <= set(items[i]) | {"record_sha256", "disposition", "reason", "subject_hold_rank"}
                  and rows[i]["reason"], "held evidence leak")
        else:
            check(not origin and rows[i]["role_assigned"] is False and rows[i]["function_evidence"] is None
                  and not {"dat_dr", "trait_label", "protein_label", "sequence"} & rows[i].keys(),
                  "ineligible projection")
    check(equal_json(rows[0], first), "carrier hold conflicts with accepted control")
    return rows


def receipt(rows, total, stage):
    return dict(stage=stage, base=pilot.BASE, plan_sha256=PLAN, sources=pilot.q.HASHES, rows=rows,
                examined=len(rows), pending=total - len(rows), writes=0, promotions=0, approvals=0,
                projected=sum(r["disposition"] == "identity_preview" for r in rows), backfill=False)


def run(state, first, count, plan_pin):
    check(count in (1, len(state.items)), "partial batch")
    items = state.items[:count]
    records = pilot.a._records(pilot.BASE)
    hashes, blocked = slots(items, state.exclusions, records)
    ids = {r["protein_id"] for r in items} - set(blocked)
    sources = (*state.indexes, pilot.q.dat_index(state.paths["dat"], ids),
               pilot.q.fasta_index(state.paths["fasta"], ids))

    def evaluate(item):
        return pilot.inspect_one(item, state.exclusions, state.inventory[item["trait_id"]], sources, records)

    rows = decisions(items, first, evaluate, hashes, blocked)
    single = serialized(receipt(rows[:1], len(state.items), "control"))
    check(digest(single) == CONTROL, "wrapper control mismatch")
    if count == 1:
        return single
    full = receipt(rows, len(state.items), "full")
    return serialized(dict(full, batch_plan_sha256=plan_pin, control_sha256=digest(single),
                           prior_exclusions=exclusion_counts(state), substitutions=False,
                           held=len(rows) - full["projected"]))


def summary(raw):
    full = json.loads(raw)
    rows = full["rows"]
    held = [r for r in rows if r["disposition"] == "held"]
    kept = [r for r in rows if r["disposition"] == "identity_preview"]
    blocked = {r["protein_id"] for r in held if r["reason"] in SUBJECT}
    check(len(rows) == len(held) + len(kept) == full["examined"] == pilot.COUNT
          and full["pending"] == 0 and full["projected"] == len(kept) and full["held"] == len(held)
          and blocked.isdisjoint(r["protein_id"] for r in kept), "inconsistent totals")
    return serialized(dict(base=pilot.BASE, plan_sha256=PLAN, batch_plan_sha256=full["batch_plan_sha256"],
                           full_sha256=digest(raw), control_sha256=CONTROL, replay="byte-identical",
                           checked=len(rows), remaining=0, projected=len(kept), held=len(held),
                           distinct_carriers=len({r["protein_id"] for r in rows}),
                           projected_carriers=len({r["protein_id"] for r in kept}),
                           new_subject_carriers=len(blocked), subject_hold_slots=sum(
                               r["protein_id"] in blocked for r in rows),
                           held_reasons=dict(Counter(r["reason"] for r in held)),
                           projected_by_taxon=dict(Counter(r["taxon_id"] for r in kept)),
                           prior_exclusions=full["prior_exclusions"], writes=0, approvals=0, promotions=0,
                           role_claims=0, site_claims=0, coverage_change=0, qualification_change=0,
                           substitutions=False, backfill=False))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "full", "repeat"))
    parser.add_argument("--dry-run", required=True, action="store_true")
    for key in ("work-root", "profiles", "out", "index", "prior-plan", "accepted"):
        parser.add_argument("--" + key, type=Path, required=True)
    for key in ("batch-plan", "control", "full"):
        parser.add_argument("--" + key + "-sha256")
    args = parser.parse_args()
    out = args.out
    batch = args.stage in ("full", "repeat")
    check(out == out.resolve() and out.parent == ROOT.parent and out != ROOT
          and (args.stage != "plan") == bool(args.batch_plan_sha256)
          and args.control_sha256 == (CONTROL if batch else None)
          and (args.stage == "repeat") == bool(args.full_sha256), "invalid stage, scope or pin")
    code = guard()
    state = pilot.prepare(args, code["code"])
    first = accepted(args, state)
    plan = plan_bytes(state, code)
    if args.stage == "plan":
        check(guard() == code, "workspace drift")
        out.mkdir(mode=0o700)
        io.save(out, "plan.json", plan, True)
        return
    io.save(out, "plan.json", plan, False)
    check(digest(plan) == args.batch_plan_sha256, "batch plan drift")
    if batch:
        io.pinned(out / "control.json", CONTROL)
    if args.full_sha256:
        io.pinned(out / "full.json", args.full_sha256)
    raw = run(state, first, len(state.items) if batch else 1, digest(plan))
    check(guard() == code and equal_json(first, accepted(args, state)), "workspace or receipt drift")
    io.save(out, "plan.json", plan, False)
    if batch:
        io.pinned(out / "control.json", CONTROL)
    io.save(out, args.stage + ".json", raw, True)
    if args.stage == "repeat":
        check(raw == io.pinned(out / "full.json", args.full_sha256), "batch repeat mismatch")
        io.save(out, "aggregate.json", summary(raw), True)


if __name__ == "__main__":
    main()
