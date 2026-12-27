"""Reconcile Arabidopsis plant carrier identities for the #1569 plan, 2026-12-13.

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
from plant_registry_coverage import sequence_backed
from validate_uniprot_grounding import CURIE_RE, UNIPROT_RE


DEFAULT_COHORT = "photosynthesis"
COHORTS = {
    DEFAULT_COHORT: ("plant-photosynthesis-registry-cohort.tsv",
                     "cf796323623586e06a49699d0f27f3ca6c6ddb54a91532e65a064e8b5f8163de"),
    "plant-carbon": ("plant-carbon-registry-cohort.tsv",
                     "8cf8239c8e0de362776ba9c92fbb312b727335b5d12b483821c5aa2a05221e47"),
    "plant-carbon-pfam": ("plant-carbon-pfam-registry-cohort.tsv",
                          "988630a07b17237dfd90de0edaa954d8ecb855c723848aebb2a151fbbc66fc35"),
    "oleosin-pfam": ("oleosin-pfam-registry-cohort.tsv",
                     "1fc435b50f3fd6c4cfb93fc3a3f02948837b97034dde4b19054d0542b29a70a7"),
}
PINS = ("uniprot_release", "sequence_version", "sequence_sha256")


def select_rows(control, controls, trait, cohort_name=DEFAULT_COHORT):
    if control or controls:
        pilots = pilot.PILOTS if controls else {control: pilot.PILOTS[control]}
        return [(key, protein, path) for key, (protein, path) in pilots.items()]
    filename, expected_digest = COHORTS[cohort_name]
    data = (pilot.ROOT / "data/methods" / filename).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_digest:
        raise ValueError(f"unexpected {cohort_name} cohort manifest checksum")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8")), delimiter="\t")
    if reader.fieldnames != ["trait_id", "protein_id", "record_path"]:
        raise ValueError("unexpected cohort fields")
    rows = []
    traits, paths = set(), set()
    sequence_root = (pilot.ROOT / "data/traits/sequence").resolve()
    for r in reader:
        trait_id, protein, raw_path = (r[key] for key in reader.fieldnames)
        accession = UNIPROT_RE.fullmatch(protein or "")
        if None in r or not CURIE_RE.fullmatch(trait_id or "") or not accession or accession.group(2):
            raise ValueError(f"invalid trait or canonical protein on cohort line {reader.line_num}")
        path = Path(raw_path or "")
        absolute = (pilot.ROOT / path).resolve()
        if (path.is_absolute() or ".." in path.parts or path.parts[:3] != ("data", "traits", "sequence")
                or path.suffix != ".yaml" or not absolute.is_relative_to(sequence_root)):
            raise ValueError(f"invalid record path on cohort line {reader.line_num}")
        if trait_id in traits or absolute in paths:
            raise ValueError(f"duplicate trait or record path on cohort line {reader.line_num}")
        traits.add(trait_id)
        paths.add(absolute)
        rows.append((trait_id, protein, pilot.ROOT / path))
    if trait:
        rows = [row for row in rows if row[0] == trait]
    if not rows:
        raise ValueError("no selected plants in the pinned cohort")
    return rows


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


def read_record(data, *, allow_absent_examples=False):
    """Return a vetted record and its carrier IDs, or a record-specific hold reason."""
    try:
        record = yaml.safe_load(data)
    except (yaml.YAMLError, ValueError, OverflowError) as err:
        mark = getattr(err, "problem_mark", None)
        location = f" on line {mark.line + 1}" if mark is not None else ""
        return f"invalid YAML{location} ({type(err).__name__})", set()
    if not isinstance(record, dict):
        return "trait record must be a mapping", set()
    examples = record.get("canonical_examples", [] if allow_absent_examples else None)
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


def assess_rows(selected, profiles, dat_gz):
    """Check the requested records against source evidence, without assigning a manifest."""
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
    return {"summary": summary, "rows": rows}


def reconcile(selected, profiles, dat_gz, mode, cohort_name=DEFAULT_COHORT):
    """Issue a receipt only for rows in the declared control set or verified manifest."""
    if mode not in ("cohort", "controls") or cohort_name not in COHORTS:
        raise ValueError("unknown reconciliation mode or cohort")
    if mode == "controls" and cohort_name != DEFAULT_COHORT:
        raise ValueError("a named cohort cannot identify historical controls")
    allowed = set(select_rows(None, mode == "controls", None, cohort_name))
    selected = tuple(selected)
    members = set(selected)
    if not members or len(members) != len(selected) or not members <= allowed:
        raise ValueError("selected rows must be unique members of the declared cohort or controls")
    assessment = assess_rows(selected, profiles, dat_gz)
    return {"mode": mode, "cohort_sha256": COHORTS[cohort_name][1] if mode == "cohort" else None,
            "release": "2026_03", "registry_sha256": REGISTRY_HASH, "dat_gz_sha256": pilot.DAT_HASH,
            "profile_matrix_sha256": pilot.PROFILE_HASH, **assessment}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", required=True, type=Path)
    parser.add_argument("--dat-gz", required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--control", choices=pilot.PILOTS)
    group.add_argument("--controls", action="store_true")
    group.add_argument("--cohort", action="store_true")
    parser.add_argument("--cohort-name", choices=COHORTS, help="pinned manifest for --cohort (default: photosynthesis)")
    parser.add_argument("--trait", help="restrict the frozen cohort to a single member trait")
    parser.add_argument("--apply-eligible", action="store_true", help="install verified cohort sequence links")
    args = parser.parse_args()
    if args.trait and not args.cohort:
        parser.error("--trait requires --cohort")
    if args.cohort_name and not args.cohort:
        parser.error("--cohort-name requires --cohort")
    if args.apply_eligible and not args.cohort:
        parser.error("--apply-eligible requires --cohort")
    cohort_name = args.cohort_name or DEFAULT_COHORT
    selected = select_rows(args.control, args.controls, args.trait, cohort_name)
    result = reconcile(selected, args.profiles, args.dat_gz, "cohort" if args.cohort else "controls", cohort_name)
    if args.apply_eligible:
        from plant_registry_link_apply import apply_eligible
        result["applied"] = apply_eligible(result["rows"], pilot.ROOT)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
