"""Reconcile #1445 licence-only edits with the current PTM data receipts (2026-12-10).

Input: selected canonical YAMLs, the cross-Mech inventory and the durable grounding
registries. Output: a plan for the historical migration's rollback-capable writer.
"""

import hashlib
import io
import json
import shutil
import tempfile
from pathlib import Path

import grounding_registry_layout as layout
import validate_uniprot_grounding as grounding
from repair_cdd_errata import _qualified_occurrence_evidence_ids


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def checked_pin(stored: str, live: str, originals: tuple[str, ...], corrected: str, path: str) -> str:
    """A retry may find the record or its receipts already installed."""
    corrected_hash = sha256(corrected)
    if (live != corrected and live not in originals) or (
        stored != corrected_hash and all(stored != sha256(original) for original in originals)
    ):
        raise ValueError(f"{path}: stale record_sha256 cannot be refreshed")
    return corrected_hash


def verified_image(path: Path) -> layout.RegistryImage:
    image = layout.read_registry(path)
    if image.kind != "sharded" or image.issues:
        raise ValueError(f"{path}: expected a verified sharded registry, got {image.issues[:1]}")
    return image


def binding_backup(root: Path, path: Path) -> Path:
    digest = hashlib.sha256((path / layout.MANIFEST_NAME).read_bytes()).hexdigest()
    return root / ".temp/tigrfams-binding-preimages" / digest / path.name


def preserve_binding_preimage(root: Path, path: Path) -> None:
    """Publish a verified, complete registry copy before the first shard changes."""
    backup = binding_backup(root, path)
    if not backup.exists():
        backup.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=backup.parent) as tmp:
            staged = Path(tmp) / path.name
            shutil.copytree(path, staged, ignore=shutil.ignore_patterns(*layout.TOLERATED_ENTRIES))
            verified_image(staged)
            if (staged / layout.MANIFEST_NAME).read_bytes() != (path / layout.MANIFEST_NAME).read_bytes():
                raise ValueError(f"{path}: binding manifest changed while saving the preimage")
            staged.rename(backup)
    verified_image(backup)
    if (backup / layout.MANIFEST_NAME).read_bytes() != (path / layout.MANIFEST_NAME).read_bytes():
        raise ValueError(f"{backup}: saved binding preimage has a different manifest")


def binding_preimage(root: Path, path: Path) -> layout.RegistryImage:
    image = layout.read_registry(path)
    if image.kind == "sharded" and not image.issues:
        return image
    if {issue.code for issue in image.issues} == {"registry_manifest_mismatch"}:
        backup = binding_backup(root, path)
        if backup.is_dir():
            original = verified_image(backup)
            if (backup / layout.MANIFEST_NAME).read_bytes() == (path / layout.MANIFEST_NAME).read_bytes():
                return original
    raise ValueError(f"{path}: expected a verified sharded registry or its saved preimage: {image.issues[:1]}")


def verify_partial_install(path: Path, original: Path, prospective: str) -> int:
    """Check each live shard and count the binding rows still awaiting repair."""
    final_shards = layout.split_registry_text(prospective)
    entries = {p.name for p in path.iterdir()} - layout.TOLERATED_ENTRIES
    if entries != set(final_shards) | {layout.MANIFEST_NAME}:
        raise ValueError(f"{path}: binding shard set changed during the interrupted install")
    pending = 0
    for name, new in final_shards.items():
        observed = (path / name).read_bytes()
        if observed == new:
            continue
        if observed != (original / name).read_bytes():
            raise ValueError(f"{path / name}: binding shard differs from both verified images")
        pending += sum(a != b for a, b in zip(observed.split(b"\n"), new.split(b"\n"), strict=True))
    return pending


def plan_receipts(
    root: Path, records: dict[str, tuple[str, str, tuple[str, ...], str]]
) -> tuple[dict[Path, str], int, int]:
    """Return prospective outputs and changed row counts, preserving evidence and gate IDs.

    records maps a relative path to (identifier, live text, possible exact preimages,
    corrected text). Both a first run and a retry after an interrupted older
    version of the migration must pass the same stored-preimage check.
    """
    prior_pins = {}

    def target_hash(path, stored):
        _, live, originals, corrected = records[path]
        updated = checked_pin(stored, live, originals, corrected, path)
        if stored != updated and prior_pins.setdefault(path, stored) != stored:
            raise ValueError(f"{path}: receipts disagree on the record's pre-migration hash")
        return updated

    outputs = {}
    cross_mech = root / "data/cross_mech"
    coverage_path = cross_mech / "coverage.json"
    coverage = json.loads(coverage_path.read_text(encoding="utf-8"))
    pins = coverage["record_sha256"]
    inventory = cross_mech / "protein_inventory.jsonl"
    snapshot = inventory.read_bytes()
    if hashlib.sha256(snapshot).hexdigest() != coverage["artifact_sha256"][inventory.name]:
        raise ValueError(f"{inventory}: does not match its coverage manifest")
    identifiers = {info[0] for info in records.values()}
    projected = set()
    with io.BytesIO(snapshot) as stream:
        for line in stream:
            for item in json.loads(line)["ptm_examples"]:
                path, identifier = item["record_path"], item["trait_id"]
                if path in records or identifier in identifiers:
                    if path not in records or records[path][0] != identifier:
                        raise ValueError(f"{path}: published example identity {identifier} disagrees with selected records")
                    projected.add(path)
    if projected != records.keys() & pins.keys():
        raise ValueError("selected cross-Mech record pins do not match the published example paths")
    coverage_count = 0
    for path in projected:
        updated = target_hash(path, pins[path])
        if updated != pins[path]:
            pins[path] = updated
            coverage_count += 1
    if coverage_count:
        outputs[coverage_path] = json.dumps(coverage, indent=2, sort_keys=True) + "\n"

    directory = root / "data/grounding"
    bindings_path = directory / "qualified_record_bindings.jsonl.d"
    bindings = binding_preimage(root, bindings_path)
    required = {}
    cache = {}
    for path, (identifier, _live, _original, corrected) in records.items():
        if not grounding._qualification_scan_required(corrected, require_qualified=False):
            continue
        absolute = (root / path).resolve()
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
            updated = target_hash(path, row["record_sha256"])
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
    if binding_count or bindings.path != bindings_path:
        prospective = "".join(lines)
        if bindings.path != bindings_path:
            binding_count = verify_partial_install(bindings_path, bindings.path, prospective)
        outputs[bindings_path] = prospective
    return outputs, coverage_count, binding_count
