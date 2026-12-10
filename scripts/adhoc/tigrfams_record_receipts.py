"""Reconcile #1445 licence-only edits with the current PTM data receipts (2026-12-10).

Input: selected canonical YAMLs, the cross-Mech inventory and the durable grounding
registries. Output: a plan for the historical migration's rollback-capable writer.
"""

import hashlib
import json
from pathlib import Path

import grounding_registry_layout as layout
import validate_uniprot_grounding as grounding
from repair_cdd_errata import _qualified_occurrence_evidence_ids


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def checked_pin(stored: str, live: str, original: str, corrected: str, path: str) -> str:
    """A retry may find either side of the licence-only edit installed first."""
    corrected_hash = sha256(corrected)
    if live not in (original, corrected) or stored not in (sha256(original), corrected_hash):
        raise ValueError(f"{path}: stale record_sha256 cannot be refreshed")
    return corrected_hash


def verified_image(path: Path) -> layout.RegistryImage:
    image = layout.read_registry(path)
    if image.kind != "sharded" or image.issues:
        raise ValueError(f"{path}: expected a verified sharded registry, got {image.issues[:1]}")
    return image


def plan_receipts(
    root: Path, records: dict[str, tuple[str, str, str, str]]
) -> tuple[dict[Path, str], int, int]:
    """Return prospective outputs and changed row counts, preserving evidence and gate IDs.

    records maps a relative path to (identifier, live text, exact original text,
    corrected text). Both a first run and a retry after an interrupted older
    version of the migration must pass the same stored-preimage check.
    """
    outputs = {}
    cross_mech = root / "data/cross_mech"
    coverage_path = cross_mech / "coverage.json"
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    pins = coverage["record_sha256"]
    inventory = cross_mech / "protein_inventory.jsonl"
    with inventory.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != coverage["artifact_sha256"][inventory.name]:
            raise ValueError(f"{inventory}: does not match its coverage manifest")
    with inventory.open(encoding="utf-8") as stream:
        projected = {item["record_path"] for line in stream
                     for item in json.loads(line)["ptm_examples"] if item["record_path"] in records}
    if projected != records.keys() & pins.keys():
        raise ValueError("selected cross-Mech record pins do not match the published example paths")
    coverage_count = 0
    for path in projected:
        _, live, original, corrected = records[path]
        updated = checked_pin(pins[path], live, original, corrected, path)
        if updated != pins[path]:
            pins[path] = updated
            coverage_count += 1
    if coverage_count:
        outputs[coverage_path] = json.dumps(coverage, indent=2, sort_keys=True) + "\n"

    directory = root / "data/grounding"
    bindings_path = directory / "qualified_record_bindings.jsonl.d"
    bindings = verified_image(bindings_path)
    identifiers = {info[0] for info in records.values()}
    required = {}
    cache = {}
    for path, (identifier, _live, _original, corrected) in records.items():
        if not grounding._qualification_scan_required(corrected, require_qualified=False):
            continue
        absolute = root / path
        value, error = grounding._load_yaml_value(absolute, corrected)
        if error or not isinstance(value, dict):
            raise ValueError(f"{path}: could not validate the qualified record: {error}")
        occurrence_ids = _qualified_occurrence_evidence_ids(value, identifier)
        if grounding._qualified_claim_facts(value)[0] and not occurrence_ids:
            raise ValueError(f"{path}: qualified claim lacks a bound occurrence")
        for evidence_id in occurrence_ids:
            if evidence_id in required:
                raise ValueError(f"{evidence_id}: repeated qualified occurrence")
            required[evidence_id] = path
        cache[absolute] = (value, sha256(corrected), [])
    evidence = {}
    registry = {}
    if required:
        for _, _, line in verified_image(directory / "occurrence_evidence.jsonl.d").lines:
            row = json.loads(line)
            if row["evidence_id"] in required:
                evidence[row["evidence_id"]] = row
        registry, problems = grounding.load_registry(directory / "protein_registry.jsonl")
        if problems:
            raise ValueError(f"invalid protein registry: {problems[0].message}")

    seen = set()
    binding_count = 0
    lines = []
    for shard, number, line in bindings.lines:
        row = json.loads(line)
        path = row["record_path"]
        if path in records or row["trait_id"] in identifiers:
            evidence_id = row["evidence_id"]
            if required.get(evidence_id) != path or evidence_id in seen:
                raise ValueError(f"{evidence_id}: binding does not identify one selected occurrence")
            seen.add(evidence_id)
            _, live, original, corrected = records[path]
            updated = checked_pin(row["record_sha256"], live, original, corrected, path)
            if row["record_sha256"] != updated:
                row["record_sha256"] = updated
                line = layout.canonical_line(row)
                binding_count += 1
            _, problems = grounding._validate_qualified_record_binding(
                row, path=shard, line=number, evidence_registry=evidence, registry=registry,
                binding_resolution_ledger=None, binding_approval_ledger=None,
                binding_approval_sha256=None, record_cache=cache,
                repo_root=root, traits_root=root / "data/traits",
            )
            if problems:
                raise ValueError(f"{evidence_id}: {problems[0].code}: {problems[0].message}")
        lines.append(line)
    if seen != required.keys():
        raise ValueError(f"qualified occurrences lack bindings: {sorted(required.keys() - seen)}")
    if binding_count:
        outputs[bindings_path] = "".join(lines)
    return outputs, coverage_count, binding_count
