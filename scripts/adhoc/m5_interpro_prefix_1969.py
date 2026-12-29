"""M5 PTM after #1969, 2026-12-29. Seal the next eligible prefix and check rank 1.

Offline Python -B --dry-run with --archive (previous private InterPro lane),
--inventory (refreshed receipts), --work-root (frozen input root), --profiles
and --out (fresh private sibling). Inspect plan before control --plan-sha256,
then repeat with --control-sha256 as well. No historical checkout, main ref,
writer, role inference, backfill or batch execution.
"""

import argparse
import json
import os
from pathlib import Path
from types import SimpleNamespace

import m5_interpro_inventory_1969 as inv
import m5_interpro_next50_1966 as pilot
from m5_registry_batch_qa import ROOT, check, digest, equal_json, git, serialized

io, q, BASE = inv.io, inv.q, inv.BASE
OLD_PLAN = "3473541207421faf47c72b99e2da24e504736772035c434f4dc6fdf803b91f24"
LANDING = "3e973aa0d50693f404f4c76d1300358ecb442ae9b6a7e0d3bc90cf93b151e269"
RESERVED = "e89a134d7abf8bd3d2da9d3475c3e1e84797be209290f1e64ff6af7db8d23efb"
INVENTORY = {
    "plan.json": "b4ab591f32cd9c69e40377f041e3d74fbc487f83bb37cd31309a8f6d15b530a2",
    "control.json": "4a5262c92f293bbd3e4c4fa5a95c2b889f0c1e1e9926b4dc0e01b50854dc0a0a",
    "full.json": "96db100b49893cddddd5f9dce09c12dd2936a7ac23f523d5d6373fa15f422508",
}


def guard():
    code = inv.guard()
    check(io.revision(f"{pilot.d.BASE}:data/grounding") == io.revision(f"{BASE}:data/grounding")
          and q._MAX_CLASSIFICATIONS == 12 and q.RELEASE == "2026_03", "grounding or release drift")
    return dict(launcher=digest(io.read(Path(__file__).resolve())), index_launcher=code,
                selector=digest(io.read(Path(pilot.__file__).resolve())))


def extend(closed, avoid, blocked, bound, visits, proposals, reserved):
    """Reserve every old slot, including skipped positions on otherwise passing carriers."""
    check(len(visits) == len(proposals) and blocked <= avoid, "incomplete historical ledger")
    paths, carriers, holds = set(), set(), set()
    for n, (row, slot) in enumerate(zip(visits, proposals, strict=True), 1):
        trait, pid = pilot.pair(row)
        path = io.record_path(row)
        check(slot["rank"] == n and equal_json({k: row[k] for k in slot}, slot)
              and row["disposition"] in {"identity_preview", "held"}
              and trait not in closed and path not in paths and path not in bound and pid not in avoid,
              "prior substitution, overlap or changed order")
        closed.add(trait)
        paths.add(path)
        carriers.add(pid)
        if row["disposition"] == "held":
            holds.add(pid)
    check(holds.isdisjoint(r["protein_id"] for r in visits if r["disposition"] == "identity_preview"),
          "held carrier mixed with accepted links")
    return SimpleNamespace(closed=closed, paths=bound | paths, blocked=blocked | holds,
                           historical=avoid | carriers, reserved=reserved, avoid=avoid | carriers | reserved)


def history(folder):
    files = io.verify_manifest(folder / "preflight-v2/plan", OLD_PLAN)
    landing = io.verify_manifest(folder / "writer-rest", LANDING)
    previous = json.loads(files["plan.json"])
    visits = inv.historical(folder)
    patch = git("diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--full-index",
                inv.prior.BASE, BASE, "--", "data/traits")
    check(patch == landing["identity.patch"] and previous["base"] == inv.prior.BASE
          and previous["sources"] == q.HASHES and previous["order"] == pilot.ORDER, "previous release drift")
    for row in visits:
        path = io.record_path(row)
        key = "projected_sha256" if row["disposition"] == "identity_preview" else "record_sha256"
        check(digest(io.blob(BASE, path)) == row[key], "installation or hold drift")
    facts, bound, _ = pilot.d.qualification()
    catalogue = io.blob(BASE, "data/methods/yeast-plant-pfam-expansion.tsv")
    check(digest(catalogue) == RESERVED, "reservation catalogue drift")
    reserved = {pid for r in io.table(catalogue) for pid in r["lead_ids"].split(",")}
    closed, avoid, blocked = (set(files[k + ".txt"].decode().splitlines())
                              for k in ("excluded-traits", "avoided-carriers", "held-carriers"))
    before = previous["history"]
    check(len(closed) == before["closed_traits"] and len(avoid) == before["all_avoided_carriers"]
          and len(blocked) == before["held_carriers"] and facts <= closed, "missing historical exclusion")
    result = extend(closed, avoid, blocked, bound, visits, json.loads(files["proposal.json"]), reserved)
    held = [r for r in visits if r["disposition"] == "held"]
    result.totals = dict(previous_plan=OLD_PLAN, previous_batch=inv.BATCH, previous_landing=LANDING,
                         previous_traits=before["closed_traits"], previous_avoid=before["all_avoided_carriers"],
                         visits=len(visits), carriers=len({r["protein_id"] for r in visits}),
                         prior_holds=before["held"], added_holds=len(held), holds=before["held"] + len(held),
                         added_held_carriers=len({r["protein_id"] for r in held}),
                         prior_subject_union=before["subject_union"], historical_carriers=len(result.historical),
                         closed_traits=len(result.closed), bound_paths=len(bound), reservation_sha256=RESERVED,
                         pfam_reservations=len(reserved), all_avoided_carriers=len(result.avoid))
    return result


def seal(items, counts, full, limits, code):
    files = pilot.plan_files(items, counts, full, limits, code)
    plan = json.loads(files.pop("plan.json"))
    files["historical-carriers.txt"] = pilot.lines(limits.historical)
    files["reserved-pfam.txt"] = pilot.lines(limits.reserved)
    plan.update(base=BASE, tree=inv.TREE, trait_tree=inv.TRAITS, census=inv.CENSUS,
                index_sha256=INVENTORY, original_selection=OLD_PLAN, exhausted=len(items) < pilot.COUNT,
                files={k: digest(v) for k, v in files.items()})
    files["plan.json"] = serialized(plan)
    return files


def prepare(args, code):
    docs = {k: json.loads(io.pinned(args.inventory.resolve() / k, v)) for k, v in INVENTORY.items()}
    full = docs["full.json"]
    check(full["base"] == BASE and full["traits"] == inv.TRAITS and full["helper_sha256"] == code["index_launcher"]
          and full["control_sha256"] == INVENTORY["control.json"]
          and full["plan_sha256"] == INVENTORY["plan.json"], "wrong inventory")
    limits = history(args.archive.resolve())
    work = args.work_root.resolve()
    catalog = json.loads(io.pinned(work / pilot.a.CATALOG, pilot.d.CATALOG))
    config = dict(inputs=dict(dat=str(work / pilot.a.DAT), fasta=catalog["local_path"],
                              profiles=str(args.profiles.resolve())))
    paths, _, indexes = pilot.a._sources(work, config, BASE)
    if args.stage == "plan":
        for name in ("dat", "fasta"):
            check(pilot.d.file_hash(paths[name]) == q.HASHES[name], "source drift")
    items, counts = pilot.propose(full["rows"], indexes[0], indexes[1], limits)
    check(items and len(items) == min(sum(counts), pilot.COUNT), "empty or inconsistent prefix")
    return SimpleNamespace(files=seal(items, counts, full, limits, code), items=items, exclusions=limits,
                           indexes=indexes, paths=paths, inventory={r["trait_id"]: r for r in full["rows"]})


def control(state, pin):
    ids = {state.items[0]["protein_id"]}
    sources = (*state.indexes, q.dat_index(state.paths["dat"], ids), q.fasta_index(state.paths["fasta"], ids))
    records = pilot.a._records(BASE)
    rows = pilot.visit_prefix(state.items, lambda item: pilot.inspect_one(
        item, state.exclusions, state.inventory[item["trait_id"]], sources, records), 1)
    return serialized(dict(stage="control", base=BASE, plan_sha256=pin, sources=q.HASHES, rows=rows,
                           examined=len(rows), pending=len(state.items) - len(rows), writes=0,
                           promotions=0, approvals=0, projected=sum(r["disposition"] == "identity_preview"
                                                                   for r in rows), backfill=False))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "repeat"))
    parser.add_argument("--dry-run", action="store_true", required=True)
    for key in ("archive", "inventory", "work-root", "profiles", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    out = args.out
    check(out == out.resolve() and out.parent == ROOT.parent and out != ROOT
          and (args.stage != "plan") == bool(args.plan_sha256)
          and (args.stage == "repeat") == bool(args.control_sha256), "invalid output or pins")
    code = guard()
    state = prepare(args, code)
    check(guard() == code, "workspace drift")
    folder = out / "plan"
    if args.stage == "plan":
        out.mkdir(mode=0o700)
        folder.mkdir(mode=0o700)
        for name, raw in state.files.items():
            io.save(folder, name, raw, True)
        body = pilot.manifest(state.files)
        io.save(folder, "SHA256SUMS", body, True)
        pilot.verify_plan(folder, digest(body), state.files)
        return
    pilot.verify_plan(folder, args.plan_sha256, state.files)
    earlier = io.pinned(out / "control.json", args.control_sha256) if args.control_sha256 else None
    raw = control(state, args.plan_sha256)
    check(code == guard(), "workspace changed during control")
    pilot.verify_plan(folder, args.plan_sha256, state.files)
    io.save(out, args.stage + ".json", raw, True)
    if earlier is not None:
        check(raw == earlier == io.read(out / "control.json"), "control replay differs")


if __name__ == "__main__":
    main()
