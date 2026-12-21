"""Inspect new plant and photosystem model pins for the #1838 follow-up, 2026-12-19.

Read the frozen Pfam 38.2 archive. Print the intact member digests and headers
used to check proposed trait mappings before running any native searches.
"""

import argparse
import gzip
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from adhoc.run_enolase_specificity_panel import model_records, profile_header, sha256  # noqa: E402
from adhoc.run_pfam_enolase_control import archive_digest  # noqa: E402


def inventory(archive, wanted, *, require_all=True):
    found = {}
    with archive.open("rb") as source:
        archive_digest(source)
        with gzip.GzipFile(fileobj=source) as stream:
            for raw in model_records(stream):
                accession = profile_header(raw, "ACC")
                key = accession.split(".")[0]
                if key in wanted:
                    if key in found:
                        raise ValueError(f"duplicate archive member for {key}")
                    fields = [profile_header(raw, field) for field in ("NAME", "DESC", "GA")]
                    found[key] = (accession, sha256(raw), *fields)
    if require_all and found.keys() != wanted:
        raise ValueError(f"absent from archive: {sorted(wanted - found.keys())}")
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("profile", nargs="+")
    args = parser.parse_args()
    for _, values in sorted(inventory(args.archive, set(args.profile)).items()):
        print(*values, sep="\t")
