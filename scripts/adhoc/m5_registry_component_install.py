"""PTM #1945 and #1946, 2026-12-27. Install the 55 reviewed legacy links only.

Use the dedicated branch at BASE. Keep this helper unstaged during execution.
--work-root contains the private M5 v2 receipts and frozen inputs. --main
supplies the profile archive. Use Python -B. Keep stdout and stderr private.

Run one as a dry run. Inspect the saved plan before supplying --apply --plan
ABSOLUTE_PATH --plan-sha256 DIGEST. Repeat that application to verify no writes.
Independently check the installed control. Only then repeat those three calls
for rest with --first ABSOLUTE_APPLY_RECEIPT --first-sha256 DIGEST each time.
No discovery, qualification, source fetches or coordinate changes.
"""

import argparse
import json
from pathlib import Path
import sys

import m5_registry_component_preview as preview
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

install, q = preview.install, preview.q
BASE = "b5a3d6b3f92c396fb7aec6ac96a292abe5b5f376"
TREE = "c6bc37517fc77f55e1e3616b073278258c032d3d"
BRANCH = "curation/registry-component-identities"
HELPER = "scripts/adhoc/m5_registry_component_install.py"
ARCHIVE = "registry-component-preview-20261227/v2"
CONTROL = "ff74b2a853f74619cf251ad5cba918810f14bc50df72702ed3fff783b425febf"
BATCH = "f8f6aef3662b69ad2762c3376aaa458c114927b0f60ea3500b10bafdfb1d9730"
QA = "36bdc09ca2cf76185636a1565f549833e8b2fe4e385a96d169d9962113c7db51"
COUNT = 55


def check_untracked(root, paths):
    """The registry's persistent lock is expected after validation. Never remove it."""
    lock = "data/grounding/.grounding-registries.lock"
    if lock in paths:
        path = root / lock
        check(path.is_file() and path.resolve() == path, "unexpected registry lock path")
    check(sorted(p for p in paths if p != lock) == [HELPER], "unexpected inputs")


def workspace(applying):
    check(Path.cwd() == ROOT and Path(__file__).resolve() == ROOT / HELPER
          and install.revision("HEAD") == BASE and install.revision("HEAD^{tree}") == TREE
          and q.git("branch", "--show-current").decode().strip() == BRANCH, "wrong installation checkout")
    if applying:
        check(install.revision("refs/heads/main") == install.revision("refs/remotes/origin/main") == BASE,
              "verify the merged release before installation")
    check(not q.git("diff", "--cached", "--name-only", BASE), "staged changes")
    others = q.git("ls-files", "--others", "-z", "--", "scripts", "src", "data", "conf")
    check_untracked(ROOT, others.decode().removesuffix("\0").split("\0"))
    for module in (preview, preview.previous, preview.adapter, preview.pre, preview.d,
                   preview.pre.review, preview.plant, q, install, install.writer, install.post):
        path = Path(module.__file__).resolve()
        check(install.read(path) == install.blob(BASE, path.relative_to(ROOT).as_posix()), "code drift")
    return digest(install.read(ROOT / HELPER))


def inputs(work):
    archive = work / ARCHIVE
    install.pinned(archive / "lead-batch-qa.md", QA)
    raw = install.pinned(archive / "batch.json", BATCH)
    check(install.pinned(archive / "repeat.json", BATCH) == raw, "batch replay drift")
    control = install.pinned(archive / "control.json", CONTROL)
    batch = json.loads(raw)
    rows = batch["rows"]
    check(batch["control_sha256"] == CONTROL and batch["helper_sha256"] == preview.d.file_hash(
        Path(preview.__file__).resolve()) and batch["base"] == preview.BASE
        and batch["source_sha256"] == q.HASHES and batch["stage"] == "batch"
        and batch["status"] == "preview_only" and batch["writes"] == batch["promotions"] == 0
        and len(rows) == COUNT and len(batch["skipped"]) == 61
        and equal_json(json.loads(control)["rows"], rows[:1]), "wrong reviewed batch")
    install.check_unique(rows, [])
    return raw, control, batch


def replay(work, main, raw, control, batch):
    """Rebuild the complete partition and projection bytes from the fixed Git and source inputs."""
    ad, d = preview.adapter, preview.d
    check(install.revision(f"{BASE}:data") == install.revision(f"{preview.BASE}:data")
          and install.revision(f"{BASE}:data/grounding") == install.revision(f"{d.BASE}:data/grounding"),
          "data changed since review")
    refs, _ = install.post.grounding(ROOT, False)
    catalog = json.loads(install.pinned(work / ad.CATALOG, d.CATALOG))
    config = {"inputs": {"dat": str(work / ad.DAT), "fasta": catalog["local_path"],
                         "profiles": str(main / "data/profiles/profiles.jsonl")}}
    paths, links, indexes = ad._sources(work, config, BASE)
    closed, reserved = preview.exclusions(work, links)
    facts, bound, manifests = d.qualification()
    groups = preview.shortlist(links, refs, closed | facts)
    ids = {pid for group in groups.values() for pid in group}
    check(digest(serialized(list(groups.items()))) == batch["order_sha256"]
          and digest(serialized(sorted(closed | facts))) == batch["excluded_sha256"]
          and equal_json(manifests, batch["manifests"]), "review scope drift")
    sources = (*indexes, q.dat_index(paths["dat"], ids), q.fasta_index(paths["fasta"], ids))
    ad._shared_pins(reserved, sources)
    records = ad._records(BASE)
    meta = {key: batch[key] for key in (
        "base", "tree", "helper_sha256", "source_sha256", "manifests", "previous_batch_sha256",
        "excluded_sha256", "order_sha256", "traits", "profile_pairs", "profile_proteins")}
    rebuilt = preview.preview("batch", meta, groups,
                              lambda t, ps: preview.project(t, ps, records, sources, bound), control)
    check(rebuilt == raw, "reviewed projections or skips differ")
    return refs


def images(row):
    path = install.record_path(row)
    raw = install.blob(BASE, path)
    check(install.revision(f"{BASE}:{path}") == row["blob"] and digest(raw) == row["record_sha256"],
          "wrong preimage")
    new = install.writer.render_link(raw, *pair(row), row["added_fields"]).encode()
    check(digest(new) == row["projected_sha256"], "wrong postimage")
    return raw, new


def phase(scope, flags, applying):
    """Only the exact before/after states of the requested scope are admissible."""
    check(scope in ("one", "rest") and len(flags) == COUNT, "invalid scope")
    start, end = (0, 1) if scope == "one" else (1, COUNT)
    if flags == [True] * start + [False] * (COUNT - start):
        return start, end, False
    check(applying and flags == [True] * end + [False] * (COUNT - end), "mixed or out-of-order state")
    return start, end, True


def live(scope, rows, pairs, applying):
    flags = [install.live_status(install.read(ROOT / install.record_path(r)), *image) == "already_linked"
             for r, image in zip(rows, pairs, strict=True)]
    state = phase(scope, flags, applying)
    paths = sorted(install.record_path(r) for r, linked in zip(rows, flags, strict=True) if linked)
    stats = install.git(*install.post.DIFF, "--numstat", BASE).decode().splitlines()
    check(stats == ["3\t0\t" + p for p in paths], "unexpected changes")
    install.git("diff", "--check", BASE)
    patch = install.git(*install.post.DIFF, *install.post.PATCH_FORMAT, BASE, "--", "data/traits")
    return state, patch


def plan(scope, rows, code, first=None):
    return serialized(dict(scope=scope, base=BASE, tree=TREE, helper_sha256=code, batch_sha256=BATCH,
                           qa_sha256=QA, first_sha256=first, rows=rows, writes=0))


def execute(args, expected, first):
    code = workspace(args.apply)
    work = args.work_root.resolve()
    raw, control, batch = inputs(work)
    rows = batch["rows"]
    pairs = [images(r) for r in rows]
    state, patch = live(args.scope, rows, pairs, args.apply)
    start, end, repeat = state
    refs = replay(work, args.main.resolve(), raw, control, batch)
    first_sha = None
    if start:
        totals = preview.previous.compare(rows[:1], pairs[:1], refs)
        first_plan = plan("one", rows[:1], code)
        check(first == preview.previous.receipt(first_plan, rows[:1], totals, False),
              "first installation receipt differs")
        first_sha = digest(first)
    active = rows[start:end]
    proposal = plan(args.scope, active, code, first_sha)
    check(workspace(args.apply) == code and live(args.scope, rows, pairs, args.apply) == (state, patch),
          "inputs changed during preflight")
    if not args.apply:
        return proposal
    check(expected == proposal, "inspected plan differs")
    status = "already_linked" if repeat else "eligible"
    requests = [install.planned_row(r, rank, status) for rank, r in enumerate(active, start + 1)]
    before = install.metadata(rows)
    applied = install.writer.apply_eligible(requests, ROOT)
    after = install.metadata(rows)
    final, new_patch = live(args.scope, rows, pairs, True)
    check(final == (start, end, True), "incomplete installation")
    install.verify_write(requests, applied, before, after, patch, new_patch, repeat)
    for row in rows[:start] + rows[end:]:
        path = install.record_path(row)
        check(before[path] == after[path], "out-of-scope record touched")
    totals = preview.previous.compare(rows[:end], pairs[:end], refs)
    return preview.previous.receipt(proposal, active, totals, repeat)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("one", "rest"))
    parser.add_argument("--work-root", required=True, type=Path)
    parser.add_argument("--main", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    for name in ("first", "plan"):
        parser.add_argument("--" + name, type=Path)
        parser.add_argument("--" + name + "-sha256")
    args = parser.parse_args(argv)
    check((args.first and args.first_sha256) if args.scope == "rest" else
          args.first is None and args.first_sha256 is None, "unexpected or missing first receipt")
    check((args.plan and args.plan_sha256) if args.apply else
          args.plan is None and args.plan_sha256 is None, "unexpected or missing plan")
    first = install.pinned(args.first, args.first_sha256) if args.first else None
    expected = install.pinned(args.plan, args.plan_sha256) if args.plan else None
    return execute(args, expected, first)


if __name__ == "__main__":
    sys.stdout.buffer.write(main())
