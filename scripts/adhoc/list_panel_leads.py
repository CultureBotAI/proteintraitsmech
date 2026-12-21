"""Prioritize empty Pfam records for the #1838 follow-up, 2026-12-19.

Inputs are the two retained InterPro 110.0 ranges from #1782 and Git objects.
Output is a private discovery shortlist on stdout, never curated evidence.
Use PyArrow and put scripts/adhoc from the trusted checkout of
f7612c12ccc9654c15719f4371a215d330267e77 on PYTHONPATH for its archived_group
reader (replay_interpro110_algal_pfam). Counts apply to cached rows only.
"""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess

import yaml


ROOT = Path(__file__).resolve().parents[2]
REVISION = "4fa1e9424e3fd5c0cc7dc8f5e1738ce64a870c6c"
COLUMNS = [
    "match_database", "match_database_version", "match_accession", "protein_status",
    "protein_accession", "protein_length", "taxonomy_id", "location_start",
    "location_end", "location_fragments",
]


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def reviewed(rows):
    matches = defaultdict(set)
    for row in rows:
        if row["match_database"] != "PFAM" or row["protein_status"] != "reviewed":
            continue
        acc = row["match_accession"]
        if not re.fullmatch(r"PF[0-9]{5}", acc) or row["match_database_version"] != "38.2":
            raise ValueError("unexpected Pfam match")
        start, end = row["location_start"], row["location_end"]
        if not 1 <= start <= end <= row["protein_length"] or not row["protein_accession"]:
            raise ValueError(f"invalid location for {acc}")
        if row["location_fragments"] == f"{start}-{end}-S":
            matches[acc].add((row["protein_accession"], row["taxonomy_id"], row["protein_length"], start, end))
    return matches


def shortlist(matches):
    result = {}
    paths = git("ls-tree", "-r", "--name-only", REVISION, "--", "data/traits/sequence")
    for path in paths.decode().splitlines():
        match = re.search(r"/pfam/[^/]+-(pf[0-9]{5})\.yaml$", path)
        if not match or match[1].upper() not in matches:
            continue
        acc = match[1].upper()
        record = yaml.safe_load(git("cat-file", "blob", f"{REVISION}:{path}"))
        if record["identifier"] != f"Pfam:{acc}" or acc in result:
            raise ValueError(f"invalid mapping for {acc}")
        if not record.get("canonical_examples"):
            result[acc] = {"path": path, "name": record["label"], "locations": sorted(matches[acc])}
    return result


def main():
    from replay_interpro110_algal_pfam import archived_group, PILOTS

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--group", choices=sorted(PILOTS), action="append", required=True)
    args = parser.parse_args()
    groups = sorted(set(args.group))
    rows = (row for key in groups for row in archived_group(args.source, key)[0].select(COLUMNS).to_pylist())
    print(json.dumps({"revision": REVISION, "groups": groups, "leads": shortlist(reviewed(rows))}, sort_keys=True))


if __name__ == "__main__":
    main()
