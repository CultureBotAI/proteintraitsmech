"""PTM #1954 and #1960, 2026-12-28. Limit the original 73 identities to the 70 in scope.

Run from an isolated checkout of the merged tree with -B. Supply the private
sequence-round-20261228 directory as --round and its follow-up archive as
--reconciliation. Keep stdout private. Inspect a
one-record plan before --apply with --plan and --plan-sha256. Repeat the same
apply for zero writes. After independent readback pass --first and --first-sha256
from the first apply to rest at all stages. No role, site or qualification edits.

The separate inspect mode checks sources and projected bytes against the
original preview commit. It cannot produce an application plan or write records.

Keep historical receipts immutable. For the #1961 review save the revised
m5_registry_scope_1960.py one, all, and repeated all receipts under
--reconciliation/review-1961 as review-one.json, review-all.json and
review-repeat.json. Replay of the original application itself requires the
archived installer from 7f278fa54984, since plans include the helper digest.
"""

import sys

# Refuse before any local import can create cache files in the guarded checkout.
if __name__ == "__main__" and not sys.dont_write_bytecode:
    raise SystemExit("use Python -B to prevent bytecode writes")

import argparse
import json
from pathlib import Path

import yaml

import m5_registry_component_install as prior
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

q, io = prior.q, prior.install
TREE = "2d6f6009b9ff27efaccfaf5cf341414a82703fc8"
PREVIEW = "cc1aeae667ecb61096c04082c27e85dffc1f8261"
BRANCH = "curation/registry-round-identities-20261228"
SCRIPT = "scripts/adhoc/m5_registry_round_install.py"
PINS = {
    "registry/.temp/batch.json": "fd3cd452c0ba468084306a7690e188ba143e368a6c943191a18ee9301d53008e",
    "registry/.temp/batch-verified.json": "40da9d683d1c5882722c8b859d67d4bfc06ce41b3013c9e55dae81da37b9dbed",
    "context/batch.json": "65d9cbd0430b8ca5e5ba7d4af6f9c6cb7596203b1e0dd24ca978db437c0e2518",
    "context/repeat.json": "65d9cbd0430b8ca5e5ba7d4af6f9c6cb7596203b1e0dd24ca978db437c0e2518",
    "context/index-full-pinned.json": "636b8d68c8ce31ecda50ea2a121be6031704c65530912ec0889d40772b042939",
    "context/joined-final.json": "da8c825e32865eb8edc6961cd816f32ba1e37f698207b8aecda55701e649d49b",
    "lead/registry-qa.md": "dbffee2ec3270c86e7b3ffbc999083cf435afb818ea3e0852441edc66cf3729f",
    "lead/context-qa.md": "a393e8c10dfef465c6c4847290129f7a64118797f8ec0236924e517a5986273f",
}
REVIEWED = 73
COUNT = 70
HELD = [41, 45, 46]
SCOPE = {
    "lead/batch-qa.md": "50f6461b6a4809ddd84fccd439a93903aef9d706779476d88a6223b8adf44b76",
    "scope-one.json": "5ef7eb73b14d96fab44e7db8d89507b9c32b3e9a9437bd61a37de839e7a57448",
    "scope-all.json": "22302ff2caaf9a1248d0eaf667a39c9b8238cdda7fe8d21de4c0b804567aedf1",
    "scope-repeat.json": "22302ff2caaf9a1248d0eaf667a39c9b8238cdda7fe8d21de4c0b804567aedf1",
    "continuation/receipts/SHA256SUMS": "94f5c38f233d3bfb301f34828d3a5fb7e7c850327464453068118909e71ea57d",
    "review-1961/review-one.json": "8c968e57f4693e3aa09b973a69c138ea012d858c8c21e993423abc0e0e77a669",
    "review-1961/review-all.json": "c30b0665c3cc19b6fc03248c329224da468f8eec639f8e16b976c20dfba47ce2",
    "review-1961/review-repeat.json": "c30b0665c3cc19b6fc03248c329224da468f8eec639f8e16b976c20dfba47ce2",
}


def workspace(base):
    check(ROOT == Path.cwd() and Path(__file__).resolve() == ROOT / SCRIPT
          and io.revision("HEAD^{tree}") == TREE and io.revision("HEAD") == base
          and io.revision("refs/heads/main") == io.revision("refs/remotes/origin/main") == base
          and q.git("branch", "--show-current").decode().strip() == BRANCH, "wrong checkout")
    check(not q.git("diff", "--cached", "--name-only", base), "unexpected staged files")
    others = q.git("ls-files", "--others", "-z", "--", "scripts", "src", "data", "conf")
    extra = set(others.decode().split("\0")) - {""}
    lock = "data/grounding/.grounding-registries.lock"
    if lock in extra:
        check((ROOT / lock).resolve() == ROOT / lock and (ROOT / lock).is_file(), "unexpected lock path")
        extra.remove(lock)
    check(extra == {SCRIPT}, "unexpected inputs")
    return digest(io.read(ROOT / SCRIPT))


def select(batch, context):
    check(len(batch["skipped"]) == 53 and batch["writes"] == context["writes"] == 0
          and batch["promotions"] == context["promotions"] == 0
          and all(r["disposition"] in {"identity_only", "outside_stored_cap"} for r in context["rows"]),
          "wrong reviewed scope")
    rows = batch["rows"] + [r for r in context["rows"] if r["disposition"] == "identity_only"]
    holds = batch["skipped"] + [r for r in context["rows"] if r["disposition"] == "outside_stored_cap"]
    check(len(batch["rows"]) == 50 and len(context["rows"]) == 25 and len(rows) == REVIEWED
          and len(holds) == 55 and len({r["trait_id"] for r in rows + holds}) == REVIEWED + len(holds),
          "wrong identity partition")
    io.check_unique(rows, [])
    check(pair(rows[0]) == ("InterPro:IPR018808", "UniProtKB:P25623"), "wrong first carrier")
    # Never pass provisional role notes, coordinates, or raw source excerpts to the writer.
    keys = ("trait_id", "protein_id", "record_path", "record_sha256", "blob", "example_number",
            "added_fields", "projected_sha256", "unchanged_siblings", "prior")
    return [{k: row[k] for k in keys} for row in rows]


def inputs(root):
    data = {path: io.pinned(root / path, sha) for path, sha in PINS.items()}
    summary = json.loads(data["context/joined-final.json"])
    check(summary["identity_previews"] == REVIEWED and summary["role_review"]["direct_role_approvals"] == 0
          and summary["siblings_unchanged"] == 363 and summary["writes"] == summary["promotions"] == 0,
          "unrecognized QA summary")
    return select(json.loads(data["registry/.temp/batch.json"]), json.loads(data["context/batch.json"]))


def reconcile(rows, review):
    decisions = review["rows"]
    check(review["stage"] == "all" and review["base"] == PREVIEW
          and review["qa"] == SCOPE["lead/batch-qa.md"]
          and review["manifest"] == SCOPE["continuation/receipts/SHA256SUMS"]
          and review["control_sha256"] == SCOPE["scope-one.json"]
          and review["selection"] == digest(serialized(rows))
          and review["writes"] == review["approvals"] == 0
          and len(decisions) == len(rows) == REVIEWED, "wrong reconciliation")
    keep, held, blocked = [], [], set()
    for rank, (row, decision) in enumerate(zip(rows, decisions, strict=True), 1):
        check(decision["rank"] == rank and decision["row_sha256"] == digest(serialized(row)),
              "reordered or changed projection")
        if decision["holds"] == []:
            keep.append(row)
        else:
            check("source" in decision["holds"], "unexpected hold")
            held.append(rank)
            blocked.add(row["protein_id"])
    check(held == review["held"] == HELD and len(keep) == review["remaining"] == COUNT
          and len(blocked) == 2 and blocked.isdisjoint(row["protein_id"] for row in keep),
          "cross-round hold drift")
    return keep


def held_carriers(earlier, later):
    """Carry exclusions both ways, including decisions made in the continuation."""
    blocked = {pid for pid, note in earlier["role_notes"].items() if note["decision"] == "hold"}
    blocked.update(pid for pid, note in later["carrier_context_only"].items()
                   if note["context"] == "hold")
    reasons = {"excluded_source", "retained_subject_hold", "retained_role_hold",
               "insufficient_positive_context"}
    blocked.update(r["protein_id"] for ledger in (earlier, later) for r in ledger["skipped"]
                   if r["reason"] in reasons)
    return blocked


def scope_ledgers(args):
    name = "registry/.temp/batch.json"
    earlier = json.loads(io.pinned(args.round.resolve() / name, PINS[name]))
    receipts = io.verify_manifest(args.reconciliation.resolve() / "continuation/receipts",
                                  SCOPE["continuation/receipts/SHA256SUMS"])
    return earlier, json.loads(receipts["batch.json"])


def recheck(original, revised, deferred):
    check(revised["control_sha256"] == SCOPE["review-1961/review-one.json"]
          and equal_json(revised["rows"], original["rows"])
          and revised["selection"] == original["selection"]
          and revised["held"] == original["held"] == HELD
          and revised["remaining"] == COUNT and revised["writes"] == revised["approvals"] == 0
          and len(deferred) == 37
          and equal_json(revised["deferred"], [
              dict(row_sha256=digest(serialized(r)), holds=[]) for r in deferred
          ]), "reviewed exclusions differ")


def screened(args):
    root = args.reconciliation.resolve()
    receipts = {path: io.pinned(root / path, sha) for path, sha in SCOPE.items()}
    review = json.loads(receipts["scope-all.json"])
    rows = reconcile(inputs(args.round.resolve()), review)
    earlier, later = scope_ledgers(args)
    recheck(review, json.loads(receipts["review-1961/review-all.json"]), later["rows"])
    blocked = held_carriers(earlier, later)
    check(blocked.isdisjoint(r["protein_id"] for r in rows + later["rows"]),
          "held carrier in installation or deferred scope")
    return rows


def image(base, row, refs):
    path = io.record_path(row)
    raw = io.blob(base, path)
    check(io.revision(f"{base}:{path}") == row["blob"] and digest(raw) == row["record_sha256"],
          "record drift")
    pins = row["added_fields"]
    check(equal_json(pins, io.identity_pins(refs[row["protein_id"]])), "registry drift")
    after = io.writer.render_link(raw, *pair(row), pins).encode()
    check(digest(after) == row["projected_sha256"], "projection drift")
    doc = yaml.safe_load(raw)
    matches = [i for i, ex in enumerate(doc["canonical_examples"], 1) if ex["protein_id"] == row["protein_id"]]
    check(doc["identifier"] == row["trait_id"] and matches == [row["example_number"]]
          and not q.sequence_backed(doc, path, refs), "stored example drift")
    return raw, after


def phase(scope, flags, applying):
    check(len(flags) == COUNT and scope in ("one", "rest"), "unexpected scope")
    start, stop = (0, 1) if scope == "one" else (1, COUNT)
    for end in ([start, stop] if applying else [start]):
        if flags == [True] * end + [False] * (COUNT - end):
            return start, stop, end == stop
    raise ValueError("partial, reordered or out-of-scope installation")


def inspect(args, count):
    check(count in (1, COUNT) and io.revision("HEAD") == PREVIEW and not io.git("diff", "--name-only", PREVIEW),
          "use the clean historical checkout")
    refs, _ = io.post.grounding(ROOT, False)
    rows = screened(args)[:count]
    for row in rows:
        path = io.record_path(row)
        before, after = image(PREVIEW, row, refs)
        check(io.read(ROOT / path) == before, "live file drift")
        for raw in (before, after):
            prior.preview.d.check_record(yaml.safe_load(raw), path, refs)
    check(not io.git("diff", "--name-only", PREVIEW), "input drift")
    return serialized(dict(mode="inspection_only", base=PREVIEW, checked=len(rows),
                           carriers=len({r["protein_id"] for r in rows}),
                           siblings=sum(r["unchanged_siblings"] for r in rows),
                           selection_sha256=digest(serialized(rows)), writes=0))


def live(scope, applying, base, rows, images):
    flags = [io.live_status(io.read(ROOT / io.record_path(r)), *im) == "already_linked"
             for r, im in zip(rows, images, strict=True)]
    state = phase(scope, flags, applying)
    paths = sorted(io.record_path(r) for r, hit in zip(rows, flags, strict=True) if hit)
    stats = io.git(*io.post.DIFF, "--numstat", base).decode().splitlines()
    check(stats == ["3\t0\t" + path for path in paths], "unexpected diff")
    io.git("diff", "--check", base)
    return state, io.git(*io.post.DIFF, *io.post.PATCH_FORMAT, base, "--", "data/traits")


def execute(args, expected, first):
    base = io.revision("HEAD")
    code = workspace(base)
    rows = screened(args)
    refs, _ = io.post.grounding(ROOT, False)
    images = [image(base, r, refs) for r in rows]
    state, patch = live(args.scope, args.apply, base, rows, images)
    start, stop, repeat = state
    common = dict(base=base, tree=TREE, helper_sha256=code, inputs=PINS, reconciliation=SCOPE, writes=0)
    if start:
        totals = prior.preview.previous.compare(rows[:1], images[:1], refs)
        one = serialized(dict(common, scope="one", rows=rows[:1], first_sha256=None))
        check(first == prior.preview.previous.receipt(one, rows[:1], totals, False),
              "first installation receipt differs")
    active = rows[start:stop]
    for row, renditions in zip(active, images[start:stop], strict=True):
        for raw in renditions:
            prior.preview.d.check_record(yaml.safe_load(raw), io.record_path(row), refs)
    plan = serialized(dict(common, scope=args.scope, rows=active, first_sha256=digest(first) if first else None))
    check(workspace(base) == code and live(args.scope, args.apply, base, rows, images) == (state, patch),
          "workspace changed")
    if not args.apply:
        return plan
    check(expected == plan, "plan changed")
    status = "already_linked" if repeat else "eligible"
    requests = [io.planned_row(r, n, status) for n, r in enumerate(active, start + 1)]
    before = io.metadata(rows)
    result = io.writer.apply_eligible(requests, ROOT)
    after = io.metadata(rows)
    final, new_patch = live(args.scope, True, base, rows, images)
    check(final == (start, stop, True), "incomplete installation")
    io.verify_write(requests, result, before, after, patch, new_patch, repeat)
    for row in rows[:start] + rows[stop:]:
        name = io.record_path(row)
        check(before[name] == after[name], "unexpected write")
    totals = prior.preview.previous.compare(rows[:stop], images[:stop], refs)
    return prior.preview.previous.receipt(plan, active, totals, repeat)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("one", "rest", "inspect-one", "inspect-all"))
    parser.add_argument("--round", type=Path, required=True)
    parser.add_argument("--reconciliation", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    for key in ("first", "plan"):
        parser.add_argument("--" + key, type=Path)
        parser.add_argument("--" + key + "-sha256")
    args = parser.parse_args()
    if args.scope.startswith("inspect-"):
        check(not args.apply and all(v is None for v in
              (args.plan, args.plan_sha256, args.first, args.first_sha256)), "inspection is read-only")
        sys.stdout.buffer.write(inspect(args, 1 if args.scope == "inspect-one" else COUNT))
        return
    for needed, path, sha in [(args.apply, args.plan, args.plan_sha256),
                              (args.scope == "rest", args.first, args.first_sha256)]:
        check((path and sha) if needed else path is None and sha is None, "missing or unexpected receipt")
    plan = io.pinned(args.plan, args.plan_sha256) if args.apply else None
    first = io.pinned(args.first, args.first_sha256) if args.scope == "rest" else None
    sys.stdout.buffer.write(execute(args, plan, first))


if __name__ == "__main__":
    main()
