"""Compare the selected Calvin-cycle staging references with PTM (2026-12-15).

Inputs are the real resolved and registry JSONLs and the original Git objects
for main. Output is a read-only compatibility and installed-dependency report.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from select_calvin_rhea_candidates import ROOT, check, json_lines

sys.path.insert(0, str(ROOT / "scripts"))
from ground_uniprot_examples import (  # noqa: E402
    GroundingError, _merge_protein_reference_rows, _resolution_digest, _value_digest,
)

MAIN = "bdc4f485ffee3f122edcb6de5b0d426b68d5ec56"
ALLOWED = {("UniProtKB:O03042", "RHEA:23124"), ("UniProtKB:P25697", "RHEA:19365"),
           ("UniProtKB:P46283", "RHEA:17461")}


def git(*args, allow_empty=False):
    result = subprocess.run(["git", "--no-replace-objects", *args], cwd=ROOT, capture_output=True)
    if result.returncode != 0 and not (allow_empty and result.returncode == 1):
        result.check_returncode()
    return result.stdout


def matched_json(value, path):
    return json_lines(git("grep", "-h", "-F", "-e", value, MAIN, "--", path, allow_empty=True))


def compatibility(selected, reference):
    protein = selected["protein_id"]
    check((protein, selected["trait_id"]) in ALLOWED and selected["qualification_status"] == "QUALIFIED"
          and selected["mapping_method"] == "SOURCE_MEMBERSHIP" and selected["uniprot_release"] == "2026_04"
          and reference["protein_id"] == protein and selected["protein_reference_sha256"] == _value_digest(reference)
          and selected["resolution_digest"] == _resolution_digest(selected), "expected qualified Arabidopsis staging pair")
    existing = {row["protein_id"]: row for row in matched_json(protein, "data/grounding/protein_registry.jsonl")
                if row["protein_id"] == protein}
    dependencies = []
    for row in matched_json(protein, "data/grounding/occurrence_evidence.jsonl.d/*"):
        if row["protein_id"] == protein:
            bindings = matched_json(row["evidence_id"], "data/grounding/qualified_record_bindings.jsonl.d/*")
            dependencies.append({"trait": row["trait_id"], "method": row["mapping_method"],
                                 "evidence": row["evidence_id"], "bindings": [
                                     b["candidate_id"] for b in bindings if b["evidence_id"] == row["evidence_id"]]})
    previous = existing.get(protein)
    blockers = []
    try:
        merged = _merge_protein_reference_rows(existing, {protein: reference}, [selected])
        check(merged[protein] == reference, "merge selected a different reference")
    except GroundingError as exc:
        blockers.append(str(exc))
    return {"candidate_id": selected["candidate_id"], "protein_id": protein,
            "old_release": previous["uniprot_release"] if previous else None,
            "new_release": reference["uniprot_release"], "reference_blockers": blockers,
            "differing_reference_fields": sorted(k for k in set(previous) | set(reference)
                                                 if previous.get(k) != reference.get(k)) if previous else [],
            "occurrence_dependencies": dependencies}


def checked_registry(rows, references):
    proteins = [r["protein_id"] for r in rows]
    registry = {r["protein_id"]: r for r in references}
    check(bool(proteins) and len(proteins) == len(set(proteins)) and len(references) == len(registry)
          and set(proteins) == set(registry), "expected one nonempty resolution and reference per protein")
    return registry


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("resolved", type=Path)
    ap.add_argument("registry", type=Path)
    args = ap.parse_args()
    check(git("cat-file", "blob", f"{MAIN}:scripts/ground_uniprot_examples.py") ==
          (ROOT / "scripts/ground_uniprot_examples.py").read_bytes(), "native merge implementation differs")
    rows = json_lines(args.resolved.read_bytes())
    refs = checked_registry(rows, json_lines(args.registry.read_bytes()))
    print(json.dumps({"registry_revision": MAIN, "rows": [compatibility(r, refs[r["protein_id"]]) for r in rows]},
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
