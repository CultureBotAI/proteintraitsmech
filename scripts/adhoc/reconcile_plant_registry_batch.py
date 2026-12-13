"""Reconcile Arabidopsis photosynthesis carrier identities for the #1569 plan, 2026-12-12.

Read the pinned cohort, PTM records, original Swiss-Prot profiles and frozen release.
Emit a dry-run JSON receipt to stdout. --apply-eligible links verified existing examples.
"""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

import yaml

import verify_plant_sequence_links as pilot
from plant_registry_source_index import REGISTRY_HASH, load_sources
from validate_uniprot_grounding import SEQUENCE_RE, _validate_qualified_example


COHORT = pilot.ROOT / "data/methods/plant-photosynthesis-registry-cohort.tsv"
COHORT_SHA256 = "cf796323623586e06a49699d0f27f3ca6c6ddb54a91532e65a064e8b5f8163de"
PINS = ("uniprot_release", "sequence_version", "sequence_sha256")


def select_rows(control, controls, trait):
    if control or controls:
        pilots = pilot.PILOTS if controls else {control: pilot.PILOTS[control]}
        return [(key, protein, path) for key, (protein, path) in pilots.items()]
    data = COHORT.read_bytes()
    if hashlib.sha256(data).hexdigest() != COHORT_SHA256:
        raise ValueError("unexpected Arabidopsis photosynthesis cohort manifest checksum")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8")), delimiter="\t")
    if reader.fieldnames != ["trait_id", "protein_id", "record_path"]:
        raise ValueError("unexpected cohort fields")
    rows = [(r["trait_id"], r["protein_id"], pilot.ROOT / r["record_path"]) for r in reader]
    if len(rows) != len(set(rows)):
        raise ValueError("duplicate cohort row")
    if trait:
        rows = [row for row in rows if row[0] == trait]
    if not rows:
        raise ValueError("no selected plants in the pinned cohort")
    return rows


def sequence_backed(record, path, references):
    """Use the strict canonical gap census from #1569, across every example of the trait."""
    backed = False
    for index, example in enumerate(record.get("canonical_examples") or []):
        protein = example.get("protein_id")
        reference = references.get(protein)
        sequence = example.get("sequence")
        if (isinstance(sequence, str) and SEQUENCE_RE.fullmatch(sequence)
                and ("sequence_length" not in example or example["sequence_length"] == len(sequence))
                and ("sequence_sha256" not in example
                     or example["sequence_sha256"] == hashlib.sha256(sequence.encode("ascii")).hexdigest())):
            backed = True
        if example.get("qualification_status") == "QUALIFIED":
            findings = _validate_qualified_example(example, record=record, reference=reference,
                                                   file=str(path), example_index=index)
            if findings:
                raise ValueError(f"invalid qualified example {index}: {findings[0].code}")
            identity = {"qualification_status": "QUALIFIED", "trait_id": record["identifier"],
                        "protein_id": protein, "sequence_sha256": reference["sequence_sha256"]}
            if any(not isinstance(occ, dict) or any(occ.get(k) != v for k, v in identity.items())
                   for occ in example["trait_occurrences"]):
                raise ValueError(f"qualified occurrence identity mismatch in example {index}")
            backed = True
        elif (reference and all(example.get(k) == reference[k]
                                for k in ("uniprot_release", "sequence_sha256", "sequence_length"))
              and ("sequence_version" not in example or example["sequence_version"] == reference.get("sequence_version"))
              and ("sequence" not in example or sequence == reference["sequence"])):
            backed = True
    return backed


def assess(trait, protein, relative_path, record, record_hash, source, references):
    row = {"trait_id": trait, "protein_id": protein, "record_path": relative_path,
           "record_sha256": record_hash}
    try:
        if isinstance(record, str):
            raise ValueError(record)
        pilot.require(record["identifier"] == trait, "record identifier differs from selected trait")
        row["sequence_backed_before"] = sequence_backed(record, relative_path, references)
        if isinstance(source, str):
            raise ValueError(source)
        ref = source.reference
        pilot.require(ref["protein_id"] == protein and ref["taxon_id"] == "NCBITaxon:3702",
                      "verified protein differs from selected Arabidopsis carrier")
        examples = [e for e in record["canonical_examples"] if e["protein_id"] == protein]
        pilot.require(len(examples) == 1, "expected exactly one existing example for selected protein")
        state = "linked" if any(k in examples[0] for k in PINS) else "unlinked"
        verified = pilot.verify_example(record, state, ref, source.profile, source.entry, source.version_date)
        receipt = pilot.legacy_receipt(ref, source.version_date, source.profile_row_sha256,
                                       source.registry_row_sha256, [verified])
        row.update(status="eligible" if state == "unlinked" else "already_linked",
                   source=examples[0]["source"], coordinate_disposition="no_asserted_coordinates",
                   pins={k: ref[k] for k in PINS}, dat_row_sha256=source.dat_row_sha256,
                   registry_line=source.registry_line, profile_line=source.profile_line,
                   legacy_receipt=receipt)
    except (ValueError, KeyError, TypeError) as err:
        row.update(status="held", reason=str(err))
    return row


def read_record(data):
    """Return a vetted record and its carrier IDs, or a record-specific hold reason."""
    try:
        record = yaml.safe_load(data)
    except (yaml.YAMLError, ValueError, OverflowError) as err:
        mark = getattr(err, "problem_mark", None)
        location = f" on line {mark.line + 1}" if mark is not None else ""
        return f"invalid YAML{location} ({type(err).__name__})", set()
    if not isinstance(record, dict):
        return "trait record must be a mapping", set()
    examples = record.get("canonical_examples")
    if not isinstance(examples, list):
        return "canonical_examples must be a list", set()
    proteins = set()
    for index, example in enumerate(examples):
        if not isinstance(example, dict):
            return f"canonical_examples[{index}] must be a mapping", set()
        protein = example.get("protein_id")
        if not isinstance(protein, str) or not protein.strip():
            return f"canonical_examples[{index}] requires a nonempty string protein_id", set()
        proteins.add(protein)
    return record, proteins


def reconcile(selected, profiles, dat_gz, mode):
    documents = {}
    siblings = set()
    for _, _, path in selected:
        if path not in documents:
            data = path.read_bytes()
            record, protein_ids = read_record(data)
            documents[path] = record, hashlib.sha256(data).hexdigest()
            siblings.update(protein_ids)
    targets = {protein for _, protein, _ in selected}
    sources, references = load_sources(targets, profiles, dat_gz, pilot.REGISTRY, other_registry_ids=siblings)
    rows = [assess(trait, protein, str(path.relative_to(pilot.ROOT)), *documents[path],
                   sources[protein], references) for trait, protein, path in selected]
    new = {r["trait_id"] for r in rows if r["status"] == "eligible" and not r["sequence_backed_before"]}
    summary = {status: sum(r["status"] == status for r in rows)
               for status in ("eligible", "already_linked", "held")}
    summary.update(selected_pairs=len(rows), selected_traits=len({r["trait_id"] for r in rows}),
                   newly_sequence_backed_traits_if_linked=len(new))
    return {"mode": mode, "cohort_sha256": COHORT_SHA256 if mode == "cohort" else None,
            "release": "2026_03", "registry_sha256": REGISTRY_HASH, "dat_gz_sha256": pilot.DAT_HASH,
            "profile_matrix_sha256": pilot.PROFILE_HASH, "summary": summary, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", required=True, type=Path)
    parser.add_argument("--dat-gz", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--control", choices=pilot.PILOTS)
    group.add_argument("--controls", action="store_true")
    group.add_argument("--cohort", action="store_true")
    parser.add_argument("--trait", help="restrict the frozen cohort to a single member trait")
    parser.add_argument("--apply-eligible", action="store_true", help="install verified cohort sequence links")
    args = parser.parse_args()
    if args.trait and not args.cohort:
        parser.error("--trait requires --cohort")
    if args.apply_eligible and not args.cohort:
        parser.error("--apply-eligible requires --cohort")
    selected = select_rows(args.control, args.controls, args.trait)
    result = reconcile(selected, args.profiles, args.dat_gz, "cohort" if args.cohort else "controls")
    if args.apply_eligible:
        from plant_registry_link_apply import apply_eligible
        result["applied"] = apply_eligible(result["rows"], pilot.ROOT)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
