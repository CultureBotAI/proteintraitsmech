"""PTM M5 after #1981, 2026-12-29. Offline source audit of the frozen Pfam options.

Run with Python -B and --dry-run. Supply the priority receipt, prior inventory
lane, CDD full receipt, original profiles, DAT and FASTA. Use --out for a fresh
private sibling of work. Inspect plan.json before control --plan-sha256, then
repeat with --control-sha256 too. Full additionally requires separate lead
release and --release-full. Keep both alternatives in their original slot.
No discovery, functional interpretation, identity projection or record writes.
"""

import argparse
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import yaml

import m5_cdd_review_1973 as cdd
from m5_cdd_review_1973 import ROOT, check, digest, equal_json, io, pilot, q, serialized
from m5_filtered_role_review import _snapshot
from verify_plant_carbon_evidence import PFAM_HOLD

BASE = "6e27a5f50031f6e66b4608cfe4e6560c4b0056ea"
TREE = "9777d80b5982a400d6c1f117b855389c5d8aac40"
SCRIPT = "scripts/adhoc/m5_pfam_review_1981.py"
TEST = "tests/test_m5_pfam_review_1981.py"
PREVIOUS = "c6903868b25e4588d326a3b2258233c4c5abf10a79f73f2dd986182b042c4c21"
CDD = "02ed96edf7bc944102dc957af90ce49ff54aea996a93242b67640867e697a484"


def guard():
    check(ROOT == Path.cwd() and Path(__file__).absolute() == ROOT / SCRIPT and sys.dont_write_bytecode
          and os.getenv("GIT_NO_LAZY_FETCH") == os.getenv("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.getenv("GIT_OPTIONAL_LOCKS") == "0" and io.revision("--show-toplevel") == str(ROOT)
          and io.git("branch", "--show-current").decode().strip() == "m5/pfam-link-review-after-1981"
          and io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == TREE
          and not io.git(*io.post.DIFF, "--name-only", BASE)
          and not io.git(*io.post.DIFF, "--cached", "--name-only", BASE)
          and set(io.git("ls-files", "--others", "-z").decode().split("\0")) == {"", SCRIPT, TEST},
          "wrong offline checkout or unexpected changes")
    return {name: digest(io.read(ROOT / name)) for name in (SCRIPT, TEST)}


def history(args, priority):
    files = io.verify_manifest(args.prior / "preflight/plan", cdd.batch.PLAN)
    plan = json.loads(files["plan.json"])
    check(priority["base"] == cdd.frozen.BASE and priority["metadata_only"] is True
          and priority["helper"] == digest(io.read(Path(cdd.frozen.__file__)))
          and priority["plan"] == digest(files["plan.json"]) and plan["sources"] == q.HASHES
          and plan["stored_cap"] == q._MAX_CLASSIFICATIONS
          and io.revision(f"{BASE}:data/grounding") == io.revision(f"{pilot.d.BASE}:data/grounding")
          == io.revision(plan["base"] + ":data/grounding"), "priority or source drift")
    inventory = json.loads(io.pinned(args.prior / "inventory/full.json", plan["index_sha256"]["full.json"]))
    check(inventory["base"] == plan["base"] and inventory["stage"] == "full"
          and len(inventory["rows"]) == plan["registry_gaps"], "inventory drift")
    facts, bound, _ = pilot.d.qualification()
    closed, avoid, blocked, reserved = (set(files[k + ".txt"].decode().splitlines()) for k in
                                       ("excluded-traits", "avoided-carriers", "held-carriers", "reserved-pfam"))
    check(facts <= closed and reserved <= avoid and len(bound) == plan["history"]["bound_paths"],
          "historical exclusion drift")
    earlier = io.pinned(args.prior / "batch/full.json", PREVIOUS)
    check(earlier == io.read(args.prior / "batch/repeat.json"), "historical replay drift")
    limits = cdd.batch.prefix.extend(closed, avoid, blocked, bound, json.loads(earlier)["rows"],
                                     json.loads(files["proposal.json"]), reserved)
    for row in json.loads(io.pinned(args.cdd, CDD))["rows"]:
        limits.closed.add(row["trait_id"])
        limits.paths.add(row["record_path"])
        limits.avoid.add(row["protein_id"])
        if row["disposition"] == "held":
            limits.blocked.add(row["protein_id"])
    return inventory["rows"], limits, plan["index_sha256"]["full.json"]


def ordered(queue, inventory, refs, locations, limits):
    """Copy the named slice without applying a selector or changing the order."""
    pfam = [(pos, r) for pos, r in enumerate(queue, 1) if r["source"] == "Pfam"]
    selected = [(pos, r) for pos, r in pfam if r["name"] == "current"]
    ids = {r["trait_id"] for _, r in selected}
    check(len(selected) == len(ids) == 35 and sum(r["name"] == "earlier" for _, r in pfam) == 20
          and len({r["path"] for _, r in selected}) == 35, "wrong frozen slice")
    gaps = {g["trait_id"]: g for g in inventory if g["trait_id"] in ids}
    groups, carriers = [], Counter()
    for rank, (pos, lead) in enumerate(selected, 1):
        trait, path = lead["trait_id"], lead["path"]
        gap = gaps[trait]
        check(lead["route"] == "source_review" and re.fullmatch(r"Pfam:PF[0-9]{5}", trait)
              and re.fullmatch(r"data/traits/sequence/(domain|family)/pfam/[^/]+\.yaml", path)
              and path.endswith("-" + trait.split(":")[1].lower() + ".yaml")
              and trait not in limits.closed and path not in limits.paths
              and all(gap[k] == lead[k] for k in ("source", "path", "blob", "trait_id"))
              and len({o[0] for o in lead["options"]}) == len(lead["options"]) == lead["support"]
              and len({o[2] for o in lead["options"]}) == lead["taxa"], "trait or reservation drift")
        options = []
        for alternative, (pid, number, taxon) in enumerate(lead["options"], 1):
            ref = refs[pid]
            match = dict(protein_id=pid, number=number, profile=True, stored=True)
            check(pid not in limits.avoid and pid not in limits.blocked and (trait, pid) != PFAM_HOLD
                  and ref["reviewed"] is True and ref["uniprot_release"] == q.RELEASE
                  and taxon == ref["taxon_id"] and taxon in pilot.d.TAXA and type(number) is int and number > 0
                  and equal_json([m for m in gap["matches"] if m["protein_id"] == pid], [match]),
                  "held carrier or original association drift")
            line, sha = locations[pid]
            options.append(dict(alternative=alternative, protein_id=pid, example_number=number, taxon_id=taxon,
                                registry_line=line, registry_row_sha256=sha))
            carriers[pid] += 1
        groups.append(dict(rank=rank, priority_position=pos, trait_id=trait, record_path=path, blob=lead["blob"],
                           options=options))
    check(Counter(len(g["options"]) for g in groups) == {1: 34, 2: 1} and len(carriers) == 32,
          "lost or additional option")
    first = next(g for g in groups if len(g["options"]) == 1)
    check(carriers[first["options"][0]["protein_id"]] == 1, "control shares another slot")
    return groups, first, gaps


def prepare(args, code):
    priority = json.loads(io.pinned(args.priority, cdd.PRIORITY))
    inventory, limits, index_sha = history(args, priority)
    raw = io.blob(BASE, q.REGISTRY)
    check(digest(raw) == q.HASHES["registry"] and raw == io.read(ROOT / q.REGISTRY), "registry drift")
    refs, locations = {}, {}
    for i, line in enumerate(BytesIO(raw), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in refs, "duplicate registry entry")
        refs[pid], locations[pid] = ref, (i, digest(line))
    groups, first, gaps = ordered(priority["private_review_order"], inventory, refs, locations, limits)
    if args.stage == "plan":
        for key in ("profiles", "dat", "fasta"):
            check(pilot.d.file_hash(getattr(args, key)) == q.HASHES[key], "source file drift")
    plan = serialized(dict(base=BASE, tree=TREE, code=code, priority_sha256=cdd.PRIORITY, prior_plan=cdd.batch.PLAN,
                           prior_batch=PREVIOUS, cdd_sha256=CDD, inventory_sha256=index_sha, sources=q.HASHES,
                           release=q.RELEASE, stored_cap=q._MAX_CLASSIFICATIONS, rows=groups, control_rank=first["rank"],
                           closed_traits=len(limits.closed), excluded_paths=len(limits.paths), avoided=len(limits.avoid),
                           held_carriers=len(limits.blocked), reserved_pfam=len(limits.reserved), earlier_excluded=20,
                           metadata_only=True, visits=0, writes=0, substitutions=False, backfill=False))
    return SimpleNamespace(plan=plan, groups=groups, first=first, gaps=gaps, refs=refs, locations=locations)


def membership(trait, raw):
    """Swiss-Prot Pfam DR requires an exact accession, model name and positive copy count."""
    accession = trait.removeprefix("Pfam:")
    check(re.fullmatch(r"PF[0-9]{5}", accession) and trait == "Pfam:" + accession, "invalid Pfam accession")
    prefix = f"DR   Pfam; {accession};"
    matches = [(n, s) for n, s in enumerate(raw.decode().splitlines(), 1) if s.startswith(prefix)]
    if len(matches) != 1 or not re.fullmatch(re.escape(prefix) + r" [^;\s]+; [1-9][0-9]*\.", matches[0][1]):
        return None
    return matches[0][0]


def inspect(group, option, doc, data, spans):
    pid, trait = option["protein_id"], group["trait_id"]
    refs, _, profiles, dat, _ = data
    profile = profiles[pid][0]
    info, changed, crossrefs, classes = q.identity(pid, data)
    check(info["taxon_id"] == option["taxon_id"] and info["registry_line"] == option["registry_line"]
          and info["registry_row_sha256"] == option["registry_row_sha256"], "identity drift")
    line = membership(trait, dat[pid])
    snapshot = _snapshot(SimpleNamespace(trait_id=trait, protein_id=pid), doc, refs, profile, changed, classes)
    reasons = list(snapshot["issues"])
    if line is None or trait not in crossrefs:
        reasons.append("missing_or_ambiguous_pfam_dr")
    if profile["traits"].count(trait) != 1 or profile["axes"].get(trait) != "SEQUENCE":
        reasons.append("profile_membership")
    if snapshot.get("example_number") != option["example_number"]:
        reasons.append("example_slot")
    if reasons:
        return dict(option, disposition="held", reasons=reasons)
    info.pop("primary_accession")
    return dict(option, **{k: v for k, v in info.items() if k not in option}, disposition="source_verified",
                reasons=[], source_spans=spans, nonfragment=True, dat_dr_line=line, snapshot=snapshot,
                profile_membership_index=profile["traits"].index(trait), schema_and_semantics="pass")


def visit(args, state, groups):
    """Check record scope before consulting sources. Preserve whole-carrier holds."""
    docs, blocked = {}, {}
    for g in groups:
        path, oid = g["record_path"], g["blob"]
        check(io.revision(f"{BASE}:{path}") == io.revision(f"{cdd.frozen.BASE}:{path}") == oid, "Git blob drift")
        raw = io.blob(BASE, path)
        doc = yaml.safe_load(raw)
        check(doc["identifier"] == g["trait_id"] and doc["trait_axis"] == "SEQUENCE", "wrong record")
        docs[path] = (doc, digest(raw))
        if pilot.tail.record_blocked(pilot.old, path, doc) or pilot.tail.restricted(pilot.old, cdd.text_fields(doc)):
            for o in g["options"]:
                blocked.setdefault(o["protein_id"], "record_scope")
            continue
        status, gap = pilot.refresh.index.entry(doc, path, oid, state.refs)
        check(status == "match" and equal_json(gap, state.gaps[g["trait_id"]]), "original example drift")
        pilot.d.check_record(doc, path, state.refs)
    ids = {o["protein_id"] for g in groups for o in g["options"]} - blocked.keys()
    spans = {}
    if ids:
        data = (state.refs, state.locations, q.indexed_lines(args.profiles, "accession", ids, q.HASHES["profiles"]),
                q.dat_index(args.dat, ids), q.fasta_index(args.fasta, ids))
        for pid in sorted(ids):
            check(not q.validate_protein_reference(state.refs[pid], path=Path(q.REGISTRY),
                                                   line=state.locations[pid][0]), "invalid registry reference")
            reason = cdd.screen(pid, data)
            if reason:
                blocked[pid] = reason
            else:
                spans[pid] = pilot.metadata_context(data[3][pid])[0]
    results = []
    for g in groups:
        doc, sha = docs[g["record_path"]]
        options = []
        for o in g["options"]:
            pid = o["protein_id"]
            options.append(dict(o, disposition="held", reasons=[blocked[pid]]) if pid in blocked
                           else inspect(g, o, doc, data, spans[pid]))
        disposition = "ambiguous" if len(options) > 1 else options[0]["disposition"]
        results.append(dict(g, record_sha256=sha, options=options, disposition=disposition))
    return results


def run(args, state, saved):
    def receipt(stage, rows):
        return serialized(dict(base=BASE, stage=stage, plan_sha256=digest(state.plan), sources=q.HASHES,
                               control_sha256=digest(saved) if stage == "full" else None, rows=rows, visits=len(rows),
                               options=sum(len(r["options"]) for r in rows), pending=len(state.groups) - len(rows),
                               dispositions=Counter(r["disposition"] for r in rows), source_only=True, writes=0,
                               role_claims=0, site_claims=0, qualifications=0, promotions=0, links=0, backfill=False,
                               substitutions=False))

    first, = visit(args, state, [state.first])
    one = receipt("control", [first])
    if args.stage == "control":
        return one
    check(saved == one, "control replay differs")
    if args.stage == "repeat":
        return one
    check(args.stage == "full" and args.release_full, "separate full release required")
    rest = visit(args, state, [g for g in state.groups if g != state.first])
    rows = sorted([first, *rest], key=lambda r: r["rank"])
    check([r["rank"] for r in rows] == list(range(1, len(state.groups) + 1)), "lost original order")
    return receipt("full", rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("stage", choices=("plan", "control", "repeat", "full"))
    parser.add_argument("--dry-run", required=True, action="store_true")
    for key in ("priority", "prior", "cdd", "profiles", "dat", "fasta", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    parser.add_argument("--release-full", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    out = args.out
    check(out.resolve() == out and out.parent == ROOT.parent and out != ROOT
          and bool(args.plan_sha256) == (args.stage != "plan")
          and bool(args.control_sha256) == (args.stage in {"repeat", "full"})
          and args.release_full == (args.stage == "full"), "invalid gate")
    code = guard()
    state = prepare(args, code)
    if args.stage == "plan":
        out.mkdir(mode=0o700)
        raw = state.plan
    else:
        check(io.pinned(out / "plan.json", args.plan_sha256) == state.plan, "plan drift")
        saved = io.pinned(out / "control.json", args.control_sha256) if args.control_sha256 else None
        if args.release_full:
            check(io.pinned(out / "repeat.json", args.control_sha256) == saved, "prior repeat drift")
        raw = run(args, state, saved)
    check(guard() == code, "checkout drift")
    io.save(out, args.stage + ".json", raw, True)


if __name__ == "__main__":
    main()
