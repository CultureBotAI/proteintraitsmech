"""Run the sequence census in parallel parts and add the counts up (2026-12-27).

Purpose: refresh the canonical coverage counts in NEXT_TASKS.md after #1903 and #1905.
Inputs:  --tool, scripts/adhoc/count_sequence_example_gaps.py from PR #1569 at 0f5cdd91,
         saved inside a checkout's scripts/adhoc/; --repo; --revision.
Outputs: summed JSON on stdout. The tool checks for duplicate trait identifiers only
         inside a part. The total is checked against the number of trait files in the tree.
Read-only for the repository.
"""

import argparse
import collections
import concurrent.futures
import json
import subprocess
import sys

ap = argparse.ArgumentParser()
for name in ("tool", "repo", "revision"):
    ap.add_argument("--" + name, required=True)
ap.add_argument("--parts", type=int, default=15)
opt = ap.parse_args()
names = subprocess.run(
    ["git", "-C", opt.repo, "ls-tree", "-r", "--name-only", opt.revision, "data/traits"],
    check=True,
    capture_output=True,
    text=True,
).stdout.split("\n")
files = [n for n in names if n.endswith(".yaml")]
size = collections.Counter()
for n in files:
    bits = n.split("/")
    size["/".join(bits[:5]) if len(bits) > 5 else n] += 1
if len(size) > 4000:  # many loose files: fall back to one level up
    size = collections.Counter("/".join(n.split("/")[:4]) if n.count("/") > 3 else n for n in files)
bins = [[0, []] for _ in range(opt.parts)]
for path, n in size.most_common():
    target = min(bins, key=lambda b: b[0])
    target[0] += n
    target[1].append(path)


def run(part):
    cmd = [sys.executable, "-B", opt.tool, "--repo", opt.repo, "--revision", opt.revision]
    for path in part[1]:
        cmd += ["--path", path]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if done.returncode:
        raise SystemExit(done.stderr[-1500:])
    return json.loads(done.stdout)


with concurrent.futures.ThreadPoolExecutor(opt.parts) as pool:
    reports = list(pool.map(run, [b for b in bins if b[1]]))
total = {k: collections.Counter() for k in ("traits", "disjoint_trait_classes", "example_entries")}
sources = collections.defaultdict(collections.Counter)
for r in reports:
    for k, counts in total.items():
        counts.update(r[k])
    for s, c in r["by_source"].items():
        sources[s].update(c)
assert total["traits"]["all"] == len(files), (total["traits"]["all"], len(files))
inputs = dict(
    reports[0]["inputs"],
    paths=["data/traits"],
    parts=len(reports),
    largest_part=max(b[0] for b in bins),
)
print(
    json.dumps(
        dict(inputs=inputs, trait_files=len(files), **total, by_source=sources),
        indent=1,
        sort_keys=True,
    )
)
