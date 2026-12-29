"""M5 PTM #1973, 2026-12-29. Offline identity feasibility for the first ten CDD name reviews.

Use Python -B --dry-run with --priority (frozen order), --prior (inventory and
preflight receipts), --profiles, --dat, --fasta and --out (fresh lane sibling).
Inspect plan.json before control --plan-sha256. For repeat add --control-sha256.
Only after independent release, full requires both pins and --release-full.
Private JSON only. No record changes, new selection, role or site assessment.
"""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import yaml

import m5_interpro_batch_1969 as batch
import triage_registry_leads_1971 as frozen
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

pilot, io, q = batch.pilot, batch.io, batch.prefix.q
BASE = "3153e1bf719d75d3d70fdae62fb34c2adf213278"
TREE = "ba7cc4daa74b099dc064cd75c0e37e2121449674"
PRIORITY = "eea2227583d5dee62b56d3884c17853d3cd823f9931bbcfb388caeac191d766a"
SCRIPT = "scripts/adhoc/m5_cdd_review_1973.py"
TEST = "tests/test_m5_cdd_review_1973.py"
LIMIT = 10


def guard():
    check(ROOT == Path.cwd() and Path(__file__).absolute() == ROOT / SCRIPT and sys.dont_write_bytecode
          and os.environ.get("GIT_NO_LAZY_FETCH") == os.environ.get("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.environ.get("GIT_OPTIONAL_LOCKS") == "0", "wrong checkout or offline mode")
    check(io.git("branch", "--show-current").decode().strip() == "m5/cdd-ten-after-1973"
          and io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == TREE
          and not io.git("diff", "--name-only", BASE) and not io.git("diff", "--cached", "--name-only", BASE)
          and set(io.git("ls-files", "--others", "-z").decode().split("\0")) <= {"", SCRIPT, TEST},
          "checkout drift")
    return {p: digest(io.read(ROOT / p)) for p in (SCRIPT, TEST)}


def ordered(queue, inventory, refs, locations, limits):
    chosen = [(i, r) for i, r in enumerate(queue, 1)
              if r["source"] == "CDD" and r["route"] == "name_review"][:LIMIT]
    check(len(chosen) == LIMIT and len({r["trait_id"] for _, r in chosen}) == LIMIT, "wrong prefix")
    result = []
    for rank, (position, lead) in enumerate(chosen, 1):
        gap = inventory[lead["trait_id"]]
        eligible = list(frozen.remaining([gap], refs, limits, []))
        check(len(eligible) == 1 and equal_json(frozen.evaluate(*eligible[0], refs), lead)
              and lead["name"] == "current" and len(lead["options"]) == 1, "metadata or exclusion drift")
        pid, number, taxon = lead["options"][0]
        line, sha = locations[pid]
        check(pid not in limits.blocked and type(number) is int and number > 0, "blocked or invalid example")
        result.append(dict(rank=rank, priority_position=position, trait_id=lead["trait_id"],
                           protein_id=pid, taxon_id=taxon, example_number=number, record_path=lead["path"],
                           blob=lead["blob"], registry_line=line, registry_row_sha256=sha,
                           name_rule=pilot.priority(refs[pid]["protein_label"])))
    io.check_unique(result, [])
    check(sum(r["protein_id"] == result[0]["protein_id"] for r in result) == 1,
          "control needs deferred carrier screening")
    return result


def prepare(args):
    priority = json.loads(io.pinned(args.priority, PRIORITY))
    files = io.verify_manifest(args.prior / "preflight/plan", batch.PLAN)
    prior_plan = json.loads(files["plan.json"])
    check(priority["base"] == frozen.BASE and priority["metadata_only"] is True
          and priority["helper"] == digest(io.read(Path(frozen.__file__)))
          and priority["plan"] == digest(files["plan.json"]) == frozen.inventory.PLAN
          and prior_plan["sources"] == q.HASHES and prior_plan["stored_cap"] == q._MAX_CLASSIFICATIONS
          and prior_plan["index_sha256"] == batch.prefix.INVENTORY, "original pins changed")
    for name, sha in prior_plan["index_sha256"].items():
        io.pinned(args.prior / "inventory" / name, sha)
    rows, refs, locations, limits, prior = frozen.read_inputs(args.prior)
    limits.closed.update(r["trait_id"] for r in prior)
    limits.avoid.update(r["protein_id"] for r in prior)
    limits.paths.update(r["record_path"] for r in prior)
    limits.blocked = set(files["held-carriers.txt"].decode().splitlines())
    check(limits.blocked <= limits.avoid, "lost carrier hold")
    inventory = {r["trait_id"]: r for r in rows}
    check(len(inventory) == len(rows), "duplicate inventory")
    items = ordered(priority["private_review_order"], inventory, refs, locations, limits)
    plan = serialized(dict(base=BASE, tree=TREE, code=guard(), priority_sha256=PRIORITY,
                           prior_manifest=batch.PLAN, inventory_sha256=prior_plan["index_sha256"],
                           sources=q.HASHES, cap=q._MAX_CLASSIFICATIONS, release=q.RELEASE,
                           excluded_traits=len(limits.closed), avoided_carriers=len(limits.avoid),
                           held_carriers=len(limits.blocked), excluded_paths=len(limits.paths),
                           prior_reserved=len(prior), scope="CDD/name_review", rows=items,
                           carriers=len({r["protein_id"] for r in items}), metadata_only=True,
                           visits=0, writes=0, substitutions=False, backfill=False))
    return SimpleNamespace(plan=plan, items=items, gaps=inventory, limits=limits, locations=locations)


def record(item):
    path = item["record_path"]
    oid = io.revision(f"{BASE}:{path}")
    check(oid == item["blob"] == io.revision(f"{pilot.d.BASE}:{path}"), "record revision drift")
    raw = io.blob(BASE, path)
    return path, oid, raw, yaml.safe_load(raw)


def text_fields(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for child in value.values() if isinstance(value, dict) else value:
            yield from text_fields(child)


def sources(args, ids, locations):
    raw = io.blob(BASE, q.REGISTRY)
    check(digest(raw) == q.HASHES["registry"], "registry drift")
    refs = {r["protein_id"]: r for r in map(json.loads, raw.splitlines())}
    for pid in ids:
        check(not q.validate_protein_reference(refs[pid], path=Path(q.REGISTRY), line=locations[pid][0]),
              "invalid reference")
    profiles = q.indexed_lines(args.profiles, "accession", ids, q.HASHES["profiles"])
    return refs, locations, profiles, q.dat_index(args.dat, ids), q.fasta_index(args.fasta, ids)


def screen(pid, data):
    refs, _, profiles, dat, _ = data
    if pid not in profiles:
        return "missing_eligible_profile"
    profile = profiles[pid][0]
    ref = refs[pid]
    if (profile["reviewed"] is not True or profile["taxon"] != ref["taxon_id"]
            or pilot.tail.source_blocked(pilot.old, dat[pid], ref["protein_label"], profile["name"])):
        return "source_scope"
    return pilot.metadata_context(dat[pid])[1]


def visit(args, state, items):
    """Check the whole group before any member is projected, including later conflicts."""
    records = {r["trait_id"]: record(r) for r in items}
    blocked = {}
    for r in items:
        path, oid, _, doc = records[r["trait_id"]]
        check(doc["identifier"] == r["trait_id"] and doc["trait_axis"] == "SEQUENCE"
              and (path, oid) == (r["record_path"], r["blob"]), "wrong trait")
        if (pilot.tail.record_blocked(pilot.old, path, doc)
                or pilot.tail.restricted(pilot.old, text_fields(doc))):
            blocked.setdefault(r["protein_id"], (r["rank"], "record_scope"))
    ids = {r["protein_id"] for r in items} - blocked.keys()
    if ids:
        data = sources(args, ids, state.locations)
        for pid in sorted(ids):
            if reason := screen(pid, data):
                blocked[pid] = next(r["rank"] for r in items if r["protein_id"] == pid), reason
    rows = []
    for r in items:
        trait, pid = pilot.pair(r)
        if pid in blocked:
            origin, reason = blocked[pid]
            rows.append(dict(r, disposition="held", record_sha256=digest(records[trait][2]),
                             subject_hold_rank=origin,
                             reason=reason if r["rank"] == origin else "same_carrier_subject_hold"))
        else:
            result = pilot.inspect_one(r, state.limits, state.gaps[trait], data, records.__getitem__)
            check(result.get("reason") not in batch.prior.SUBJECT, "unexpected late carrier hold")
            rows.append(result)
    return rows


def run(args, state, more, approved=None):
    def receipt(rows, stage):
        counts = Counter(r["disposition"] for r in rows)
        return serialized(dict(stage=stage, base=BASE, plan_sha256=digest(state.plan),
                               control_sha256=digest(approved) if stage == "full" else None,
                               sources=q.HASHES, rows=rows, examined=len(rows), pending=len(state.items) - len(rows),
                               projected=counts["identity_preview"], held=counts["held"], writes=0,
                               role_claims=0, site_claims=0, approvals=0, promotions=0, qualification_changes=0,
                               substitutions=False, backfill=False))

    first = visit(args, state, state.items[:1])
    one = receipt(first, "control")
    if not more:
        return one
    check(approved == one, "control replay drift")
    return receipt(first + visit(args, state, state.items[1:]), "full")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=("plan", "control", "repeat", "full"))
    parser.add_argument("--dry-run", required=True, action="store_true")
    for key in ("priority", "prior", "profiles", "dat", "fasta", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    parser.add_argument("--release-full", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    out = args.out
    check(out.resolve() == out and out.parent == ROOT.parent and out != ROOT
          and bool(args.plan_sha256) == (args.stage != "plan")
          and bool(args.control_sha256) == (args.stage in {"repeat", "full"})
          and args.release_full == (args.stage == "full"), "unexpected output or gate")
    code = guard()
    state = prepare(args)
    if args.stage == "plan":
        out.mkdir(mode=0o700)
        raw = state.plan
    else:
        check(io.pinned(out / "plan.json", args.plan_sha256) == state.plan, "scope drift")
        one = io.pinned(out / "control.json", args.control_sha256) if args.control_sha256 else None
        if args.release_full:
            check(one == io.pinned(out / "repeat.json", args.control_sha256), "prior repeat drift")
        raw = run(args, state, args.release_full, one)
        check(args.stage != "repeat" or raw == one, "repeat differs")
    check(guard() == code, "checkout drift")
    io.save(out, args.stage + ".json", raw, True)


if __name__ == "__main__":
    main()
