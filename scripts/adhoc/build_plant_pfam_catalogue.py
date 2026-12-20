"""Build the #1840 plant or #1845 cell architecture catalogue, 2026-12-19.

Consume the private select_plant_pfam.py shortlist, Pfam 38.2 archive and
explicitly selected unversioned Pfam IDs. Print TSV to stdout after matching
each name against an exact synonym. Leads are UniProt Consortium CC BY 4.0.
"""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adhoc.inspect_plant_profiles import inventory  # noqa: E402

LEADS_SHA256 = "ddd66eba3774c5468e715930e444b537e2973942a0691f92a05136fc510c227a"
STRUCTURE_SHA256 = "5b38975279488a960a2561db517ff6924bf619893af0144912fb5ac62cd8fdae"


def rows(candidates, profiles):
    for key in sorted(profiles):
        accession, checksum, name, _, _ = profiles[key]
        lead = candidates[key]
        if name not in lead["names"] or accession.split(".")[0] != key:
            raise ValueError(f"model differs from PTM trait {key}")
        path = Path(lead["path"])
        yield (accession, path.parts[-3], path.stem, checksum, lead["sha256"], ",".join(lead["proteins"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("leads", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("models", nargs="+")
    parser.add_argument("--cohort", choices=("plant", "structure"), default="plant")
    args = parser.parse_args()
    raw = args.leads.read_bytes()
    expected = LEADS_SHA256 if args.cohort == "plant" else STRUCTURE_SHA256
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"expected the frozen cross-release {args.cohort} shortlist")
    candidates = json.loads(raw)["candidates"]
    requested = set(args.models)
    if len(requested) != len(args.models) or not requested <= candidates.keys():
        raise ValueError(f"expected distinct eligible {args.cohort} profiles")
    result = list(rows(candidates, inventory(args.archive, requested)))
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("model_accession", "category", "slug", "model_sha256", "trait_sha256", "lead_ids"))
    writer.writerows(result)


if __name__ == "__main__":
    main()
