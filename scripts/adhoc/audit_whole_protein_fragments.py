"""List installed whole-protein fragments and unresolved cases without editing records.

Pass the local Swiss-Prot DAT.gz pinned by audit_example_mappings. Only a matching
release and protein identity can establish either fragment or complete status.
"""

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

from audit_example_mappings import RELEASE, entries, registry_agrees
from validate_uniprot_grounding import (
    DEFAULT_EVIDENCE_REGISTRY,
    DEFAULT_QUALIFIED_RECORD_BINDINGS,
    DEFAULT_REGISTRY,
    load_evidence_registry,
    load_qualified_record_bindings,
    load_registry,
)


def findings(raw_entries, refs, evidence, bindings):
    whole = {key: row for key, row in evidence.items() if row["scope"] == "WHOLE_PROTEIN"}
    wanted = {row["protein_id"] for row in whole.values()}
    status = {}
    for raw in raw_entries:
        pid = "UniProtKB:" + raw.partition(b"\nAC   ")[2].partition(b";")[0].decode("ascii")
        if pid in wanted and registry_agrees(raw, refs[pid]):
            fragment = re.search(rb"\nDE   Flags:[^\n]*\bFragments?\b", raw)
            status[pid] = "FRAGMENT" if fragment else "COMPLETE"

    for key, row in whole.items():
        pid = row["protein_id"]
        result = status.get(pid, "UNVERIFIED")
        if result != "COMPLETE":
            yield result, bindings[key]["record_path"], row["trait_id"], pid


def checked(result):
    rows, errors = result
    if errors:
        raise ValueError(errors[0])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dat", type=Path, help=f"Swiss-Prot {RELEASE} DAT.gz")
    args = parser.parse_args()
    refs = checked(load_registry(DEFAULT_REGISTRY))
    evidence = checked(load_evidence_registry(DEFAULT_EVIDENCE_REGISTRY, registry=refs))
    bindings = checked(load_qualified_record_bindings(
        DEFAULT_QUALIFIED_RECORD_BINDINGS, evidence, registry=refs
    ))
    rows = sorted(findings(entries(args.dat), refs, evidence, bindings))
    counts = Counter(row[0] for row in rows)
    total = sum(row["scope"] == "WHOLE_PROTEIN" for row in evidence.values())
    print(f"{total} whole-protein occurrences, {total - len(rows)} complete, "
          f"{counts['FRAGMENT']} fragments, {counts['UNVERIFIED']} unverified", file=sys.stderr)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(("status", "record_path", "trait_id", "protein_id"))
    writer.writerows(rows)


if __name__ == "__main__":
    main()
