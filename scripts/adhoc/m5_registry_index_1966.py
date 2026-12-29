"""PTM M5 #1966, 2026-12-28. Refresh index_registry_gaps on the merged tree.

Supply --prior-index (frozen full inventory), --census (private same-tree census-pr.json), --out (private directory)
and stage plan, control or full. Inspect each JSON before supplying the plan
digest and then --control-sha256. Reuse the original Git reader, classification
and aggregation. No example selection, record writes or sequence export.
"""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
import sys

import index_registry_gaps as index
import m5_registry_batch_qa as q
from m5_registry_batch_qa import ROOT, check, digest, git, serialized
import m5_yeast_registry_install as io

BASE = "b8a36b1807d7ae83545bb9a35451f3cbcefc7990"
TREE = "0052944885731ca6cd70451b792e3c694540e6b3"
TRAITS = "aacf73aeaa5ef7a1d5847f48f2aed56e712009b3"
CENSUS = "76159d90a1a5522d17be6089168af30c6e82d5ecc903ad1cd4e3e5fee11abd77"
PRIOR_INDEX = "636b8d68c8ce31ecda50ea2a121be6031704c65530912ec0889d40772b042939"
BRANCH = "m5/interpro-next50-1966"
SCRIPT = "scripts/adhoc/m5_registry_index_1966.py"


def checkpoint():
    check(sys.dont_write_bytecode and ROOT == Path.cwd() and Path(__file__).resolve() == ROOT / SCRIPT
          and git("branch", "--show-current").decode().strip() == BRANCH
          and io.revision("HEAD") == BASE and io.revision("HEAD^{tree}") == TREE
          and io.revision("HEAD:data/traits") == TRAITS, "wrong base, branch or interpreter mode")
    check(not git("diff", "--name-only", BASE) and not git("diff", "--name-only", "--cached", BASE)
          and not git("ls-files", "--others", "--", "data", "src", "docs", "conf"), "unexpected change")
    for module in (index, index.audit, q, io):
        path = Path(module.__file__).resolve()
        check(io.read(path) == io.blob(BASE, path.relative_to(ROOT).as_posix()), "dependency mismatch")
    return digest(io.read(ROOT / SCRIPT))


def initialize():
    raw = io.blob(BASE, q.REGISTRY)
    check(digest(raw) == q.HASHES["registry"] and not index.REFERENCES, "registry drift")
    for number, line in enumerate(raw.splitlines(), 1):
        ref = json.loads(line)
        pid = ref["protein_id"]
        check(pid not in index.REFERENCES and not q.validate_protein_reference(
            ref, path=Path(q.REGISTRY), line=number), "invalid or repeated registry reference")
        index.REFERENCES[pid] = ref


def files_at_base():
    files = {}
    for item in git("ls-tree", "-rz", BASE, "--", "data/traits").decode().split("\0"):
        if item.endswith(".yaml"):
            header, path = item.split("\t", 1)
            mode, kind, oid = header.split()
            check(mode == "100644" and kind == "blob" and path not in files, "invalid tree entry")
            files[path] = oid
    return files


def compare_census(result, census):
    totals = census["traits"]
    matches = totals["strict_gap_registry_accession_match"]
    expected = {k: v["strict_gap_registry_accession_match"] for k, v in census["by_source"].items()
                if v.get("strict_gap_registry_accession_match")}
    check(result["records"] == totals["all"] and result["by_source"] == expected
          and result["counts"] == {"match": matches, "backed": totals["sequence_backed"],
                                   "other_gap": totals["strict_gap"] - matches}, "census mismatch")
    return dict(Counter(row["source"] for row in result["rows"]
                        if any(m["profile"] and m["stored"] for m in row["matches"])))


def control_target(previous, files):
    """Use the first unchanged ribosomal InterPro profile gap. The former CDD control was linked."""
    for row in previous["rows"]:
        if (row["source"] == "InterPro" and "/ribosomal-protein-e" in row["path"]
                and files.get(row["path"]) == row["blob"]
                and any(m["profile"] and m["stored"] for m in row["matches"])):
            return row
    raise ValueError("missing unchanged inventory control")


def inventory(stage, plan, files, reader, census, target, expected=None):
    path = target["path"]
    one = index.collect(reader([[(path, files[path])]]))
    check(one["counts"] == {"match": 1} and one["stored_profile_traits"] == 1
          and one["rows"][0]["path"] == path
          and one["rows"] == [target], "control mismatch")
    raw = serialized({**plan, "stage": "control", **one})
    if stage == "control":
        return raw
    check(stage == "full" and raw == expected, "control replay differs")
    ordered = list(files.items())
    result = index.collect(reader([ordered[i:i + 256] for i in range(0, len(ordered), 256)]))
    check([r for r in result["rows"] if r["path"] == path] == one["rows"],
          "control missing in full result")
    stored = compare_census(result, census)
    return serialized({**plan, "stage": "full", "control_sha256": digest(raw),
                       "stored_by_source": stored, **result})


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("plan", "control", "full"))
    parser.add_argument("--prior-index", required=True, type=Path)
    parser.add_argument("--census", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--control-sha256")
    args = parser.parse_args()
    check((args.stage != "plan") == bool(args.plan_sha256)
          and (args.stage == "full") == bool(args.control_sha256), "wrong stage arguments")
    out = args.out
    check(out == out.resolve() and out.parent == ROOT.parent and out != ROOT, "private sibling required")
    code = checkpoint()
    census = json.loads(io.pinned(args.census, CENSUS))
    files = files_at_base()
    target = control_target(json.loads(io.pinned(args.prior_index, PRIOR_INDEX)), files)
    check(len(files) == census["traits"]["all"]
          and census["inputs"]["traits_tree"] == TRAITS
          and census["inputs"]["registry"]["sha256"] == q.HASHES["registry"], "wrong census")
    plan = dict(base=BASE, tree=TREE, traits=TRAITS, file_count=len(files), inventory_only=True,
                registry_sha256=q.HASHES["registry"], census_sha256=CENSUS, workers=4,
                helper_sha256=code, reader_sha256=digest(io.read(Path(index.__file__).resolve())),
                control_blob=target["blob"], prior_index_sha256=PRIOR_INDEX,
                control_path=target["path"], expected_matches=census["traits"]["strict_gap_registry_accession_match"])
    raw = serialized({**plan, "stage": "plan"})
    if args.stage == "plan":
        out.mkdir(mode=0o700)
    else:
        check(io.pinned(out / "plan.json", args.plan_sha256) == raw, "plan drift")
        control = io.pinned(out / "control.json", args.control_sha256) if args.stage == "full" else None
        with ProcessPoolExecutor(max_workers=plan["workers"], initializer=initialize,
                                 mp_context=multiprocessing.get_context("spawn")) as pool:
            raw = inventory(args.stage, {**plan, "plan_sha256": digest(raw)}, files,
                            lambda parts: pool.map(index.read_part, parts), census, target, control)
    check(checkpoint() == code, "code drift")
    io.save(out, args.stage + ".json", raw, True)


if __name__ == "__main__":
    main()
