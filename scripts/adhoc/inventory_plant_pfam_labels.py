"""Inventory named photosynthesis and seed-storage Pfam records for the M5 follow-up to #1630, 2026-12-13.

Read one Git revision and the original ten-organism profile matrix. Emit JSON
with coverage, existing Arabidopsis example routes and holds. No record writes.
"""

import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tarfile

import yaml

from plant_registry_coverage import sequence_backed
from validate_uniprot_grounding import validate_protein_reference
from verify_plant_carbon_evidence import HASHES, equal_json, indexed_lines


ROOT = Path(__file__).resolve().parents[2]
REGISTRY = "data/grounding/protein_registry.jsonl"
PATHSPEC = ":(glob)data/traits/sequence/**/pfam/*.yaml"
LABEL = re.compile(r"photosynth[a-z]*|photosystem|chlorophyll|light[\s-]+harvesting|oleosin|seed[\s-]+storage", re.I)
TRAIT = re.compile(r"Pfam:(PF[0-9]{5}|CL[0-9]{4})")
PLANT = "NCBITaxon:3702"
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args])


def registry_at(repo, revision):
    raw = git(repo, "show", f"{revision}:{REGISTRY}")
    if hashlib.sha256(raw).hexdigest() != HASHES["registry"]:
        raise ValueError("revision does not contain the frozen Swiss-Prot 2026_03 registry")
    refs = {}
    for line, value in enumerate(raw.splitlines(), 1):
        row = json.loads(value)
        if validate_protein_reference(row, path=Path(REGISTRY), line=line) or row["protein_id"] in refs:
            raise ValueError(f"invalid or duplicate protein at registry line {line}")
        refs[row["protein_id"]] = row
    return refs


def validate_examples(record, path):
    rows = record.get("canonical_examples", [])
    if not isinstance(rows, list):
        raise ValueError(f"{path}: canonical_examples must be a list")
    for index, row in enumerate(rows):
        where = f"{path}: canonical example {index}"
        if not isinstance(row, dict) or not isinstance(row.get("protein_id"), str) or not row["protein_id"].strip():
            raise ValueError(f"{where} requires a protein identifier")
        for field in ("sequence_length", "sequence_version"):
            if field in row and (type(row[field]) is not int or row[field] <= 0):
                raise ValueError(f"{where}: {field} must be a positive integer")


def select_records(repo, revision, trait):
    object_format = git(repo, "rev-parse", "--show-object-format").decode().strip()
    paths = {}
    for item in git(repo, "ls-tree", "-r", "-z", revision, "data/traits/sequence").decode().split("\0"):
        if item:
            metadata, path = item.split("\t", 1)
            if Path(path).parent.name == "pfam" and path.endswith(".yaml"):
                paths[path] = metadata.split()[2]
    denominator = len(paths)
    spec = PATHSPEC
    if trait is not None:
        suffix = "-" + TRAIT.fullmatch(trait)[1].lower() + ".yaml"
        selected = [p for p in paths if p.endswith(suffix)]
        if len(selected) != 1:
            raise ValueError(f"expected one Pfam record for {trait}")
        spec, = selected
        paths = {spec: paths[spec]}
    records = {}
    process = subprocess.Popen(["git", "-C", repo, "archive", revision, "--", spec], stdout=subprocess.PIPE)
    with process, process.stdout, tarfile.open(fileobj=process.stdout, mode="r|") as archive:
        for member in archive:
            if member.isdir():
                continue
            if not member.isfile() or member.name not in paths:
                raise ValueError(f"unexpected archived Pfam member {member.name}")
            blob = paths.pop(member.name)
            value = archive.extractfile(member).read()
            # export-subst can transform archive contents. Only parse the bytes
            # identified by the source tree, including for excluded labels.
            original = hashlib.new(object_format, f"blob {len(value)}\0".encode("ascii"), usedforsecurity=False)
            original.update(value)
            if original.hexdigest() != blob:
                raise ValueError(f"archive bytes differ from the source Git blob for {member.name}")
            record = yaml.load(value, Loader=LOADER)
            if not LABEL.search(record["label"]):
                continue
            key = record["identifier"]
            match = TRAIT.fullmatch(key)
            if (not match or key in records or record.get("trait_axis") != "SEQUENCE"
                    or not member.name.endswith("-" + match[1].lower() + ".yaml")):
                raise ValueError(f"ambiguous Pfam record identity for {member.name}")
            validate_examples(record, member.name)
            records[key] = (member.name, record, hashlib.sha256(value).hexdigest(), blob)
    if process.returncode or paths:
        raise ValueError("incomplete Git archive of Pfam records")
    if trait is not None and trait not in records:
        raise ValueError(f"{trait} is outside the label filter")
    return denominator, records


def route_hold(trait, example, ref, profile):
    source = example.get("source")
    if not trait.startswith("Pfam:PF"):
        return "Pfam clan requires member evidence"
    if example.get("qualification_status", "LEGACY_UNVERIFIED") != "LEGACY_UNVERIFIED":
        return "example requires a separate qualification workflow"
    if any(key in example for key in ("sequence", "features", "trait_occurrences")):
        return "example has an inline sequence or coordinate evidence"
    if any(key in example for key in ("uniprot_release", "sequence_sha256", "sequence_version")):
        return "example already has sequence identity fields"
    if not all(equal_json(example.get(k), ref[k]) for k in ("taxon_id", "reviewed", "sequence_length")):
        return "example taxonomy, review status or sequence length differs from registry"
    families = example.get("family_classifications")
    if not isinstance(families, list) or trait not in families:
        return "historical example lacks its explicit structured Pfam association"
    if source == "UNIPROTKB_API":
        if "reference" in example:
            return "existing reference requires separate review"
        if example.get("fetched_at") != "2026-07-03" or example.get("note") != (
                f"UniProt REST search: xref:pfam-{trait.split(':')[1]}"):
            return "historical row does not match the July Pfam API selection"
    elif source == "SWISSPROT_PROFILE":
        try:
            observed = date.fromisoformat(example.get("fetched_at", ""))
        except (TypeError, ValueError):
            return "missing or invalid original profile date"
        if observed > date(2026, 9, 2):
            return "original profile date is after the frozen release"
        if not profile or trait not in profile["traits"]:
            return "exact trait absent from the original protein profile"
        for key, field in (("protein_label", "name"), ("taxon_label", "taxon_label"), ("sequence_length", "length"),
                           ("reviewed", "reviewed"), ("taxon_id", "taxon")):
            if not equal_json(example.get(key), profile.get(field)) or not equal_json(example.get(key), ref[key]):
                return f"original profile or registry differs in {key}"
    else:
        return "unsupported historical example source"
    return None


def classify(trait, path, record, digest, blob, registry, profiles):
    examples = record.get("canonical_examples") or []
    backed = sequence_backed(record, path, registry)
    groups = defaultdict(list)
    for row in examples:
        protein = row.get("protein_id")
        ref = registry.get(protein)
        if ref and ref["reviewed"] is True and ref["taxon_id"] == PLANT:
            groups[protein].append(row)
    matches = []
    for protein, rows in sorted(groups.items()):
        sources = sorted({row.get("source") or "unknown" for row in rows})
        if len(rows) != 1:
            hold = "multiple historical examples for the same accession"
        else:
            profile = profiles.get(protein)
            hold = route_hold(trait, rows[0], registry[protein], profile[0] if profile else None)
        matches.append({"protein_id": protein, "sources": sources, "hold": hold})
    routes = sorted({m["sources"][0] for m in matches if m["hold"] is None})
    if backed:
        disposition = "already_sequence_backed"
    elif routes:
        disposition = "+".join(routes)
    elif matches:
        disposition = "held_registry_match"
    else:
        disposition = "no_reviewed_arabidopsis_registry_match"
    return {"trait_id": trait, "label": record["label"], "path": path, "record_sha256": digest, "record_git_blob": blob,
            "example_count": len(examples), "sequence_backed": backed, "disposition": disposition, "matches": matches}


def inventory(repo, revision, profiles, trait=None):
    commit = git(repo, "rev-parse", "--verify", "--end-of-options", f"{revision}^{{commit}}").decode().strip()
    sequence_tree = git(repo, "rev-parse", f"{commit}:data/traits/sequence").decode().strip()
    denominator, records = select_records(repo, commit, trait)
    registry = registry_at(repo, commit)
    ids = {row.get("protein_id") for _, record, _, _ in records.values() for row in record.get("canonical_examples") or []
           if row.get("source") == "SWISSPROT_PROFILE" and row.get("protein_id") in registry}
    original = indexed_lines(profiles, "accession", ids, HASHES["profiles"])
    rows = [classify(key, *records[key], registry, original) for key in sorted(records)]
    gaps = [r for r in rows if not r["sequence_backed"]]
    pairs = {(r["trait_id"], m["protein_id"]) for r in gaps for m in r["matches"] if m["hold"] is None}
    return {"commit": commit, "sequence_tree": sequence_tree, "label_pattern": LABEL.pattern, "pfam_paths": denominator,
            "registry_sha256": HASHES["registry"], "profiles_sha256": HASHES["profiles"],
            "summary": {"selected_traits": len(rows), "strict_gaps": len(gaps),
                        "dispositions": dict(sorted(Counter(r["disposition"] for r in rows).items())),
                        "gap_candidate_pairs": len(pairs), "gap_candidate_proteins": len({p for _, p in pairs})},
            "traits": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=ROOT)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--profiles", type=Path, required=True, help="original 80,066-row profile JSONL")
    parser.add_argument("--trait", help="run exactly one named trait through the same inventory")
    args = parser.parse_args()
    if args.trait and not TRAIT.fullmatch(args.trait):
        parser.error("--trait must name a Pfam family or clan")
    print(json.dumps(inventory(args.repo, args.revision, args.profiles, args.trait), indent=2, sort_keys=True))
