"""PTM #1937 follow-up, 2026-12-27. Link only the 21 remaining legacy examples.

Use Python -B in a clean, dedicated BASE checkout with this file exported into
scripts/adhoc and unstaged. --work-root holds the sealed M5 inputs, --main the
full checkout with frozen profiles. Save all stdout and stderr privately.
For scope one, inspect the default plan before --apply --plan ABSOLUTE_FILE
--plan-sha256 DIGEST. Repeat to verify zero writes. After independent inspection
use scope rest with --first ABSOLUTE_APPLY_RECEIPT --first-sha256 DIGEST at
all stages. Repeat the plan/apply/replay sequence. No qualification or sites.
"""

import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import m5_yeast_identity_control as one
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

pre = one.pre
install = one.install
BASE = "06baa83144a85900d5918adc65536f3a7bb1f6f4"
TREE = "c0ed00f693ec5e3b3939829e3ef071a06479a3ef"
BRANCH = "curation/yeast-legacy-identity-followup"
HELPER = "scripts/adhoc/m5_yeast_identity_followup.py"
BATCH = "8f4218add6d542b2048387b60a0ec61782c61cb2afaaf11ff6699d19a9c37244"
CONTROL_APPLY = "0b55e8ce834fcda44794bba92cef75df5a919fd50c770925cc921eeb5ec8a6fd"
CONTROL_QA = "33f71a7f528c91b460ba760b16a52bc1232046c904086a6e3453438f6da42ab4"


def followup(rows, control, selected, root):
    """Preserve historical order. The merged control can never be a writer target."""
    check(len(rows) == len(selected) == 22 and pair(control) == root, "wrong cohort")
    targets = []
    for row, (packet, result) in zip(rows, selected, strict=True):
        check(pair(row) == pair(packet) == pair(result)
              and equal_json(row["position"], packet["position"])
              and row["packet_sha256"] == digest(serialized(packet))
              and row["role_review_sha256"] == digest(serialized(result)), "audit drift")
        if pair(row) == root:
            check(equal_json(row, control), "control drift")
        else:
            targets.append((row, packet, result))
    check(len(targets) == 21, "missing or repeated control")
    return targets


def inputs(work):
    archive = work / "yeast-identity-preflight-20261226/v1"
    batch = json.loads(install.pinned(archive / "batch.json", BATCH))
    control, = json.loads(install.pinned(archive / "control.json", one.CONTROL))["rows"]
    history = work / "yeast-identity-control-20261226"
    applied = json.loads(install.pinned(history / "apply.json", CONTROL_APPLY))
    install.pinned(history / "lead-installed-qa.md", CONTROL_QA)
    check(batch["control_sha256"] == one.CONTROL and batch["audit_sha256"] == pre.AUDIT
          and batch["helper_sha256"] == digest(install.read(Path(pre.__file__).resolve()))
          and applied["installed_sha256"] == control["projected_sha256"], "wrong release")
    audit, scope, first, prior, reserved, skips = pre.read_inputs(work)
    selected, root = pre.candidates(audit, scope, first)
    install.check_unique(reserved + prior + batch["rows"], skips)
    targets = followup(batch["rows"], control, selected, root)
    return control, targets, reserved


def workspace(applying):
    check(Path.cwd() == ROOT and Path(__file__).resolve() == ROOT / HELPER
          and install.revision("HEAD") == BASE and install.revision("HEAD^{tree}") == TREE
          and install.git("branch", "--show-current").decode().strip() == BRANCH, "wrong checkout")
    if applying:
        check(install.revision("refs/heads/main") == BASE, "confirm the merged control on main")
    check(not install.git("diff", "--cached", "--name-only", BASE)
          and install.git("ls-files", "--others", "--", "scripts", "src", "data").decode().splitlines()
          == [HELPER], "staged changes or unexpected inputs")
    for module in (one, pre, pre.q, install, one.writer, install.post, pre.review, pre.adapter, pre.d):
        path = Path(module.__file__).resolve()
        check(install.read(path) == install.blob(BASE, path.relative_to(ROOT).as_posix()), "code drift")


def phase(scope, linked, applying):
    """Reject mixed, partial and out-of-order installations, including on replay."""
    check(len(linked) == 21 and scope in ("one", "rest"), "unknown phase")
    start, end = (0, 1) if scope == "one" else (1, 21)
    if linked == [True] * start + [False] * (21 - start):
        return start, end, False
    check(applying and linked == [True] * end + [False] * (21 - end), "wrong linked rows")
    return start, end, True


def current(args, rows, images):
    workspace(args.apply)
    flags = []
    for row, (raw, new) in zip(rows, images, strict=True):
        live = install.read(ROOT / install.record_path(row))
        flags.append(install.live_status(live, raw, new) == "already_linked")
    result = phase(args.scope, flags, args.apply)
    paths = sorted(install.record_path(r) for r, changed in zip(rows, flags, strict=True) if changed)
    stats = install.git(*install.post.DIFF, "--numstat", BASE).decode().splitlines()
    check(stats == ["3\t0\t" + path for path in paths], "unexpected changes")
    install.git("diff", "--check", BASE)
    return result, install.git(*install.post.DIFF, *install.post.PATCH_FORMAT, BASE, "--", "data/traits")


def compare(rows, images, refs):
    expanded = [{**r, **r["added_fields"]} for r in rows]
    return install.compare(expanded, images, refs)[1]


def plan(scope, rows, first_sha):
    return serialized(dict(scope=scope, base=BASE, tree=TREE, batch_sha256=BATCH,
                           merged_control_sha256=one.CONTROL, first_sha256=first_sha,
                           helper_sha256=digest(install.read(ROOT / HELPER)), rows=rows, writes=0))


def receipt(raw_plan, rows, totals, repeat):
    written = [] if repeat else [dict(trait_id=r["trait_id"], protein_id=r["protein_id"],
                                      record_sha256=r["projected_sha256"]) for r in rows]
    return serialized(dict(plan_sha256=digest(raw_plan), writer=install.WRITER,
                           writes=len(written), installed=written, readback=totals))


def gate_first(expected, rows, images, refs):
    totals = compare(rows[:1], images[:1], refs)
    first = receipt(plan("one", rows[:1], None), rows[:1], totals, False)
    check(first == expected, "first write receipt differs")
    return digest(first)


def execute(args, expected, first):
    workspace(args.apply)
    work = args.work_root.resolve()
    control, targets, reserved = inputs(work)
    rows = [r for r, _, _ in targets]
    images = [one.images(r) for r in rows]
    original = one.images(control)
    control_path = install.record_path(control)
    check(install.blob(BASE, control_path) == install.read(ROOT / control_path) == original[1],
          "merged control drift")
    (start, end, repeat), old_patch = current(args, rows, images)
    params = SimpleNamespace(released_base=BASE, work_root=work, main=args.main.resolve(),
                             profiles=None, dat=None, fasta=None)
    sources, _ = install.load_sources(params, [control, *rows[:end]])
    refs = sources[0]
    pre.adapter._shared_pins(reserved, sources)
    for row in [control, *rows[:end]]:
        identity, *_ = pre.q.identity(row["protein_id"], sources)
        check(equal_json(identity, row["identity"]), "sequence identity drift")
    compare([control], [original], refs)
    first_sha = gate_first(first, rows, images, refs) if start else None
    active = rows[start:end]
    if not repeat:
        for row, packet, decision in targets[start:end]:
            check(equal_json(pre.project(packet, decision, sources), row), "projection differs")
    raw_plan = plan(args.scope, active, first_sha)
    check(current(args, rows, images) == ((start, end, repeat), old_patch), "phase drift")
    if not args.apply:
        return raw_plan
    check(expected == raw_plan, "inspected plan differs")
    status = "already_linked" if repeat else "eligible"
    requests = [install.planned_row(row, i, status) for i, row in enumerate(active, start + 1)]
    before = install.metadata([control, *rows])
    applied = one.writer.apply_eligible(requests, ROOT)
    after = install.metadata([control, *rows])
    _, patch = current(args, rows, images)
    install.verify_write(requests, applied, before, after, old_patch, patch, repeat)
    for row in [control, *rows[:start], *rows[end:]]:
        path = install.record_path(row)
        check(before[path] == after[path], "changed out-of-scope record")
    compare([control], [original], refs)
    totals = compare(rows[:end], images[:end], refs)
    return receipt(raw_plan, active, totals, repeat)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scope", choices=("one", "rest"))
    parser.add_argument("--work-root", required=True, type=Path)
    parser.add_argument("--main", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    for key in ("first", "plan"):
        parser.add_argument("--" + key, type=Path)
        parser.add_argument("--" + key + "-sha256")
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
