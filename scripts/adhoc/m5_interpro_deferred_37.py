"""PTM #1959 follow-up, 2026-12-28. Recheck the 37 deferred InterPro identities.

Use Python -B from the isolated branch at BASE with this untracked helper.
Supply --work-root (private M5 archives) and --profiles (frozen profiles.jsonl).
Save stdout privately. Run one, then one --apply --plan PATH --plan-sha256 SHA
twice, checking the result and zero-write repeat. For rest use the same steps
with --first PATH --first-sha256 SHA from the first successful single write.
A failed check stops the batch. Never substitute another accession or trait.
Only the registered writer may add the three identity fields.
"""

import sys

if __name__ == "__main__" and not sys.dont_write_bytecode:
    raise SystemExit("use Python -B to prevent bytecode writes")

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import m5_registry_round_install as previous
import m5_registry_tail_20261228 as tail
import index_registry_gaps as inventory
from m5_registry_batch_qa import ROOT, check, digest, equal_json, serialized

a, d, io, q, post = tail.a, tail.d, tail.io, tail.q, tail.p.previous
BASE = "d8d5d8f28ab5ca1783810bdecc16ec81d63af2e2"
TREE = "36bde4edd86318da6e8fa60dfde90600c5ec85af"
BRANCH = "curation/interpro-deferred-37-20261228"
SCRIPT = "scripts/adhoc/m5_interpro_deferred_37.py"
QA = "7cc612102b34153fcf9ed52c7244bb55157e4a9541cbc449ecc52c43ce084a1e"
COUNT = 37
FIELDS = ("trait_id", "protein_id", "record_path", "record_sha256", "blob", "example_number",
          "added_fields", "projected_sha256", "unchanged_siblings", "prior")


def workspace():
    check(ROOT == Path.cwd() and Path(__file__).resolve() == ROOT / SCRIPT
          and q.git("branch", "--show-current").decode().strip() == BRANCH
          and io.revision("HEAD^{tree}") == TREE and io.revision("HEAD") == BASE
          and io.revision("refs/heads/main") == io.revision("refs/remotes/origin/main") == BASE
          and io.revision(f"{BASE}:data/grounding") == io.revision(f"{d.BASE}:data/grounding"),
          "wrong checkout or grounding drift")
    check(not q.git("diff", "--cached", "--name-only", BASE), "unexpected staging")
    extra = set(q.git("ls-files", "--others", "-z", "--", "scripts", "src", "data", "conf")
                .decode().split("\0")) - {""}
    lock = "data/grounding/.grounding-registries.lock"
    if lock in extra:
        check((ROOT / lock).resolve() == ROOT / lock and (ROOT / lock).is_file(), "unexpected lock")
        extra.remove(lock)
    check(extra == {SCRIPT}, "unexpected inputs")
    return digest(io.read(ROOT / SCRIPT))


def partition(kept, earlier, batch):
    rows, skipped = batch["rows"], batch["skipped"]
    check(batch["base"] == tail.BASE and batch["revalidate_after_installations"] is True
          and batch["writes"] == batch["promotions"] == batch["approvals"] == 0
          and len(kept) == previous.COUNT and len(rows) == COUNT
          and [r["rank"] for r in rows] == list(range(1, COUNT + 1))
          and sorted(r["position"] for r in rows + skipped) == list(range(tail.FIRST, tail.LAST + 1))
          and all(r["trait_id"].startswith("InterPro:") for r in rows), "unexpected deferred scope")
    # Excluded records can have no candidate protein. Still reserve their traits and paths.
    io.check_unique(kept + rows, [])
    ledger = kept + rows + skipped
    check(len({r["trait_id"] for r in ledger}) == len({io.record_path(r) for r in ledger}) == len(ledger),
          "overlap with an excluded record")
    holds = previous.held_carriers(earlier, batch)
    check(holds.isdisjoint(r["protein_id"] for r in rows), "held carrier")
    return holds


def replay(state, batch, rows, records):
    """Recompute each saved selection and projection from the merged blobs and frozen sources."""
    used = {}
    for row in rows:
        trait, position = row["trait_id"], row["position"]
        path, oid, _, doc = records(trait)
        status, gap = inventory.entry(doc, path, oid, state.sources[0])
        check(status == "match" and equal_json(gap, state.sealed.index[trait]), "gap inventory drift")
        live, reason = tail.visit(state, records, position, trait, state.window[position - 1][1],
                                  batch["carrier_context_only"], used, False)
        check(not reason and equal_json(dict(live, rank=row["rank"]), row),
              f"deferred row {row['rank']} failed revalidation: {reason or 'projection drift'}")
    return [{key: row[key] for key in FIELDS} for row in rows]


def prepare(args):
    work = args.work_root.resolve()
    archive = SimpleNamespace(round=work / tail.ROUND, reconciliation=work / "registry-round-install-20261228")
    io.pinned(archive.reconciliation / "lead/install-qa.md", QA)
    kept = previous.screened(archive)
    earlier, batch = previous.scope_ledgers(archive)
    holds = partition(kept, earlier, batch)
    changes = q.git("diff", "--no-renames", "--name-only", tail.BASE, BASE, "--", "data/traits")
    check(sorted(changes.decode().splitlines()) == sorted(io.record_path(r) for r in kept)
          and all(digest(io.blob(BASE, io.record_path(r))) == r["projected_sha256"] for r in kept),
          "merged installation drift")

    sealed = tail.archives(work)
    catalog = json.loads(io.pinned(work / a.CATALOG, d.CATALOG))
    inputs = {"dat": str(work / a.DAT), "fasta": catalog["local_path"], "profiles": str(args.profiles.resolve())}
    stamps = {Path(v): tail.file_stamp(Path(v)) for v in inputs.values()}
    paths, links, indexes = a._sources(work, {"inputs": inputs}, BASE)
    refs = indexes[0]
    closed, bound, shared = tail.restrictions(work, sealed, links)
    window, total = sealed.old.shortlist(links, refs, closed)
    check(len(window) == total == tail.LAST and digest(serialized(window)) == sealed.plan["window_sha256"],
          "historical selection drift")
    prefix = tail.prior_prefix(sealed, window)
    closed.update(r["trait_id"] for r in prefix + batch["skipped"] + kept)
    visits = {r["position"]: r["protein_id"] for r in prefix if r.get("protein_id")}
    subjects = {visits[n] for n in sealed.roles["retain_subject_hold"]}
    limits = {visits[r["visit"]]: r["context"] for r in sealed.roles["provisional_labels_held"]}
    check(subjects <= holds and sealed.roles["direct_role_approvals"] == 0, "lost prior hold")

    rows = batch["rows"][:1] if args.scope == "one" else batch["rows"]
    ids = {r["protein_id"] for r in rows}
    sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
    a._shared_pins(shared + earlier["rows"], sources)
    state = SimpleNamespace(sealed=sealed, window=window, closed=closed, bound=bound, sources=sources,
                            holds=holds, subjects=subjects, limits=limits)
    selected = replay(state, batch, rows, a._records(BASE))
    check(all(tail.file_stamp(p) == stamp for p, stamp in stamps.items()), "source changed during replay")
    return refs, selected


def live(rows, images, start, applying):
    flags = [io.live_status(io.read(ROOT / io.record_path(r)), *pair) == "already_linked"
             for r, pair in zip(rows, images, strict=True)]
    repeat = all(flags)
    check((applying and repeat) or flags == [True] * start + [False] * (len(rows) - start),
          "partial or out-of-order installation")
    expected = sorted("3\t0\t" + io.record_path(r) for r in (rows if repeat else rows[:start]))
    check(io.git(*io.post.DIFF, "--numstat", BASE).decode().splitlines() == expected, "unexpected diff")
    io.git("diff", "--check", BASE)
    return repeat, io.git(*io.post.DIFF, *io.post.PATCH_FORMAT, BASE, "--", "data/traits")


def execute(args, expected, first):
    code = workspace()
    refs, rows = prepare(args)
    start = int(args.scope == "rest")
    check(len(rows) == (COUNT if start else 1), "wrong stage size")
    images = [previous.image(BASE, r, refs) for r in rows]
    repeat, patch = live(rows, images, start, args.apply)
    common = dict(base=BASE, tree=TREE, helper_sha256=code, qa=QA, sources=q.HASHES,
                  receipts=previous.SCOPE, writes=0)
    if start:
        one = serialized(dict(common, scope="one", rows=rows[:1], first_sha256=None))
        totals = post.compare(rows[:1], images[:1], refs)
        check(first == post.receipt(one, rows[:1], totals, False), "first installation receipt differs")
    active = rows[start:]
    plan = serialized(dict(common, scope=args.scope, rows=active, first_sha256=digest(first) if first else None))
    check(workspace() == code and live(rows, images, start, args.apply) == (repeat, patch), "workspace drift")
    if not args.apply:
        return plan
    check(expected == plan, "plan changed")
    status = "already_linked" if repeat else "eligible"
    requests = [io.planned_row(r, n, status) for n, r in enumerate(active, start + 1)]
    before = io.metadata(rows)
    result = io.writer.apply_eligible(requests, ROOT)
    after = io.metadata(rows)
    complete, new_patch = live(rows, images, start, True)
    check(complete and workspace() == code, "incomplete installation or workspace drift")
    io.verify_write(requests, result, before, after, patch, new_patch, repeat)
    if start:
        path = io.record_path(rows[0])
        check(before[path] == after[path], "rewritten control")
    return post.receipt(plan, active, post.compare(rows, images, refs), repeat)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("one", "rest"))
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--profiles", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    for key in ("first", "plan"):
        parser.add_argument("--" + key, type=Path)
        parser.add_argument("--" + key + "-sha256")
    args = parser.parse_args()
    for needed, path, sha in [(args.apply, args.plan, args.plan_sha256),
                              (args.scope == "rest", args.first, args.first_sha256)]:
        check((path and sha) if needed else path is None and sha is None, "missing or unexpected receipt")
    plan = io.pinned(args.plan, args.plan_sha256) if args.apply else None
    first = io.pinned(args.first, args.first_sha256) if args.scope == "rest" else None
    sys.stdout.buffer.write(execute(args, plan, first))


if __name__ == "__main__":
    main()
