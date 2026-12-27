"""PTM #1935 follow-up, 2026-12-26. Install only the reviewed yeast identity control.

Run with the project Python -B from a clean, dedicated worktree of BASE, before
staging this helper or tests. Supply --work-root (private archives) and --main
(the full checkout with profiles). Save dry-run stdout privately, inspect it,
then provide --apply --plan ABSOLUTE_PATH --plan-sha256 DIGEST. Repeat that
command to verify a no-op. No batch mode, new example, qualification or sites.
"""

import argparse
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import m5_yeast_identity_preflight as pre
from m5_registry_batch_qa import ROOT, check, digest, equal_json, pair, serialized

install = pre.install
writer = install.writer
BASE = "74c03304505940db0e4c43477150fa723118cfb4"
TREE = "914b4618d540cb3b0b47b0aa79d9725a12e71b54"
BRANCH = "curation/yeast-legacy-identity-control"
CONTROL = "1476da41500a5a86cc740189c9f30e9333e405f348f0f9c4bb7f4d63aa165c2f"
HELPER = "scripts/adhoc/m5_yeast_identity_control.py"


def workspace(path, installed, applying):
    check(ROOT == Path.cwd() and Path(__file__).resolve() == ROOT / HELPER
          and install.revision("HEAD") == BASE and install.revision("HEAD^{tree}") == TREE
          and install.git("branch", "--show-current").decode().strip() == BRANCH, "wrong worktree")
    if applying:
        check(install.revision("refs/heads/main") == BASE, "main must match the merged base")
    expected = [path] if installed else []
    check(not install.git("diff", "--cached", "--name-only", BASE)
          and install.git("diff", "--name-only", BASE).decode().splitlines() == expected,
          "unexpected tracked change")
    others = install.git("ls-files", "--others", "--", "scripts", "src", "data").decode().splitlines()
    check(others == [HELPER], "unexpected untracked inputs")
    for module in (pre, pre.q, install, writer, install.post, pre.review, pre.adapter, pre.d):
        target = Path(module.__file__).resolve()
        check(install.read(target) == install.blob(BASE, target.relative_to(ROOT).as_posix()),
              "implementation drift")
    install.git("diff", "--check", BASE)


def control(work):
    raw = install.pinned(work / "yeast-identity-preflight-20261226/v1/control.json", CONTROL)
    saved = json.loads(raw)
    row, = saved["rows"]
    check(saved["stage"] == "control" and saved["target"] == pre.TARGET
          and saved["tree"] == pre.TREE and saved["audit_sha256"] == pre.AUDIT
          and saved["helper_sha256"] == digest(install.read(Path(pre.__file__).resolve()))
          and saved["source_sha256"] == pre.q.HASHES, "wrong preflight")
    audit, scope, first, prior, reserved, skips = pre.read_inputs(work)
    selected, root = pre.candidates(audit, scope, first)
    install.check_unique(reserved + prior + [p for p, _ in selected], skips)
    (packet, result), = [item for item in selected if pair(item[0]) == root]
    check(pair(row) == root and row["packet_sha256"] == digest(serialized(packet))
          and row["role_review_sha256"] == digest(serialized(result)), "wrong original control")
    return row, packet, result, reserved


def images(row):
    path = install.record_path(row)
    raw = install.blob(BASE, path)
    check(install.revision(f"{BASE}:{path}") == row["blob"] and digest(raw) == row["record_sha256"],
          "wrong original record")
    new = writer.render_link(raw, *pair(row), row["added_fields"]).encode()
    check(digest(new) == row["projected_sha256"], "wrong projected record")
    return raw, new


def publish(row, original, projected, refs, installed):
    """Only the audited writer can change the single exact preimage."""
    path = install.record_path(row)
    status = install.live_status(install.read(ROOT / path), original, projected)
    check(status == ("already_linked" if installed else "eligible"), "phase drift")
    request = install.planned_row(row, 1, status)
    before = install.metadata([row])
    applied = writer.apply_eligible([request], ROOT)
    after = install.metadata([row])
    expected = [] if installed else [dict(trait_id=row["trait_id"], protein_id=row["protein_id"],
                                         record_sha256=row["projected_sha256"])]
    check(equal_json(applied, {"count": len(expected), "rows": expected}), "wrong writer receipt")
    check(not installed or before == after, "repeat touched file")
    _, totals = install.compare([{**row, **row["added_fields"]}], [(original, projected)], refs)
    check(totals["examples"] == 8 and totals["unchanged_siblings"] == 7, "wrong sibling count")
    return {"applied": applied, "readback": totals, "installed_sha256": digest(install.read(ROOT / path))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-root", required=True, type=Path)
    parser.add_argument("--main", required=True, type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--plan-sha256")
    args = parser.parse_args(argv)
    expected = None
    if args.apply:
        check(args.plan and args.plan_sha256, "supply the inspected plan and digest")
        expected = install.pinned(args.plan, args.plan_sha256)
    else:
        check(args.plan is None and args.plan_sha256 is None, "unexpected plan")
    work = args.work_root.resolve()
    row, packet, result, reserved = control(work)
    path = install.record_path(row)
    raw, new = images(row)
    installed = install.live_status(install.read(ROOT / path), raw, new) == "already_linked"
    check(not installed or args.apply, "dry run needs the original record")
    workspace(path, installed, args.apply)
    inputs = SimpleNamespace(released_base=BASE, work_root=work, main=args.main.resolve(),
                             profiles=None, dat=None, fasta=None)
    sources, _ = install.load_sources(inputs, [row])
    pre.adapter._shared_pins(reserved, sources)
    identity, *_ = pre.q.identity(row["protein_id"], sources)
    check(equal_json(identity, row["identity"]), "changed source identity")
    if not installed:
        check(equal_json(pre.project(packet, result, sources), row), "control replay drift")
    plan = serialized({"base": BASE, "tree": TREE, "control_sha256": CONTROL, "row": row,
                       "launcher_sha256": digest(install.read(ROOT / HELPER)), "writes": 0})
    workspace(path, installed, args.apply)
    if not args.apply:
        return plan
    check(plan == expected, "plan differs from replay")
    receipt = publish(row, raw, new, sources[0], installed)
    workspace(path, True, True)
    return serialized({"base": BASE, "plan_sha256": digest(plan), "writer": install.WRITER, **receipt})


if __name__ == "__main__":
    sys.stdout.buffer.write(main())
