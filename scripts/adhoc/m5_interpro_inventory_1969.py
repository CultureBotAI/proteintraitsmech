"""PTM M5 after #1969, 2026-12-29. Offline queue inventory, never a record writer.

Run Python -B with --archive (prior InterPro receipts), --out (fresh private
sibling) and plan, control --plan-sha256, then full with both plan and control
pins after independent comparison. Only the frozen Git objects supply records.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import sys

import m5_registry_index_1966 as prior
from m5_registry_batch_qa import ROOT, check, digest, git, serialized

io, index, q = prior.io, prior.index, prior.q
BASE = "327b3eeec6df0c39994b53126f4c7b1ac69829a9"
TREE = "0d26d554fca281922630ad99ba9b4f95ab01fc94"
BRANCH = "m5/interpro-next50-after-1969"
REFERENCE = "5751302965d22debceaeaa4a26dc73049dd428d2"
TRAITS = "69775a729a7fd995f13ade6ce1963d9111d9baca"
CENSUS = "0caf72c6e73714b91de0f37e18d2e8482fb807eb2c21a19b51dac4c496a309a0"
CONTROL = "471357d1edbcadee3b8a1afa35e0f67e4374d405e13e0e2a623ac36fd7682df7"
FULL = "a5c7b634194efe9ff3f81eef6572c67d00361836ff684dd2a2225beba1f1e4d5"
BATCH = "133fce0a21b7e4a38d451e8703337984c23982ff42f692550f0a59ea4aacc1a1"


def guard():
    check(ROOT == Path.cwd() and sys.dont_write_bytecode
          and os.environ.get("GIT_NO_LAZY_FETCH") == os.environ.get("GIT_NO_REPLACE_OBJECTS") == "1"
          and os.environ.get("GIT_OPTIONAL_LOCKS") == "0", "use frozen offline Git and Python -B")
    check(git("branch", "--show-current").decode().strip() == BRANCH
          and io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == TREE
          and io.revision("HEAD:data/traits") == io.revision(f"{REFERENCE}:data/traits") == TRAITS
          and io.revision("HEAD:data/grounding") == io.revision(f"{prior.BASE}:data/grounding")
          and io.revision(f"{index.audit.BASE}:{q.REGISTRY}") == io.revision(f"{BASE}:{q.REGISTRY}"),
          "unexpected queue, traits or registry")
    check(not git("diff", "--name-only", BASE) and not git("diff", "--cached", "--name-only", BASE)
          and not git("ls-files", "--others", "--", "data", "src", "conf", "docs"), "input drift")
    return digest(io.read(Path(__file__).resolve()))


def historical(folder):
    archive = io.verify_manifest(folder / "batch", BATCH)
    check(archive["full.json"] == archive["repeat.json"], "previous replay changed")
    return json.loads(archive["full.json"])["rows"]


def remaining(previous, ledger):
    by_path = {r["record_path"]: r for r in ledger}
    check(len(by_path) == len(ledger) and all(r["disposition"] in {"identity_preview", "held"}
                                              for r in ledger), "ambiguous previous receipt")
    landed = {p for p, r in by_path.items() if r["disposition"] == "identity_preview"}
    observed = [r for r in previous if r["path"] in by_path]
    check(len(observed) == len(ledger) and all(
        (r["trait_id"], r["blob"]) == (by_path[r["path"]]["trait_id"], by_path[r["path"]]["blob"])
        for r in observed), "historical path drift")
    return [r for r in previous if r["path"] not in landed]


def inputs(folder):
    census = json.loads(io.pinned(folder / "census-pr.json", CENSUS))
    target, = json.loads(io.pinned(folder / "index-v2/control.json", CONTROL))["rows"]
    check(census["inputs"]["traits_tree"] == TRAITS and census["inputs"]["commit"] == REFERENCE
          and census["inputs"]["registry"]["sha256"] == q.HASHES["registry"], "census inputs")
    files = {}
    for spec in git("ls-tree", "-rz", BASE, "--", "data/traits").decode().split("\0"):
        if spec.endswith(".yaml"):
            header, path = spec.split("\t", 1)
            mode, kind, oid = header.split()
            check((mode, kind) == ("100644", "blob") and path not in files, "Git tree drift")
            files[path] = oid
    visits = historical(folder)
    check(len(files) == census["traits"]["all"] and files[target["path"]] == target["blob"]
          and target["path"] not in {r["record_path"] for r in visits}, "obsolete inventory control")
    return census, target, files, visits


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "full"))
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    folder, out = args.archive.resolve(), args.out
    check(out == out.resolve() and out.parent == ROOT.parent and out != ROOT
          and (args.stage != "plan") == bool(args.plan_sha256)
          and (args.stage == "full") == bool(args.control_sha256), "invalid output or pins")
    code = guard()
    census, target, files, visits = inputs(folder)
    plan = dict(base=BASE, tree=TREE, traits=TRAITS, file_count=len(files), inventory_only=True,
                registry_sha256=q.HASHES["registry"], census_sha256=CENSUS, workers=4,
                helper_sha256=code, reader_sha256=digest(io.read(Path(index.__file__).resolve())),
                control_blob=target["blob"], prior_index_sha256=FULL, prior_control_sha256=CONTROL,
                control_path=target["path"], expected_matches=census["traits"]["strict_gap_registry_accession_match"])
    raw = serialized(dict(plan, stage="plan"))
    if args.stage == "plan":
        out.mkdir(mode=0o700)
    else:
        check(io.pinned(out / "plan.json", args.plan_sha256) == raw, "plan drift")
        one = io.pinned(out / "control.json", args.control_sha256) if args.stage == "full" else None
        # The original registry initializer reads a Git blob proven identical in guard().
        with ProcessPoolExecutor(max_workers=plan["workers"], initializer=index.initialize,
                                 mp_context=multiprocessing.get_context("spawn")) as pool:
            raw = prior.inventory(args.stage, dict(plan, plan_sha256=digest(raw)), files,
                                  lambda parts: pool.map(index.read_part, parts), census, target, one)
        if one:
            previous = json.loads(io.pinned(folder / "index-v2/full.json", FULL))["rows"]
            check(json.loads(raw)["rows"] == remaining(previous, visits), "ordered inventory drift")
    check(code == guard(), "workspace changed")
    io.save(out, args.stage + ".json", raw, True)


if __name__ == "__main__":
    main()
