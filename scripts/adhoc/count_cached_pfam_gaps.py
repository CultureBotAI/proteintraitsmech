"""Measure the additional PTM profile leads in the two cached groups from #1782, 2026-12-15.

Input: verified InterPro 110.0 ranges and PTM Git objects. Output: aggregate
JSON counts on stdout. A group may contain part of a boundary profile.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import subprocess

import yaml


ROOT = Path(__file__).resolve().parents[2]
BASE = "16a6d533cb14575df83f758ab80e5e9608abdad5"
# Profiles with retained ISA occurrences through the PetM replay (PR #1807).
ALREADY_SCREENED = {"PF01559", "PF05295", "PF05969", "PF06514", "PF06596", "PF07465", "PF08041", "PF10285"}


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def read_traits(signatures):
    paths = git("ls-tree", "-r", "--name-only", BASE, "--", "data/traits").decode().splitlines()
    records = {}
    for path in paths:
        match = re.search(r"/pfam/[^/]*-(pf[0-9]{5})\.yaml$", path)
        if not match or match[1].upper() not in signatures:
            continue
        signature = match[1].upper()
        record = yaml.safe_load(git("cat-file", "blob", f"{BASE}:{path}"))
        if record["identifier"] != f"Pfam:{signature}" or signature in records:
            raise ValueError(f"mismatched or duplicate profile: {path}")
        records[signature] = record
    return records


def summarize(groups):
    """A reviewed location contributes once per protein and profile across all selected groups."""
    profiles = set()
    reviewed = defaultdict(set)
    for number, rows in groups.items():
        for row in rows:
            if row["match_database"] != "PFAM":
                continue
            signature = row["match_accession"]
            if row["match_database_version"] != "38.2" or not re.fullmatch(r"PF[0-9]{5}", signature):
                raise ValueError(f"unexpected Pfam release or signature in group {number}")
            profiles.add(signature)
            if row["protein_status"] == "reviewed":
                if not row["protein_accession"] or not 1 <= row["location_start"] <= row["location_end"] <= row["protein_length"]:
                    raise ValueError(f"invalid reviewed provider location for {signature}")
                reviewed[signature].add(row["protein_accession"])

    records = read_traits(profiles)
    empty = {key for key, record in records.items() if not record.get("canonical_examples")}
    leads = empty.intersection(reviewed) - ALREADY_SCREENED
    categories = Counter(records[k]["trait_category"] for k in leads)
    return {
        "revision": BASE, "groups": sorted(groups), "profiles_seen": len(profiles),
        "profiles_without_matching_record": len(profiles - records.keys()),
        "empty_profiles": len(empty), "empty_with_reviewed_location": len(empty.intersection(reviewed)),
        "screened_controls": sorted(empty.intersection(reviewed, ALREADY_SCREENED)),
        "additional_traits": len(leads), "additional_pairs": sum(len(reviewed[k]) for k in leads),
        "distinct_reviewed_proteins": len({p for k in leads for p in reviewed[k]}),
        "additional_by_category": dict(categories),
    }


def main():
    from replay_interpro110_algal_pfam import PILOTS, archived_group

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--group", choices=sorted(PILOTS), action="append", required=True)
    args = parser.parse_args()
    columns = ["match_accession", "match_database", "match_database_version", "protein_status",
               "protein_accession", "protein_length", "location_start", "location_end"]
    groups = {}
    for pilot in sorted(set(args.group)):
        table, _, _ = archived_group(args.source, pilot)
        groups[PILOTS[pilot][2]] = table.select(columns).to_pylist()
    print(json.dumps(summarize(groups), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
