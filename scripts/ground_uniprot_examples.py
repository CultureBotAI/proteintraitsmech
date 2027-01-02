#!/usr/bin/env python3
"""Resolve UniProt grounding candidates and explicitly promote reviewed examples.

This command is the fail-closed boundary between evidence discovery and trait-record
mutation.  ``resolve`` reads a candidate JSONL ledger and pinned local providers.  It
never writes under ``data/traits``; it emits deterministic resolved/review ledgers and a
deduplicated ProteinReference registry.  ``promote`` is dry-run by default, requires an
approval TSV bound to the exact resolution digest, rechecks provider-entry digests, and
uses :func:`record_io.write_validated_record` for every applied record.

Typical use::

    uv run python scripts/ground_uniprot_examples.py resolve \
      --queue reports/uniprot-grounding/candidates.jsonl \
      --providers protein-registry,interpro --batch ready-local

    # Copy review.tsv to approved.tsv and set decision=APPROVED only after review.
    uv run python scripts/ground_uniprot_examples.py promote \
      --resolved reports/uniprot-grounding/resolved.jsonl \
      --approved reports/uniprot-grounding/approved.tsv --apply

There is intentionally no ``--allow-stale`` switch.  Re-resolve against changed source
entries and review the new resolution digest instead.

ECOD/SIFTS candidates can be resolved for review, but promotion is deliberately blocked
until the standalone semantic validator can replay an installed durable mapping registry
against its pinned ECOD source and immutable SIFTS manifest.
"""

from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import os
import re
import signal
import sys
import tempfile
import threading
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Collection
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

import yaml

import grounding_registry_layout as layout
from example_coordinates import coordinate_status
from go_true_path import (
    DEFAULT_GO_EDGES,
    DEFAULT_GO_OBO,
    GoRelease,
    GoTruePathError,
    load_go_obo,
)
from fetch_uniprot_registry import (
    RegistryBuildError as FetchReceiptError,
    VerifiedFetchReceipt,
    verify_fetch_receipt,
)
from prints_kdat import (
    PRINTS_42_0_SHA256,
    PRINTS_42_0_SOURCE_ARTIFACT,  # noqa: F401 - public fixture/provider compatibility
    PrintsRelease,
    build_fingerprint_representation,
    parse_prints_kdat,
)
from prints_snapshot import (
    EXPECTED_PRINTS_SNAPSHOT_ID,
    HIERARCHY_NAME as PRINTS_HIERARCHY_NAME,
    MANIFEST_NAME as PRINTS_MANIFEST_NAME,
    PrintsSnapshotError,
    verify_prints_manifest,
)
from record_io import RecordChangedError, replace_block, write_validated_record
from uniprot_record_content_gate import (
    DEFAULT_PANTHER_CLASSIFICATIONS as DEFAULT_CONTENT_GATE_PANTHER_CLASSIFICATIONS,
    DEFAULT_PFAM_CLANS as DEFAULT_CONTENT_GATE_PFAM_CLANS,
    DEFAULT_PFAM_TYPES as DEFAULT_CONTENT_GATE_PFAM_TYPES,
    HARD as CONTENT_GATE_HARD,
    INTERPRO_109_XML_SHA256,
    PANTHER_19_CLASSIFICATIONS_SHA256,
    PFAM_A_CLANS_SHA256,
    PFAM_TYPES_SHA256,
    HARD_CODES as CONTENT_GATE_HARD_CODES,
    ContentGateError,
    RecordContentGate,
    SourceConfig,
    hard_reasons as record_content_hard_reasons,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TRAITS = REPO_ROOT / "data" / "traits"
DEFAULT_RESIDUE_FRAME = REPO_ROOT / "data" / "raw" / "align_cache" / "residue_frame.json"
DEFAULT_INTERPRO_FRAME = REPO_ROOT / "data" / "raw" / "align_cache" / "interpro_frame.json"
DEFAULT_INTERPRO_GROUPED_FRAME = (
    REPO_ROOT / "data" / "raw" / "align_cache" / "interpro_grouped_locations.json"
)
DEFAULT_PROFILES = REPO_ROOT / "data" / "profiles" / "profiles.jsonl"
DEFAULT_PRINTS_DIR = REPO_ROOT / "data" / "raw" / "interpro_members"
DEFAULT_PRINTS_API = DEFAULT_PRINTS_DIR / "prints.jsonl"
DEFAULT_PRINTS_KDAT = DEFAULT_PRINTS_DIR / "prints42_0.kdat"
DEFAULT_PRINTS_HIERARCHY = DEFAULT_PRINTS_DIR / PRINTS_HIERARCHY_NAME
DEFAULT_PRINTS_MANIFEST = DEFAULT_PRINTS_DIR / PRINTS_MANIFEST_NAME
DEFAULT_INTERPRO_XML = REPO_ROOT / "data" / "raw" / "interpro" / "interpro.xml.gz"
DEFAULT_OUT_DIR = REPO_ROOT / "reports" / "uniprot-grounding"
DEFAULT_EVIDENCE_REGISTRY = DEFAULT_OUT_DIR / "occurrence_evidence.jsonl"
DEFAULT_MEMBERSHIP_REGISTRY = DEFAULT_OUT_DIR / "uniprot_memberships.jsonl"
DEFAULT_DURABLE_PROTEIN_REGISTRY = REPO_ROOT / "data" / "grounding" / "protein_registry.jsonl"
# Evidence and bindings are sharded ``.jsonl.d`` directories (#801); see
# grounding_registry_layout.py. The protein and membership registries stay flat.
DEFAULT_DURABLE_EVIDENCE_REGISTRY = (
    REPO_ROOT / "data" / "grounding" / "occurrence_evidence.jsonl.d"
)
DEFAULT_DURABLE_MEMBERSHIP_REGISTRY = REPO_ROOT / "data" / "grounding" / "uniprot_memberships.jsonl"
DEFAULT_DURABLE_QUALIFIED_RECORD_BINDINGS = (
    REPO_ROOT / "data" / "grounding" / "qualified_record_bindings.jsonl.d"
)
PROTECTED_GROUNDING_ROOT = REPO_ROOT / "data" / "grounding"
MAX_PROMOTION_BATCH = 1_000
MIN_SOURCE_REVIEWS = 25

_CONTENT_GATE_CANDIDATE_FIELDS = (
    "candidate_id",
    "trait_id",
    "source_trait_id",
    "mapping_method",
    "scope",
    "sequence_length",
    "intervals",
)

# Exact UniProt exact-accession facts (`uniprot_membership_snapshot`): a cross-reference
# or catalytic-activity reaction is membership, a GO cross-reference is an annotation.
# Both are replayed from the same content-addressed snapshot (#652).
_UNIPROT_FACT_METHODS = frozenset({"SOURCE_MEMBERSHIP", "SOURCE_ANNOTATION"})
# The validator keeps ComplexPortal and Rhea's source-native lanes receipt-locked. The
# REST lane requires the verified batch receipt (#973). The one archive control
# has a separate, explicit replay gate and cannot be mixed into a REST batch.
_UNIPROT_RECEIPT_REQUIRED_NAMESPACES = frozenset({"ComplexPortal", "RHEA", "GO"})

_MEMBERSHIP_RESOLUTION_REASONS = {
    "full release-pinned sequence and checksum require resolution",
    "exact membership must be replayed from a same-response UniProt xref snapshot",
}

_SFLD_SOURCE_MODEL_REPAIR_REASON = "unqualifiable:sfld_source_model_repair_required"
_PRINTS_FINGERPRINT_MODEL_REPLAY_REASON = "unqualifiable:prints_fingerprint_model_replay_required"

_UNIPROT = re.compile(
    r"^UniProtKB:([OPQ][0-9][A-Z0-9]{3}[0-9]|"
    r"[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2})(?:-([0-9]+))?$"
)
_TAXON = re.compile(r"^NCBITaxon:[0-9]+$")
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_SEQUENCE = re.compile(r"^[ACDEFGHIKLMNPQRSTVWYUOBZJX*]+$")
_CURIE = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*:[A-Za-z0-9._-]+$")

_CANDIDATE_ID_FIELDS = (
    "trait_id",
    "protein_id",
    "source_trait_id",
    "mapping_method",
    "evidence_source",
    "source_release",
    "sequence_release",
    "sequence_sha256",
    "scope",
    "coordinate_frame",
    "intervals",
    "residue_positions",
)
_NATIVE_CANDIDATE_FIELDS = ("native_source", "native_location_set_sha256", "native_locations")

_REVIEW_COLUMNS = (
    "candidate_id",
    "resolution_digest",
    "decision",
    "qualification_status",
    "trait_id",
    "protein_id",
    "record_path",
    "source_namespace",
    "trait_axis",
    "trait_category",
    "scope",
    "evidence_tier",
    "mapping_method",
    "source_trait_id",
    "inheritance_path",
    "evidence_source",
    "source_release",
    "uniprot_release",
    "uniprot_fragment",
    "intervals",
    "residue_positions",
    "expected_residues",
    "review_flags",
    "reasons",
    "reviewer",
    "reviewed_at",
    "review_notes",
)

# Appended before the reviewer columns only when the batch carries DUF discovery-lead
# rows (duf_lead_provenance, research/duf-discovery-leads.md), so every other lane's
# review TSV keeps exactly _REVIEW_COLUMNS (#1072).
_DUF_REVIEW_COLUMNS = (
    "duf_lead_status",
    "duf_lead_rank",
    "duf_lead_reviewed",
    "duf_snapshot",
    "other_pfam_signatures",
    "multi_domain_whole_protein",
)

_REVIEW_DATE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class GroundingError(ValueError):
    """A command-level safety invariant failed."""


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _value_digest(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _text_digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _is_sfld_grounding(*claims: Any) -> bool:
    """Recognize SFLD identity independently of mutable qualification fields."""

    for claim in claims:
        if not isinstance(claim, dict):
            continue
        namespace = _clean_text(claim.get("source_namespace"))
        if namespace and namespace.upper() == "SFLD":
            return True
        for field_name in ("identifier", "trait_id", "source_trait_id"):
            curie = _clean_text(claim.get(field_name))
            if curie and curie.partition(":")[0].upper() == "SFLD":
                return True
    return False


def _is_prints_grounding(*claims: Any) -> bool:
    """Recognize PRINTS identity independently of mutable qualification fields."""

    for claim in claims:
        if not isinstance(claim, dict):
            continue
        namespace = _clean_text(claim.get("source_namespace"))
        if namespace and namespace.upper() == "PRINTS":
            return True
        for field_name in ("identifier", "trait_id", "source_trait_id"):
            curie = _clean_text(claim.get(field_name))
            if curie and curie.partition(":")[0].upper() == "PRINTS":
                return True
    return False


def _prints_representation_projection(representation: Any) -> dict[str, Any] | None:
    """Return the source-model fields that must replay independently of prose."""

    if not isinstance(representation, dict):
        return None
    motifs = representation.get("motifs")
    if not isinstance(motifs, list) or any(not isinstance(motif, dict) for motif in motifs):
        return None
    return {
        "source_accession": representation.get("source_accession"),
        "source_release": representation.get("source_release"),
        "representation_type": representation.get("representation_type"),
        "source_artifact": representation.get("source_artifact"),
        "source_artifact_sha256": representation.get("source_artifact_sha256"),
        "source_record_sha256": representation.get("source_record_sha256"),
        "compatible_derivation_tool_hint": representation.get("compatible_derivation_tool_hint"),
        "motif_count": representation.get("motif_count"),
        "motifs": [
            {
                "ordinal": motif.get("ordinal"),
                "motif_code": motif.get("motif_code"),
                "length": motif.get("length"),
                "description": motif.get("description"),
                "training_instance_count": motif.get("training_instance_count"),
                "source_motif_sha256": motif.get("source_motif_sha256"),
                "training_distance_from_previous_min": motif.get(
                    "training_distance_from_previous_min"
                ),
                "training_distance_from_previous_max": motif.get(
                    "training_distance_from_previous_max"
                ),
                **(
                    {
                        "inter_motif_distance_constraint": motif.get(
                            "inter_motif_distance_constraint"
                        )
                    }
                    if "inter_motif_distance_constraint" in motif
                    else {}
                ),
            }
            for motif in motifs
        ],
    }


def _prints_interval_shape_diagnostic(
    row: dict[str, Any],
    record: dict[str, Any],
    intervals: list[dict[str, int]],
    context: ProviderContext,
) -> tuple[dict[str, Any] | None, list[dict[str, Any]], list[str]]:
    """Compare anonymous interval shape with a PRINTS model, without replay claims.

    InterPro-frame locations have lost hit grouping and motif identity.  Ascending
    starts plus a model-compatible count/length vector are therefore only shape
    compatibility, never proof of an ordered fingerprint occurrence.  This
    diagnostic deliberately cannot discharge the source-wide PRINTS gate.
    """

    if "prints-snapshot" not in context.providers:
        return None, [], []
    if context.prints_release is None or context.prints_manifest is None:
        return (
            None,
            [],
            ["missing:prints_snapshot_provider"],
        )
    trait_id = _clean_text(record.get("identifier")) or _clean_text(row.get("trait_id"))
    source_trait_id = _clean_text(row.get("source_trait_id")) or trait_id
    if not source_trait_id or not source_trait_id.upper().startswith("PRINTS:"):
        return None, [], ["mismatch:prints_source_trait_id"]
    accession = source_trait_id.split(":", 1)[1]
    fingerprint = context.prints_release.fingerprints.get(accession)
    if fingerprint is None:
        return None, [], ["missing:prints_fingerprint_model"]

    observed_lengths = [interval["end"] - interval["start"] + 1 for interval in intervals]
    expected_lengths = [motif.length for motif in fingerprint.motifs]
    starts = [interval["start"] for interval in intervals]
    count_matches = len(intervals) == fingerprint.declared_motif_count
    starts_ascending = all(left < right for left, right in zip(starts, starts[1:]))
    length_vector_matches = count_matches and observed_lengths == expected_lengths
    diagnostic_reasons: list[str] = []
    if not count_matches:
        diagnostic_reasons.append("mismatch:prints_anonymous_interval_count_vs_motif_count")
        status = (
            "ANONYMOUS_INTERVAL_COUNT_SHORT"
            if len(intervals) < fingerprint.declared_motif_count
            else "ANONYMOUS_INTERVAL_COUNT_MISMATCH"
        )
    elif not starts_ascending:
        diagnostic_reasons.append("mismatch:prints_anonymous_interval_start_order")
        status = "ANONYMOUS_INTERVAL_START_ORDER_MISMATCH"
    elif not length_vector_matches:
        diagnostic_reasons.append("mismatch:prints_anonymous_interval_length_vector")
        status = "ANONYMOUS_INTERVAL_LENGTH_VECTOR_MISMATCH"
    else:
        status = "ANONYMOUS_INTERVAL_SHAPE_COMPATIBLE"

    expected_representation = build_fingerprint_representation(context.prints_release, fingerprint)
    representations = record.get("sequence_fingerprint_representations")
    if not isinstance(representations, list) or not representations:
        record_model_status = "MISSING_RECORD_REPRESENTATION"
        diagnostic_reasons.append("missing:prints_record_fingerprint_representation")
    else:
        matching = [
            representation
            for representation in representations
            if isinstance(representation, dict)
            and representation.get("source_accession") == f"PRINTS:{fingerprint.accession}"
        ]
        if len(matching) != 1:
            record_model_status = "AMBIGUOUS_RECORD_REPRESENTATION"
            diagnostic_reasons.append("mismatch:prints_record_fingerprint_representation")
        elif _prints_representation_projection(matching[0]) != expected_representation:
            record_model_status = "MISMATCHED_RECORD_REPRESENTATION"
            diagnostic_reasons.append("mismatch:prints_record_fingerprint_representation")
        else:
            record_model_status = "EXACT_RECORD_REPRESENTATION"

    manifest_id = str(context.prints_manifest["manifest_id"])
    model_projection = {
        "manifest_id": manifest_id,
        "source_accession": f"PRINTS:{fingerprint.accession}",
        "source_release": context.prints_release.release,
        "source_artifact_sha256": context.prints_release.source_artifact_sha256,
        "source_record_sha256": fingerprint.source_record_sha256,
        "motif_count": fingerprint.declared_motif_count,
        "motifs": expected_representation["motifs"],
    }
    evidence = _provider_evidence(
        "prints_fingerprint_model",
        context.prints_manifest_path or Path("."),
        f"PRINTS:{fingerprint.accession}",
        model_projection,
        {"source": "PRINTS", "release": context.prints_release.release},
        trait_id=trait_id,
    )
    evidence["snapshot_manifest_id"] = manifest_id
    evidence["source_record_sha256"] = fingerprint.source_record_sha256
    diagnostic = {
        "status": status,
        "diagnostic_semantics": (
            "ANONYMOUS_INTERVAL_SHAPE_COMPATIBILITY_NOT_MOTIF_OCCURRENCE_REPLAY"
        ),
        "motif_identity_verified": False,
        "occurrence_grouping_verified": False,
        "grounding_eligible": False,
        "record_model_status": record_model_status,
        "source_accession": f"PRINTS:{fingerprint.accession}",
        "source_release": context.prints_release.release,
        "snapshot_manifest_id": manifest_id,
        "source_artifact_sha256": context.prints_release.source_artifact_sha256,
        "source_record_sha256": fingerprint.source_record_sha256,
        "expected_motif_count": fingerprint.declared_motif_count,
        "observed_interval_count": len(intervals),
        "expected_motif_lengths": expected_lengths,
        "observed_interval_lengths": observed_lengths,
        "observed_intervals": intervals,
        "ascending_interval_starts": starts_ascending,
        "count_matches_model": count_matches,
        "length_vector_matches_model": length_vector_matches,
    }
    return diagnostic, [evidence], diagnostic_reasons


def _accession(protein_id: str | None) -> str | None:
    if not protein_id:
        return None
    return protein_id.split(":", 1)[1] if protein_id.startswith("UniProtKB:") else protein_id


def _normalise_sha(value: Any) -> str | None:
    text = _clean_text(value)
    if text and text.lower().startswith("sha256:"):
        text = text.split(":", 1)[1]
    return text.lower() if text else None


def _normalise_intervals(value: Any) -> tuple[list[dict[str, int]], list[str]]:
    if value in (None, ""):
        return [], []
    if not isinstance(value, list):
        return [], ["invalid:intervals_not_a_list"]
    out: list[dict[str, int]] = []
    reasons: list[str] = []
    for number, raw in enumerate(value, 1):
        if isinstance(raw, dict):
            start, end = raw.get("start"), raw.get("end")
        elif isinstance(raw, (list, tuple)) and len(raw) == 2:
            start, end = raw
        else:
            reasons.append(f"invalid:interval_{number}_shape")
            continue
        try:
            start, end = int(start), int(end)
        except (TypeError, ValueError, OverflowError):
            reasons.append(f"invalid:interval_{number}_coordinate")
            continue
        out.append({"start": start, "end": end})
    return sorted(out, key=lambda row: (row["start"], row["end"])), reasons


def _normalise_positions(value: Any) -> tuple[list[int], list[str]]:
    if value in (None, ""):
        return [], []
    if not isinstance(value, list):
        return [], ["invalid:residue_positions_not_a_list"]
    out: list[int] = []
    reasons: list[str] = []
    for number, raw in enumerate(value, 1):
        try:
            out.append(int(raw))
        except (TypeError, ValueError):
            reasons.append(f"invalid:residue_position_{number}")
    return sorted(set(out)), reasons


def _native_candidate(row: dict[str, Any]) -> bool:
    return any(key in row for key in _NATIVE_CANDIDATE_FIELDS)


def _row_occurrences(row: dict[str, Any]) -> list[dict[str, Any]]:
    if _native_candidate(row):
        values = row.get("trait_occurrences")
        if "trait_occurrence" in row:
            raise GroundingError("invalid:mixed_singular_native_occurrence")
    else:
        values = [row.get("trait_occurrence")]
        if "trait_occurrences" in row:
            raise GroundingError("invalid:unsupported_plural_occurrences")
    if not isinstance(values, list) or not values or any(not isinstance(v, dict) for v in values):
        raise GroundingError("missing:qualified_trait_occurrence")
    return values


def _row_evidence(row: dict[str, Any]) -> list[dict[str, Any]]:
    if _native_candidate(row):
        values = row.get("grounding_evidence_rows")
        if "grounding_evidence" in row:
            raise GroundingError("invalid:mixed_singular_native_evidence")
    else:
        values = [row.get("grounding_evidence")]
        if "grounding_evidence_rows" in row:
            raise GroundingError("invalid:unsupported_plural_evidence")
    if not isinstance(values, list) or not values or any(not isinstance(v, dict) for v in values):
        raise GroundingError(f"{row.get('candidate_id')}: missing grounding_evidence projection")
    return values


def _row_members(row: dict[str, Any]) -> list[tuple[dict, dict]]:
    occurrences, evidence = _row_occurrences(row), _row_evidence(row)
    if len(occurrences) != len(evidence):
        raise GroundingError("invalid:native_occurrence_evidence_cardinality")
    ids = [e.get("evidence_id") for e in evidence]
    if any(not isinstance(key, str) or not key for key in ids) or len(set(ids)) != len(ids):
        raise GroundingError("invalid:duplicate_or_missing_occurrence_evidence_id")
    members = list(zip(occurrences, evidence, strict=True))
    if any(o.get("source_evidence_id") != e["evidence_id"] for o, e in members):
        raise GroundingError("mismatch:occurrence_evidence_member")
    return members


def derive_candidate_id(row: dict[str, Any]) -> str:
    """Stable evidence identity shared by audits and candidate generators.

    The full digest is deliberately retained.  A new source or UniProt release,
    sequence checksum, or coordinate set is a new review candidate; changing only a
    display label is not.  Missing fields are represented as JSON null/empty arrays so
    incomplete generator rows still receive a deterministic ID after normalization.
    """
    intervals, _ = _normalise_intervals(row.get("intervals"))
    positions, _ = _normalise_positions(row.get("residue_positions"))
    identity = {
        "trait_id": _clean_text(row.get("trait_id")),
        "protein_id": _clean_text(row.get("protein_id")),
        "source_trait_id": _clean_text(row.get("source_trait_id")),
        "mapping_method": _clean_text(row.get("mapping_method")),
        "evidence_source": _clean_text(row.get("evidence_source")),
        "source_release": _clean_text(row.get("source_release")),
        "sequence_release": _clean_text(row.get("uniprot_release") or row.get("sequence_release")),
        "sequence_sha256": _normalise_sha(row.get("sequence_sha256")),
        "scope": _clean_text(row.get("scope")),
        "coordinate_frame": _clean_text(row.get("coordinate_frame")),
        "intervals": intervals,
        "residue_positions": positions,
    }
    if (
        identity["mapping_method"] == "SOURCE_ANNOTATION"
        and str(identity["trait_id"] or "").startswith("GO:")
        and str(identity["source_trait_id"] or "").startswith("GO:")
    ):
        # A GO annotation candidate is the claim (protein, record term). The descendant
        # annotation a true-path inheritance resolves to is evidence, bound by the
        # resolution digest and the evidence row, so the candidate keeps its staging ID
        # through review, promotion, and durable replay (#1002, #1037).
        identity["source_trait_id"] = identity["trait_id"]
    payload = {key: identity[key] for key in _CANDIDATE_ID_FIELDS}
    if _native_candidate(row):
        payload.update({key: row.get(key) for key in _NATIVE_CANDIDATE_FIELDS})
    if identity["mapping_method"] == "SIFTS_RESIDUE_MAPPING":
        # One SIFTS-bound trait/protein pair can have several independently reviewable
        # structure occurrences.  Their exact structure, chain, and content-addressed
        # mapping must therefore remain distinct producer rows.
        payload.update(
            {
                "structure_id": _clean_text(row.get("structure_id")),
                "chain_id": _clean_text(row.get("chain_id")),
                "ecod_domain_id": _clean_text(row.get("ecod_domain_id")),
                "sifts_mapping_id": _clean_text(row.get("sifts_mapping_id")),
            }
        )
    if identity["mapping_method"] == "INTERPRO_MATCH":
        interpro_location_id = _clean_text(row.get("interpro_location_id"))
        if interpro_location_id:
            payload["interpro_location_id"] = interpro_location_id
    return "ug-" + _value_digest(payload)


# Excluded from the resolution digest, deliberately. `record_preimage` is the
# reviewed record text carried so the promoter never has to ask Git what the
# record used to look like (#607). Including it would move every row's digest and
# invalidate every approval already bound to one, forcing a re-review of work that
# has not changed. It needs no digest coverage of its own: `record_sha256` IS in
# the digest, and the promoter refuses a preimage that does not hash to it, so a
# tampered preimage is caught by the field that is covered.
_DIGEST_EXCLUDED_FIELDS = frozenset({"resolution_digest", "record_preimage"})


def _resolution_digest(row: dict[str, Any]) -> str:
    return _value_digest(
        {key: value for key, value in row.items() if key not in _DIGEST_EXCLUDED_FIELDS}
    )


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise GroundingError(f"JSONL input does not exist: {path}")
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise GroundingError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
            if not isinstance(row, dict):
                raise GroundingError(f"{path}:{line_number}: JSONL row is not an object")
            rows.append(row)
    return rows


def _read_verified_jsonl(raw: bytes, *, source: Path) -> list[dict[str, Any]]:
    """Parse an immutable JSONL image returned by the strict fetch verifier."""

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise GroundingError(f"verified JSONL is not strict UTF-8 ({source}): {exc}") from exc
    rows: list[dict[str, Any]] = []
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise GroundingError(f"{source}:{line_number}: invalid verified JSON: {exc}") from exc
        if not isinstance(row, dict):
            raise GroundingError(f"{source}:{line_number}: verified JSONL row is not an object")
        rows.append(row)
    return rows


def _atomic_bytes(path: Path, payload: bytes, *, create_only: bool = False) -> None:
    """Atomically install exact bytes for a non-trait artifact or rollback image."""

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if create_only:
            # Publish the complete file only if nobody won the destination first.
            try:
                os.link(temporary, path)
            except FileExistsError:
                if path.is_symlink() or not path.is_file() or path.read_bytes() != payload:
                    raise GroundingError("source destination already contains different bytes") from None
        else:
            os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _atomic_text(path: Path, text: str) -> None:
    """Atomically write a non-trait JSONL/TSV artifact."""

    _atomic_bytes(path, text.encode("utf-8"))


def _write_jsonl(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    text = "".join(_canonical_json(row) + "\n" for row in rows)
    _atomic_text(path, text)


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(REPO_ROOT.resolve()))
    except ValueError:
        return str(resolved)


def _lexical_absolute(path: Path) -> str:
    """Return the same non-symlink-resolving absolute spelling used by fetch plans."""

    return str(Path(os.path.abspath(os.fspath(path))))


def _lexical_display_path(path: str | Path) -> str:
    """Display a receipt-bound path without consulting the live filesystem."""

    lexical = Path(_lexical_absolute(Path(path)))
    repository = Path(_lexical_absolute(REPO_ROOT))
    try:
        return str(lexical.relative_to(repository))
    except ValueError:
        return str(lexical)


def _verify_resolve_fetch_boundary(args: argparse.Namespace) -> VerifiedFetchReceipt | None:
    """Verify one bounded fetch generation, or require explicit historical mode."""

    boundary_paths = {
        "--fetch-receipt": args.fetch_receipt,
        "--fetch-request-plan": args.fetch_request_plan,
        "--selector-manifest": args.selector_manifest,
        "--protein-registry": args.protein_registry,
        "--membership-registry": args.membership_registry,
        "--registry-blocked": args.registry_blocked,
    }
    if args.providers == "pdxk-public-site":
        from pdxk_public_site import BATCH

        if (
            any(path is not None for path in boundary_paths.values())
            or args.allow_unreceipted_inputs
            or args.allow_offline_uniprot_fixture
            or args.allow_offline_sifts_fixtures
            or args.expect_uniprot_release is not None
            or args.sifts_registry is not None
            or args.pdxk_source_root is not None
            or args.pdxk_receipt_root is not None
            or args.limit is not None
            or args.batch != BATCH
        ):
            raise GroundingError(
                "public PDXK resolution requires its own frozen source and exact batch"
            )
        return None

    if args.allow_unreceipted_inputs:
        receipt_only_paths = {
            name: path
            for name, path in boundary_paths.items()
            if name not in {"--protein-registry", "--membership-registry"}
        }
        supplied = sorted(name for name, path in receipt_only_paths.items() if path is not None)
        if supplied:
            raise GroundingError(
                "--allow-unreceipted-inputs cannot be combined with receipt-bound inputs: "
                + ", ".join(supplied)
            )
        if args.expect_uniprot_release is not None or args.allow_offline_uniprot_fixture:
            raise GroundingError(
                "unreceipted resolution cannot claim a receipt release or offline-fixture waiver"
            )
        return None

    missing = sorted(name for name, path in boundary_paths.items() if path is None)
    if args.expect_uniprot_release is None:
        missing.append("--expect-uniprot-release")
    if missing:
        raise GroundingError(
            "receipt-bound resolve requires all fetch-generation inputs; missing: "
            + ", ".join(sorted(missing))
            + "; use --allow-unreceipted-inputs only for the generic historical path"
        )

    assert args.fetch_receipt is not None
    assert args.fetch_request_plan is not None
    assert args.selector_manifest is not None
    assert args.protein_registry is not None
    assert args.membership_registry is not None
    assert args.registry_blocked is not None
    try:
        verified = verify_fetch_receipt(
            receipt_path=args.fetch_receipt,
            request_plan_path=args.fetch_request_plan,
        )
    except FetchReceiptError as exc:
        raise GroundingError(f"invalid UniProt fetch receipt boundary: {exc}") from exc

    plan = verified.request_plan
    receipt = verified.receipt
    # Where the verified generation is in this checkout, not where it was fetched (#1082).
    located = verified.artifact_paths
    path_bindings = {
        "candidate queue": (args.queue, located["candidate_queue"]),
        "selector manifest": (args.selector_manifest, located["selector_manifest"]),
        "request plan": (args.fetch_request_plan, located["request_plan"]),
        "fetch receipt": (args.fetch_receipt, located["fetch_receipt"]),
        "protein registry": (args.protein_registry, located["protein_registry"]),
        "membership registry": (args.membership_registry, located["membership_registry"]),
        "blocked registry": (args.registry_blocked, located["blocked_registry"]),
    }
    mismatches = [
        f"{role}: {_lexical_absolute(path)} != {expected}"
        for role, (path, expected) in path_bindings.items()
        if _lexical_absolute(path) != str(expected)
    ]
    if mismatches:
        raise GroundingError(
            "resolver inputs do not match the verified fetch generation: " + "; ".join(mismatches)
        )
    if plan["batch_id"] != args.batch or receipt["batch_id"] != args.batch:
        raise GroundingError(
            "resolver batch does not match verified fetch generation: "
            f"{args.batch!r} != {receipt['batch_id']!r}"
        )
    expected_release = args.expect_uniprot_release
    if (
        plan["expected_uniprot_release"] != expected_release
        or receipt["expected_uniprot_release"] != expected_release
        or receipt["observed_uniprot_release"] != expected_release
    ):
        raise GroundingError(
            "resolver release does not match verified fetch generation: "
            f"{expected_release!r} != {receipt['observed_uniprot_release']!r}"
        )
    acquisition_mode = plan["acquisition_mode"]
    if acquisition_mode == "OFFLINE_FIXTURE":
        if not args.allow_offline_uniprot_fixture:
            raise GroundingError(
                "OFFLINE_FIXTURE UniProt acquisition is test-only; "
                "pass --allow-offline-uniprot-fixture explicitly"
            )
    elif acquisition_mode != "UNIPROT_REST" or receipt["network_action_performed"] is not True:
        raise GroundingError(
            "production receipt-bound resolution requires a completed UNIPROT_REST acquisition"
        )
    return verified


def _stored_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else REPO_ROOT / path


def _load_sidecar(path: Path, payload_key: str = "proteins") -> tuple[dict[str, Any], dict]:
    if not path.is_file():
        return {}, {}
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GroundingError(f"cannot read provider {path}: {exc}") from exc
    if not isinstance(blob, dict):
        raise GroundingError(f"provider {path} is not a JSON object")
    if "_meta" in blob:
        payload = blob.get(payload_key)
        if not isinstance(payload, dict):
            raise GroundingError(f"provider {path} has no object-valued {payload_key!r}")
        return payload, blob.get("_meta") or {}
    return blob, {"legacy": True, "source": None, "release": None}


def _load_object_or_jsonl(path: Path, wanted: set[str] | None = None) -> dict[str, dict]:
    """Load a ProteinReference registry in JSON object, wrapped, or JSONL form."""
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8")
    try:
        blob = json.loads(text)
    except json.JSONDecodeError:
        blob = None
    rows: list[dict]
    if isinstance(blob, dict) and (blob.get("protein_id") or blob.get("accession")):
        rows = [blob]
    elif isinstance(blob, dict):
        payload = blob.get("proteins", blob)
        if isinstance(payload, dict):
            rows = []
            for key, value in payload.items():
                if key == "_meta" or not isinstance(value, dict):
                    continue
                rows.append({"protein_id": value.get("protein_id") or key, **value})
        elif isinstance(payload, list):
            rows = [row for row in payload if isinstance(row, dict)]
        else:
            raise GroundingError(f"registry {path} has an unsupported JSON shape")
    else:
        rows = _read_jsonl(path)
    out: dict[str, dict] = {}
    for row in rows:
        protein_id = _clean_text(row.get("protein_id") or row.get("accession"))
        if not protein_id:
            continue
        if not protein_id.startswith("UniProtKB:"):
            protein_id = f"UniProtKB:{protein_id}"
        if wanted is not None and protein_id not in wanted:
            continue
        if protein_id in out and out[protein_id] != row:
            raise GroundingError(f"registry {path} contains conflicting rows for {protein_id}")
        out[protein_id] = {**row, "protein_id": protein_id}
    return out


def _load_profiles(path: Path, wanted: set[str]) -> dict[str, dict]:
    if not path.is_file() or not wanted:
        return {}
    out: dict[str, dict] = {}
    with path.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise GroundingError(f"{path}:{line_number}: invalid JSON: {exc}") from exc
            protein_id = _clean_text(row.get("protein_id") or row.get("accession"))
            if protein_id and not protein_id.startswith("UniProtKB:"):
                protein_id = f"UniProtKB:{protein_id}"
            if protein_id in wanted:
                out[protein_id] = row
    return out


def _metadata_projection(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "protein_id": _clean_text(row.get("protein_id") or row.get("accession")),
        "protein_label": _clean_text(row.get("protein_label") or row.get("name")),
        "taxon_id": _clean_text(row.get("taxon_id") or row.get("taxon")),
        "taxon_label": _clean_text(row.get("taxon_label")),
        "sequence_length": row.get("sequence_length", row.get("length")),
        "reviewed": row.get("reviewed"),
    }


def _provider_evidence(
    kind: str,
    path: Path,
    key: str,
    projection: Any,
    meta: dict | None = None,
    *,
    trait_id: str | None = None,
    stable_path: str | None = None,
) -> dict[str, Any]:
    meta = meta or {}
    evidence: dict[str, Any] = {
        "kind": kind,
        "path": stable_path if stable_path is not None else _display_path(path),
        "key": key,
        "source": meta.get("source"),
        "release": meta.get("release"),
        "built": meta.get("built"),
        "entry_sha256": _value_digest(projection),
    }
    if trait_id:
        evidence["trait_id"] = trait_id
    return evidence


def derive_interpro_location_id(
    protein_id: str, source_trait_id: str, intervals: list[dict[str, int]]
) -> str:
    normalised, reasons = _normalise_intervals(intervals)
    identity = {
        "protein_id": protein_id,
        "source_trait_id": source_trait_id,
        "intervals": normalised if not reasons else copy.deepcopy(intervals),
    }
    return "interpro-location:" + _value_digest(identity)


def _normalise_interpro_location_groups(
    value: Any, protein_id: str, source_trait_id: str
) -> tuple[dict[str, list[dict[str, int]]], list[str]]:
    if not isinstance(value, list) or not value:
        return {}, ["invalid:interpro_grouped_locations"]
    out: dict[str, list[dict[str, int]]] = {}
    reasons: list[str] = []
    for number, raw_group in enumerate(value, 1):
        intervals, interval_reasons = _normalise_intervals(raw_group)
        if interval_reasons or not intervals:
            reasons.extend(f"invalid:interpro_group_{number}:{reason}" for reason in interval_reasons)
            if not intervals:
                reasons.append(f"invalid:interpro_group_{number}:empty")
            continue
        out[derive_interpro_location_id(protein_id, source_trait_id, intervals)] = intervals
    return out, reasons


@dataclass
class ProviderContext:
    providers: set[str]
    residue_path: Path
    residue: dict[str, Any] = field(default_factory=dict)
    residue_meta: dict = field(default_factory=dict)
    interpro_path: Path | None = None
    interpro: dict[str, Any] = field(default_factory=dict)
    interpro_meta: dict = field(default_factory=dict)
    interpro_grouped_path: Path | None = None
    interpro_grouped: dict[str, Any] = field(default_factory=dict)
    interpro_grouped_meta: dict = field(default_factory=dict)
    profiles_path: Path | None = None
    profiles: dict[str, dict] = field(default_factory=dict)
    registry_path: Path | None = None
    registry_evidence_path: str | None = None
    registry: dict[str, dict] = field(default_factory=dict)
    membership_path: Path | None = None
    membership_evidence_path: str | None = None
    memberships: list[dict[str, Any]] = field(default_factory=list)
    sifts_path: Path | None = None
    pdxk_source_root: Path | None = None
    pdxk_receipt_root: Path | None = None
    sifts_mappings: dict[str, dict[str, Any]] = field(default_factory=dict)
    prints_manifest_path: Path | None = None
    prints_manifest: dict[str, Any] | None = None
    prints_release: PrintsRelease | None = None
    durable_membership_path: Path = DEFAULT_DURABLE_MEMBERSHIP_REGISTRY
    go_release: GoRelease | None = None
    record_cache: dict[Path, tuple[dict, str, str]] = field(default_factory=dict)
    content_gate: RecordContentGate | None = None


def _content_gate_config(args: argparse.Namespace) -> SourceConfig:
    """Bind record-content replay to caller-selected, checksum-pinned sources."""

    return SourceConfig(
        interpro_xml=args.interpro_xml.resolve(),
        interpro_xml_sha256=args.interpro_xml_sha256,
        pfam_clans=args.pfam_clans.resolve(),
        pfam_clans_sha256=args.pfam_clans_sha256,
        pfam_types=args.pfam_types.resolve(),
        pfam_types_sha256=args.pfam_types_sha256,
        panther_classifications=args.panther_classifications.resolve(),
        panther_classifications_sha256=args.panther_classifications_sha256,
    )


def _prepare_content_gate(
    records: Iterable[dict[str, Any]], args: argparse.Namespace
) -> RecordContentGate:
    try:
        config = _content_gate_config(args)
        records = list(records)
        if (
            getattr(args, "command", None) == "promote"
            and getattr(args, "pdxk_source_root", None) is not None
            and not (config.interpro_xml.is_file() and config.panther_classifications.is_file())
        ):
            from pdxk_fixture_content_gate import IDS, PdxkContentGate

            if len(records) == len(IDS) and {r.get("identifier") for r in records} == IDS:
                return PdxkContentGate(records, config)
        return RecordContentGate(records, config)
    except ContentGateError as exc:
        raise GroundingError(f"record-content source replay failed closed: {exc}") from exc


def _provider_context(
    args: argparse.Namespace,
    candidates: list[dict],
    *,
    verified_fetch: VerifiedFetchReceipt | None = None,
) -> ProviderContext:
    providers = {part.strip() for part in args.providers.split(",") if part.strip()}
    aliases = {"residue-frame": "protein-registry", "interpro-frame": "interpro"}
    providers = {aliases.get(value, value) for value in providers}
    unknown = providers - {
        "protein-registry",
        "interpro",
        "profiles",
        "uniprot-membership",
        "sifts-mapping",
        "pdxk-public-site",
        "prints-snapshot",
        "iedb-peptide",
        "mcsa-native",
        "interpro-native",
    }
    if unknown:
        raise GroundingError(f"unknown provider(s): {', '.join(sorted(unknown))}")
    wanted = {
        protein_id
        for row in candidates
        if (protein_id := _clean_text(row.get("protein_id"))) is not None
    }
    residue_path = args.residue_frame.resolve()
    residue: dict[str, Any] = {}
    residue_meta: dict = {}
    profiles: dict[str, dict] = {}
    registry: dict[str, dict] = {}
    registry_path = (
        verified_fetch.artifact_paths["protein_registry"]
        if verified_fetch is not None
        else (args.protein_registry.resolve() if args.protein_registry else None)
    )
    registry_evidence_path = (
        _lexical_display_path(verified_fetch.artifact_paths["protein_registry"])
        if verified_fetch is not None
        else None
    )
    if "pdxk-public-site" in providers:
        from pdxk_public_site import PROTEIN, PROVIDER_SOURCE, public_candidate, public_reference

        if args.providers != "pdxk-public-site":
            raise GroundingError("public PDXK replay requires its dedicated provider")
        try:
            reference = public_reference()
            if _canonical_json(candidates) != _canonical_json([public_candidate(reference)]):
                raise ValueError("queue differs from the exact pinned PDXK feature proposal")
        except (ValueError, OSError) as exc:
            raise GroundingError(f"invalid public PDXK inputs: {exc}") from exc
        registry = {PROTEIN: {**reference, "fragment": False}}
        registry_path = REPO_ROOT / PROVIDER_SOURCE
        registry_evidence_path = PROVIDER_SOURCE

    if "protein-registry" in providers:
        residue, residue_meta = _load_sidecar(residue_path)
        if registry_path:
            if verified_fetch is not None:
                validated_registry = _semantic_registry_bytes(
                    verified_fetch.protein_registry_jsonl_bytes,
                    registry_path,
                )
            else:
                if not registry_path.is_file():
                    raise GroundingError(
                        f"explicit protein registry does not exist: {registry_path}"
                    )
                # The resolver's --protein-registry input is a fetched registry.
                validated_registry = _semantic_registry(registry_path, fetch_staging=True)
            registry = {
                protein_id: reference
                for protein_id, reference in validated_registry.items()
                if protein_id in wanted
            }
        if args.profiles.is_file():
            profiles = _load_profiles(args.profiles.resolve(), wanted)
    interpro_path = args.interpro_frame.resolve()
    interpro: dict[str, Any] = {}
    interpro_meta: dict = {}
    interpro_grouped_path = args.interpro_grouped_frame.resolve()
    interpro_grouped: dict[str, Any] = {}
    interpro_grouped_meta: dict = {}
    if "interpro" in providers:
        interpro, interpro_meta = _load_sidecar(interpro_path)
        if interpro_grouped_path.is_file():
            interpro_grouped, interpro_grouped_meta = _load_sidecar(interpro_grouped_path)
    membership_path = (
        verified_fetch.artifact_paths["membership_registry"]
        if verified_fetch is not None
        else (args.membership_registry.resolve() if args.membership_registry is not None else None)
    )
    membership_evidence_path = (
        _lexical_display_path(verified_fetch.artifact_paths["membership_registry"])
        if verified_fetch is not None
        else None
    )
    memberships: list[dict[str, Any]] = []
    if "uniprot-membership" in providers:
        if membership_path is None:
            raise GroundingError("provider uniprot-membership requires --membership-registry")
        if verified_fetch is not None:
            memberships = [
                row
                for row in _membership_rows_from_bytes(
                    verified_fetch.membership_registry_jsonl_bytes,
                    membership_path,
                )
                if row.get("protein_id") in wanted
            ]
        else:
            try:
                from uniprot_membership_snapshot import (
                    MembershipSnapshotError,
                    load_memberships,
                )

                memberships = [
                    row
                    for row in load_memberships(membership_path)
                    if row.get("protein_id") in wanted
                ]
            except MembershipSnapshotError as exc:
                raise GroundingError(f"invalid UniProt membership registry: {exc}") from exc
    pdxk_source_root = getattr(args, "pdxk_source_root", None)
    pdxk_receipt_root = getattr(args, "pdxk_receipt_root", None)
    if (pdxk_source_root is None) != (pdxk_receipt_root is None):
        raise GroundingError("--pdxk-source-root and --pdxk-receipt-root must be supplied together")
    if pdxk_source_root is not None:
        from pdxk_fetch_generation import CAPTURE_DIR, _capture_bundle

        try:
            pinned = _capture_bundle(CAPTURE_DIR)["fetch-receipt.json"]
        except (FetchReceiptError, ValueError, OSError) as exc:
            raise GroundingError(f"invalid PDXK UniProt generation capture: {exc}") from exc
        if (
            verified_fetch is None
            or verified_fetch.receipt_sha256 != pinned.sha256
            or not {"protein-registry", "sifts-mapping"}.issubset(providers)
        ):
            raise GroundingError(
                "PDXK replay requires its exact verified UniProt REST generation "
                "and protein-registry,sifts-mapping providers"
            )
    sifts_path = args.sifts_registry.resolve() if args.sifts_registry is not None else None
    sifts_mappings: dict[str, dict[str, Any]] = {}
    if "sifts-mapping" in providers:
        if sifts_path is None:
            raise GroundingError("provider sifts-mapping requires --sifts-registry")
        sifts_mappings = _load_sifts_mapping_registry(
            sifts_path,
            allow_offline_fixtures=args.allow_offline_sifts_fixtures,
            pdxk_source_root=pdxk_source_root,
            resolve_outputs=_resolve_outputs(args),
        )
    prints_manifest_path: Path | None = None
    prints_manifest: dict[str, Any] | None = None
    prints_release: PrintsRelease | None = None
    if "prints-snapshot" in providers:
        prints_manifest_path = args.prints_manifest.resolve()
        prints_api_path = args.prints_api.resolve()
        prints_kdat_path = args.prints_kdat.resolve()
        prints_hierarchy_path = args.prints_hierarchy.resolve()
        interpro_xml_path = args.interpro_xml.resolve()
        try:
            prints_manifest = verify_prints_manifest(
                prints_manifest_path,
                expected_manifest_id=EXPECTED_PRINTS_SNAPSHOT_ID,
                api_path=prints_api_path,
                kdat_path=prints_kdat_path,
                hierarchy_path=prints_hierarchy_path,
                interpro_xml_path=interpro_xml_path,
            )
            prints_release = parse_prints_kdat(prints_kdat_path, PRINTS_42_0_SHA256)
        except (PrintsSnapshotError, ValueError, OSError) as exc:
            raise GroundingError(f"invalid PRINTS snapshot provider: {exc}") from exc
    go_release: GoRelease | None = None
    go_obo = getattr(args, "go_obo", None)
    if "uniprot-membership" in providers and isinstance(go_obo, Path) and go_obo.is_file():
        # GO true-path inheritance (#1002) is attempted only with a local GO release
        # present; without it a GO record still needs an exact annotation.
        try:
            go_release = load_go_obo(go_obo.resolve())
        except GoTruePathError as exc:
            raise GroundingError(f"invalid GO release for true-path inheritance: {exc}") from exc
    if "iedb-peptide" in providers:
        from iedb_peptide_grounding import assert_source_unchanged

        try:
            assert_source_unchanged()
        except (OSError, ValueError) as exc:
            raise GroundingError(f"invalid IEDB peptide source: {exc}") from exc
    if "mcsa-native" in providers:
        from mcsa_native_grounding import assert_source_unchanged

        try:
            assert_source_unchanged()
        except (OSError, ValueError) as exc:
            raise GroundingError(f"invalid M-CSA native source: {exc}") from exc
    if "interpro-native" in providers:
        from interpro_native_grounding import assert_source_unchanged

        try:
            sources = {row.get("native_source") for row in candidates if _native_candidate(row)}
            for source in sources:
                assert_source_unchanged(source)
        except (OSError, ValueError, TypeError) as exc:
            raise GroundingError(f"invalid native InterPro source: {exc}") from exc
    return ProviderContext(
        providers=providers,
        residue_path=residue_path,
        residue=residue,
        residue_meta=residue_meta,
        interpro_path=interpro_path,
        interpro=interpro,
        interpro_meta=interpro_meta,
        interpro_grouped_path=interpro_grouped_path,
        interpro_grouped=interpro_grouped,
        interpro_grouped_meta=interpro_grouped_meta,
        profiles_path=args.profiles.resolve(),
        profiles=profiles,
        registry_path=registry_path,
        registry_evidence_path=registry_evidence_path,
        registry=registry,
        membership_path=membership_path,
        membership_evidence_path=membership_evidence_path,
        memberships=memberships,
        sifts_path=sifts_path,
        pdxk_source_root=pdxk_source_root,
        pdxk_receipt_root=pdxk_receipt_root,
        sifts_mappings=sifts_mappings,
        prints_manifest_path=prints_manifest_path,
        prints_manifest=prints_manifest,
        prints_release=prints_release,
        durable_membership_path=args.durable_membership_registry.resolve(),
        go_release=go_release,
    )


def _safe_record_path(value: Any, traits_root: Path) -> Path:
    raw = _clean_text(value)
    if not raw:
        raise GroundingError("missing:record_path")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
        if not candidate.exists() and not raw.startswith("data/traits/"):
            candidate = traits_root / raw
    candidate = candidate.resolve()
    root = traits_root.resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise GroundingError(f"invalid:record_path_outside_traits:{raw}") from exc
    if candidate.suffix not in {".yaml", ".yml"}:
        raise GroundingError(f"invalid:record_path_not_yaml:{raw}")
    if not candidate.is_file():
        raise GroundingError(f"missing:record:{raw}")
    return candidate


def _path_is_under(path: Path, root: Path) -> bool:
    resolved_path = path.resolve()
    resolved_root = root.resolve()
    try:
        resolved_path.relative_to(resolved_root)
    except ValueError:
        pass
    else:
        return True

    # APFS is commonly case-insensitive while pathlib's POSIX lexical comparison
    # remains case-sensitive.  Walk toward the nearest existing ancestor and use
    # filesystem identity so DATA/grounding cannot alias data/grounding unnoticed.
    candidate = resolved_path
    while True:
        try:
            if candidate.samefile(resolved_root):
                return True
        except OSError:
            pass
        parent = candidate.parent
        if parent == candidate:
            return False
        candidate = parent


def _physical_path_key(path: Path) -> tuple[Any, ...]:
    """Address an existing path or a not-yet-existing child by physical identity.

    Case-folding only the unresolved tail is conservative on case-sensitive filesystems
    and prevents two staging outputs from colliding on case-insensitive APFS.
    """

    candidate = path.resolve()
    unresolved_tail: list[str] = []
    while True:
        try:
            stat = candidate.stat()
        except OSError:
            parent = candidate.parent
            if parent == candidate:
                return ("unresolved", str(path.resolve()).casefold())
            unresolved_tail.append(unicodedata.normalize("NFC", candidate.name).casefold())
            candidate = parent
            continue
        return (
            "physical",
            stat.st_dev,
            stat.st_ino,
            tuple(reversed(unresolved_tail)),
        )


def _resolve_outputs(args: argparse.Namespace) -> dict[str, Path]:
    return {
        "--out": args.out,
        "--review": args.review,
        "--registry-out": args.registry_out,
        "--evidence-out": args.evidence_out,
    }


def _validate_resolve_output_paths(args: argparse.Namespace) -> None:
    """Keep staging ledgers disjoint from source inputs and protected durable data."""

    outputs = _resolve_outputs(args)
    output_keys = {name: _physical_path_key(path) for name, path in outputs.items()}
    if len(set(output_keys.values())) != len(output_keys):
        raise GroundingError("resolve staging outputs must be four distinct paths")

    protected_roots = {
        DEFAULT_TRAITS.resolve(),
        args.traits.resolve(),
        PROTECTED_GROUNDING_ROOT.resolve(),
    }
    if args.providers == "pdxk-public-site":
        from pdxk_public_site import PINS_DIR

        protected_roots.update((PINS_DIR, REPO_ROOT / "reports/uniprot-grounding/pdxk-site-canary"))
    protected_roots.update(
        path.resolve()
        for key in ("pdxk_source_root", "pdxk_receipt_root")
        if isinstance((path := getattr(args, key, None)), Path)
    )
    input_names = (
        "queue",
        "residue_frame",
        "interpro_frame",
        "interpro_grouped_frame",
        "profiles",
        "prints_manifest",
        "prints_api",
        "prints_kdat",
        "prints_hierarchy",
        "interpro_xml",
        "pfam_clans",
        "pfam_types",
        "panther_classifications",
        "protein_registry",
        "fetch_receipt",
        "fetch_request_plan",
        "selector_manifest",
        "membership_registry",
        "registry_blocked",
        "sifts_registry",
        "durable_membership_registry",
        "go_obo",
    )
    inputs = [
        value
        for name in input_names
        if isinstance((value := getattr(args, name, None)), Path)
    ]
    _protect_resolve_inputs(outputs, roots=protected_roots, inputs=inputs)


def _protect_resolve_inputs(
    outputs: dict[str, Path], *, roots: Collection[Path], inputs: Iterable[Path]
) -> None:
    protected_input_keys = {_physical_path_key(path) for path in inputs}
    for name, output in outputs.items():
        for root in roots:
            if _path_is_under(output, root):
                raise GroundingError(
                    f"{name} staging output must be outside protected trait/grounding data and source roots: "
                    f"{output}"
                )
        if _physical_path_key(output) in protected_input_keys:
            raise GroundingError(f"{name} staging output aliases a resolver input: {output}")


def _record_facts(path: Path, context: ProviderContext) -> tuple[dict, str, str]:
    cached = context.record_cache.get(path)
    if cached:
        return cached
    text = path.read_text(encoding="utf-8")
    try:
        record = yaml.safe_load(text)
    except (yaml.YAMLError, RecursionError) as exc:
        raise GroundingError(f"invalid:record_yaml:{path}:{exc}") from exc
    if not isinstance(record, dict):
        raise GroundingError(f"invalid:record_not_mapping:{path}")
    result = record, text, _text_digest(text)
    context.record_cache[path] = result
    return result


def _same_or_reason(supplied: Any, authoritative: Any, field_name: str, reasons: list[str]) -> Any:
    if supplied is not None and authoritative is not None and supplied != authoritative:
        reasons.append(f"mismatch:{field_name}")
    return authoritative if authoritative is not None else supplied


def _sequence_from_sources(
    candidate: dict[str, Any], protein_id: str, context: ProviderContext, reasons: list[str]
) -> tuple[str | None, list[dict[str, Any]], dict | None]:
    accession = _accession(protein_id)
    evidence: list[dict[str, Any]] = []
    registry_row = context.registry.get(protein_id)
    residue_row = context.residue.get(accession or "")
    sequence = _clean_text((registry_row or {}).get("sequence"))
    if sequence is None and isinstance(residue_row, dict):
        sequence = _clean_text(residue_row.get("seq") or residue_row.get("sequence"))
    if sequence is None:
        sequence = _clean_text(candidate.get("sequence"))
    if sequence:
        sequence = "".join(sequence.split()).upper()
        if not _SEQUENCE.fullmatch(sequence):
            reasons.append("invalid:sequence_alphabet")
    else:
        reasons.append("missing:sequence")
    if registry_row:
        projection = dict(registry_row)
        evidence.append(
            _provider_evidence(
                "pdxk_public_reference" if "pdxk-public-site" in context.providers else "source_protein_registry",
                context.registry_path or Path("."),
                protein_id,
                projection,
                {"source": "ProteinReference", "release": registry_row.get("uniprot_release")},
                stable_path=context.registry_evidence_path,
            )
        )
    if isinstance(residue_row, dict) and sequence:
        sidecar_sequence = _clean_text(residue_row.get("seq") or residue_row.get("sequence"))
        if sidecar_sequence and "".join(sidecar_sequence.split()).upper() != sequence:
            reasons.append("mismatch:registry_vs_residue_sequence")
        evidence.append(
            _provider_evidence(
                "residue_frame",
                context.residue_path,
                accession or "",
                {"sequence": "".join((sidecar_sequence or "").split()).upper()},
                context.residue_meta,
            )
        )
    elif not registry_row:
        reasons.append("missing:versioned_sequence_provider")
    return sequence, evidence, registry_row


def _build_protein_reference(
    candidate: dict[str, Any], protein_id: str, context: ProviderContext, reasons: list[str]
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    sequence, evidence, registry_row = _sequence_from_sources(
        candidate, protein_id, context, reasons
    )
    profile = context.profiles.get(protein_id)
    registry_meta = _metadata_projection(registry_row or {})
    profile_meta = _metadata_projection(profile or {})
    candidate_meta = _metadata_projection(candidate)
    if registry_row:
        authoritative = registry_meta
    else:
        # profiles.jsonl has no release header.  It is useful corroboration, but
        # assigning residue_frame's release to its independently fetched name/taxon
        # would manufacture provenance.  A candidate can become QUALIFIED only after
        # these facts come from a release-stamped ProteinReference/API provider.
        authoritative = profile_meta if profile else candidate_meta
        reasons.append("missing:versioned_metadata_provider")
    if profile:
        evidence.append(
            _provider_evidence(
                "profiles",
                context.profiles_path or Path("."),
                protein_id,
                profile_meta,
                {"source": "UniProtKB Swiss-Prot", "release": None},
            )
        )
    protein_label = _same_or_reason(
        candidate_meta["protein_label"], authoritative["protein_label"], "protein_label", reasons
    )
    taxon_id = _same_or_reason(
        candidate_meta["taxon_id"], authoritative["taxon_id"], "taxon_id", reasons
    )
    taxon_label = _same_or_reason(
        candidate_meta["taxon_label"], authoritative["taxon_label"], "taxon_label", reasons
    )
    sequence_length = len(sequence) if sequence else None
    supplied_length = candidate_meta["sequence_length"]
    if supplied_length is not None:
        try:
            supplied_length = int(supplied_length)
        except (TypeError, ValueError):
            reasons.append("invalid:sequence_length")
            supplied_length = None
    authoritative_length = authoritative["sequence_length"]
    if authoritative_length is not None:
        try:
            authoritative_length = int(authoritative_length)
        except (TypeError, ValueError):
            reasons.append("invalid:provider_sequence_length")
            authoritative_length = None
    _same_or_reason(supplied_length, sequence_length, "sequence_length", reasons)
    _same_or_reason(authoritative_length, sequence_length, "provider_sequence_length", reasons)
    reviewed = _same_or_reason(
        candidate_meta["reviewed"], authoritative["reviewed"], "reviewed", reasons
    )
    actual_sha = hashlib.sha256((sequence or "").encode("ascii")).hexdigest() if sequence else None
    supplied_sha = _normalise_sha(candidate.get("sequence_sha256"))
    if supplied_sha and not _SHA256.fullmatch(supplied_sha):
        reasons.append("invalid:sequence_sha256")
    _same_or_reason(supplied_sha, actual_sha, "sequence_sha256", reasons)
    registry_sha = _normalise_sha((registry_row or {}).get("sequence_sha256"))
    _same_or_reason(registry_sha, actual_sha, "registry_sequence_sha256", reasons)
    uniprot_release = _clean_text(
        (registry_row or {}).get("uniprot_release")
        or context.residue_meta.get("release")
        or candidate.get("uniprot_release")
        or candidate.get("sequence_release")
    )
    supplied_release = _clean_text(
        candidate.get("uniprot_release") or candidate.get("sequence_release")
    )
    _same_or_reason(supplied_release, uniprot_release, "uniprot_release", reasons)
    if not uniprot_release:
        reasons.append("missing:uniprot_release")
    sequence_version = (registry_row or {}).get(
        "sequence_version", candidate.get("sequence_version")
    )
    if sequence_version is not None:
        try:
            sequence_version = int(sequence_version)
            if sequence_version < 1:
                raise ValueError
        except (TypeError, ValueError):
            reasons.append("invalid:sequence_version")
            sequence_version = None
    required = {
        "protein_label": protein_label,
        "taxon_id": taxon_id,
        "taxon_label": taxon_label,
        "sequence": sequence,
        "sequence_length": sequence_length,
        "sequence_sha256": actual_sha,
        "reviewed": reviewed,
        "uniprot_release": uniprot_release,
    }
    for key, value in required.items():
        if value is None or value == "":
            reasons.append(f"missing:{key}")
    if taxon_id and not _TAXON.fullmatch(str(taxon_id)):
        reasons.append("invalid:taxon_id")
    if not isinstance(reviewed, bool):
        reasons.append("invalid:reviewed")
    if any(reason.startswith(("missing:", "invalid:", "mismatch:")) for reason in reasons):
        return None, evidence
    match = _UNIPROT.fullmatch(protein_id)
    reference: dict[str, Any] = {
        "protein_id": protein_id,
        "protein_label": protein_label,
        "taxon_id": taxon_id,
        "taxon_label": taxon_label,
        "sequence": sequence,
        "sequence_length": sequence_length,
        "sequence_sha256": actual_sha,
        "reviewed": reviewed,
        "uniprot_release": uniprot_release,
    }
    if match and match.group(2):
        reference["isoform"] = int(match.group(2))
    if sequence_version is not None:
        reference["sequence_version"] = sequence_version
    return reference, evidence


def _staged_reference(registry_row: dict[str, Any]) -> dict[str, Any]:
    """A fetched registry row as the staged ProteinReference it resolves to.

    Fragment status is a qualification input carried on the resolved row
    (``uniprot_fragment``), not copied into staged or durable ProteinReference rows,
    so durable rows written before #1081 still merge with new ones.
    """

    return {key: value for key, value in registry_row.items() if key != "fragment"}


def _registry_fragment_status(context: ProviderContext, protein_id: str | None) -> bool | None:
    """UniProt fragment status from the release-pinned registry row, or None if unrecorded.

    Registries fetched before #1081 carry no ``fragment`` field; that is unknown, not
    complete.  The registry validator has already rejected any non-boolean value.
    """

    value = (context.registry.get(protein_id) or {}).get("fragment") if protein_id else None
    return value if isinstance(value, bool) else None


def _whole_protein_allowed(record: dict[str, Any]) -> bool:
    """Mirror the semantic validator's explicit whole-protein category boundary."""

    return record.get("trait_axis") in {"FUNCTION", "EVOLUTION"} or record.get(
        "trait_category"
    ) in {"SEQ_FAMILY", "SEQ_HOMOLOGOUS_SUPERFAMILY"}


def _compress_positions(positions: list[int]) -> list[dict[str, int]]:
    """Return the canonical interval projection without altering residue positions."""

    intervals: list[dict[str, int]] = []
    for position in positions:
        if intervals and position == intervals[-1]["end"] + 1:
            intervals[-1]["end"] = position
        else:
            intervals.append({"start": position, "end": position})
    return intervals


def _sifts_provider_release(mapping: dict[str, Any]) -> str | None:
    entry_date = _clean_text(mapping.get("sifts_entry_date"))
    release = _clean_text(mapping.get("sifts_uniprot_release"))
    if not entry_date or not release:
        return None
    return f"SIFTS {entry_date}; UniProt {release}"


def _sifts_mapping_family(mapping: dict[str, Any]) -> str | None:
    mapping_id = _clean_text(mapping.get("mapping_id")) or ""
    if mapping_id.startswith("metalpdb-sifts-mapping:"):
        return "metalpdb"
    if mapping_id.startswith("ecod-sifts:"):
        return "ecod"
    if mapping_id.startswith("biolip-sifts:") or mapping.get(
        "kind"
    ) == "BIOLIP_SIFTS_MAPPING_REGISTRY_ROW":
        return "biolip"
    if mapping.get("ecod_domain_id"):
        return "ecod"
    return None


def _load_sifts_mapping_registry(
    path: Path,
    *,
    allow_offline_fixtures: bool = False,
    pdxk_source_root: Path | None = None,
    resolve_outputs: dict[str, Path] | None = None,
) -> dict[str, dict[str, Any]]:
    try:
        first_row: dict[str, Any] | None = None
        with path.open(encoding="utf-8") as handle:
            for line_number, raw in enumerate(handle, 1):
                if not raw.strip():
                    continue
                try:
                    value = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise GroundingError(
                        f"invalid SIFTS mapping registry: {path}:{line_number}: "
                        f"invalid mapping JSON: {exc}"
                    ) from exc
                if not isinstance(value, dict):
                    raise GroundingError(
                        f"invalid SIFTS mapping registry: {path}:{line_number}: "
                        "mapping row is not an object"
                    )
                first_row = value
                break
    except OSError as exc:
        raise GroundingError(f"invalid SIFTS mapping registry: {exc}") from exc

    if first_row is None:
        return {}

    family = _sifts_mapping_family(first_row)
    if family == "ecod":
        try:
            from build_ecod_sifts_candidates import (
                EcodSiftsError,
                load_mapping_registry,
            )

            return load_mapping_registry(
                path,
                allow_offline_fixtures=allow_offline_fixtures,
            )
        except (EcodSiftsError, OSError) as exc:
            raise GroundingError(f"invalid SIFTS mapping registry: {exc}") from exc
    if family == "biolip":
        try:
            from fetch_biolip_sifts_uniprot_references import (
                RegistryBuildError as BioLipSiftsError,
                load_mapping_registry,
            )

            return load_mapping_registry(path)
        except (BioLipSiftsError, OSError) as exc:
            raise GroundingError(f"invalid SIFTS mapping registry: {exc}") from exc
    if family == "metalpdb":
        from pdxk_sifts import load_mapping_registry, located_source_root

        try:
            if pdxk_source_root is None and resolve_outputs is not None:
                locator = path.with_name("inputs.json")
                pdxk_source_root = located_source_root(locator)
                _protect_resolve_inputs(
                    resolve_outputs, roots=(pdxk_source_root,), inputs=(locator,)
                )
            return load_mapping_registry(path, source_root=pdxk_source_root)
        except GroundingError:
            raise
        except (ValueError, OSError) as exc:
            raise GroundingError(f"invalid SIFTS mapping registry: {exc}") from exc
    raise GroundingError(
        f"invalid SIFTS mapping registry: {path}: unsupported mapping row type"
    )


def _sifts_mapping_entry_sha256(mapping: dict[str, Any]) -> str:
    family = _sifts_mapping_family(mapping)
    if family in {"ecod", "metalpdb"}:
        from build_ecod_sifts_candidates import mapping_entry_sha256

        return mapping_entry_sha256(mapping)
    if family == "biolip":
        from fetch_biolip_sifts_uniprot_references import mapping_entry_sha256

        return mapping_entry_sha256(mapping)
    raise GroundingError("unsupported SIFTS mapping row type")


def _sifts_expected_mapping_id(mapping: dict[str, Any], entry_sha: str) -> str | None:
    family = _sifts_mapping_family(mapping)
    if family == "metalpdb":
        return f"metalpdb-sifts-mapping:{entry_sha}"
    if family == "ecod":
        return f"ecod-sifts:{entry_sha}"
    if family == "biolip":
        return _clean_text(mapping.get("mapping_id"))
    return None


def _sifts_expected_chain(mapping: dict[str, Any]) -> str | None:
    if _sifts_mapping_family(mapping) == "ecod":
        return _clean_text(mapping.get("ecod_chain"))
    return _clean_text(mapping.get("chain_id"))


def _sifts_evidence_source(mapping: dict[str, Any]) -> str:
    if _sifts_mapping_family(mapping) == "metalpdb":
        return "MetalPDB"
    if _sifts_mapping_family(mapping) == "biolip":
        return "BioLiP via PDBe SIFTS"
    return "ECOD via PDBe SIFTS"


def _sifts_authoritative_source_release(mapping: dict[str, Any]) -> str | None:
    if _sifts_mapping_family(mapping) == "metalpdb":
        from pdxk_metalpdb import site_capture_id

        site = mapping["metalpdb_site"]
        capture_id = site_capture_id(site.get("artifact", {}).get("sha256"))
        return capture_id if site.get("capture_id") == capture_id else None
    if _sifts_mapping_family(mapping) == "ecod":
        return _clean_text(mapping.get("ecod_release"))
    return None


def _go_true_path_failure(
    mapping_method: str | None,
    source_trait_id: str,
    trait_id: str,
    inheritance: object,
    context: ProviderContext,
) -> str | None:
    """Why a UniProt fact on another term may not ground this record, or None (#1002)."""

    if not (
        mapping_method == "SOURCE_ANNOTATION"
        and source_trait_id.startswith("GO:")
        and trait_id.startswith("GO:")
    ):
        return "mismatch:membership_requires_exact_trait_id"
    if context.go_release is None:
        return "missing:go_release_for_true_path"
    if not (
        isinstance(inheritance, list)
        and len(inheritance) >= 2
        and inheritance[0] == source_trait_id
        and inheritance[-1] == trait_id
    ):
        return "mismatch:source_trait_id_without_inheritance_path"
    try:
        context.go_release.edge_rows([str(term) for term in inheritance])
    except GoTruePathError:
        return "invalid:go_true_path_edge"
    return None


def _apply_go_true_path(
    row: dict[str, Any], reference: dict[str, Any] | None, context: ProviderContext
) -> None:
    """Ground a GO record on a descendant's qualifying UniProt annotation (#1002).

    Only when the record's own term has no exact, evidence-qualifying fact. Among the
    protein's qualifying GO facts whose term reaches the record's term by ``is_a`` or
    ``part_of`` in the local GO release, the strongest evidence wins (direct experimental
    before mutant phenotype or expression, then curator, then the Swiss-Prot EC rule;
    #1050), then the shortest path, then the lowest GO ID.
    The rewritten candidate still passes every exact-fact, receipt and review check.
    """

    trait_id = _clean_text(row.get("trait_id")) or ""
    source_trait_id = _clean_text(row.get("source_trait_id")) or trait_id
    if (
        row.get("mapping_method") != "SOURCE_ANNOTATION"
        or not trait_id.startswith("GO:")
        or source_trait_id != trait_id
        or row.get("inheritance_path")
        or context.go_release is None
        or reference is None
    ):
        return
    from uniprot_membership_snapshot import fact_evidence_failure, fact_evidence_rank

    protein_id = _clean_text(row.get("protein_id"))
    facts = [
        fact
        for fact in context.memberships
        if fact.get("protein_id") == protein_id
        and fact.get("database") == "GO"
        and fact.get("uniprot_release") == reference.get("uniprot_release")
        and fact.get("sequence_sha256") == reference.get("sequence_sha256")
        and fact_evidence_failure(fact) is None
    ]
    if any(fact.get("source_trait_id") == trait_id for fact in facts):
        return
    options: list[tuple[int, int, str, list[str]]] = []
    for fact in facts:
        descendant = str(fact.get("source_trait_id"))
        path = context.go_release.path(descendant, trait_id)
        if path:
            options.append((fact_evidence_rank(fact), len(path), descendant, path))
    if not options:
        return
    _, _, descendant, path = min(options)
    row["source_trait_id"] = descendant
    row["inheritance_path"] = path


def _verified_pdxk_projection(
    mapping: dict, proposal: dict, reference: dict, source_root: Path
) -> dict:
    """Rebuild the qualified reference-site projection from the live-release ProteinReference."""
    from pdxk_verified_receipt import build_verified_receipt, expected_evidence

    receipt, current = build_verified_receipt(source_root, reference)
    # The staging anchor and the fetched reference may be from different releases.
    # Require all source facts and mapped residue identities to agree.
    anchor_keys = {"protein_reference_release", "mapping_id"}
    if {k: v for k, v in current.items() if k not in anchor_keys} != {
        k: v for k, v in mapping.items() if k not in anchor_keys
    }:
        raise ValueError("verified source-site mapping differs from the staged proposal")
    qualified = expected_evidence(receipt, current)
    binding = {"provider_source", "provider_entry_sha256", "evidence_id"}
    if {k: v for k, v in qualified.items() if k not in binding} != {
        k: v for k, v in proposal.items() if k not in binding
    }:
        raise ValueError("verified source-site occurrence differs from the staged proposal")
    return qualified


def _native_provider_kind(row: dict[str, Any]) -> str | None:
    """Route shared mapping methods only to the provider for this trait (#825)."""
    namespace = str(row.get("trait_id") or "").partition(":")[0]
    if row.get("mapping_method") == "PATTERN_MATCH" and namespace == "IEDB":
        return "iedb_peptide"
    if row.get("mapping_method") == "SOURCE_NATIVE_COORDINATES" and namespace in {"MCSA", "M-CSA"}:
        return "mcsa_native"
    return None


def _resolve_occurrence(
    candidate: dict[str, Any],
    record: dict,
    protein_id: str,
    reference: dict[str, Any] | None,
    context: ProviderContext,
    reasons: list[str],
) -> tuple[
    dict[str, Any] | None,
    dict[str, Any] | None,
    list[dict[str, Any]],
    list[dict[str, int]],
]:
    evidence: list[dict[str, Any]] = []
    trait_id = _clean_text(record.get("identifier"))
    source_trait_id = _clean_text(candidate.get("source_trait_id")) or trait_id
    mapping_method = _clean_text(candidate.get("mapping_method"))
    evidence_source = _clean_text(candidate.get("evidence_source"))
    source_release = _clean_text(candidate.get("source_release"))
    axis = _clean_text(record.get("trait_axis"))
    category = _clean_text(record.get("trait_category"))
    scope = _clean_text(candidate.get("scope"))
    if not scope:
        scope = "WHOLE_PROTEIN" if axis in {"FUNCTION", "EVOLUTION"} else "LOCALIZED"
    if scope not in {"LOCALIZED", "WHOLE_PROTEIN"}:
        reasons.append("invalid:scope")
    if scope == "WHOLE_PROTEIN" and not _whole_protein_allowed(record):
        reasons.append(f"invalid:whole_protein_scope_for_{category or axis}")
    if not mapping_method:
        reasons.append("missing:mapping_method")
    inheritance = candidate.get("inheritance_path")
    if source_trait_id != trait_id:
        valid_path = (
            isinstance(inheritance, list)
            and len(inheritance) >= 2
            and inheritance[0] == source_trait_id
            and inheritance[-1] == trait_id
        )
        if not valid_path:
            reasons.append("mismatch:source_trait_id_without_inheritance_path")
        elif any(
            not isinstance(value, str) or not _CURIE.fullmatch(value) for value in inheritance
        ) or len(inheritance) != len(set(inheritance)):
            reasons.append("invalid:inheritance_path")
    intervals, interval_reasons = _normalise_intervals(candidate.get("intervals"))
    positions, position_reasons = _normalise_positions(candidate.get("residue_positions"))
    reasons.extend(interval_reasons)
    reasons.extend(position_reasons)
    if mapping_method == "INTERPRO_EXACT_MATCH":
        # Compatibility for draft ledgers written before the schema enum settled.
        mapping_method = "INTERPRO_MATCH"
    membership: dict[str, Any] | None = None
    preserved_occurrence: dict[str, Any] | None = None
    preserved_grounding_evidence: dict[str, Any] | None = None
    interpro_location_id = ""
    if "pdxk-public-site" in context.providers:
        from pdxk_public_site import public_candidate, public_evidence, PROVIDER_SOURCE

        if reference is None:
            reasons.append("missing:public_pdxk_native_reference")
            return None, None, [], intervals
        public = public_candidate(reference)
        occurrence = {**public["trait_occurrence"], "qualification_status": "QUALIFIED"}
        native = public_evidence(reference)
        proof = _provider_evidence(
            "pdxk_public_site",
            REPO_ROOT / PROVIDER_SOURCE,
            native["evidence_id"],
            native,
            {"source": native["evidence_source"], "release": native["source_release"]},
            trait_id=trait_id,
            stable_path=PROVIDER_SOURCE,
        )
        return occurrence, native, [proof], public["intervals"]
    if mapping_method == "INTERPRO_MATCH":
        if "interpro" not in context.providers:
            reasons.append("missing:interpro_provider")
        accession = _accession(protein_id) or ""
        matches = context.interpro.get(accession)
        raw_source_intervals = matches.get(source_trait_id) if isinstance(matches, dict) else None
        source_intervals, source_interval_reasons = _normalise_intervals(raw_source_intervals)
        reasons.extend(source_interval_reasons)
        interpro_location_id = _clean_text(candidate.get("interpro_location_id")) or ""
        if accession not in context.interpro:
            # The crawler stores a protein without matches as {}; a missing key means
            # the frame never reached this protein, which is not evidence of no match
            # (#1070). The row still fails closed, under a reason that says so.
            reasons.append("missing:interpro_frame_entry")
        elif not isinstance(matches, dict):
            reasons.append("invalid:interpro_frame_entry")
        elif raw_source_intervals is None:
            reasons.append("missing:exact_interpro_match")
        else:
            if not interpro_location_id and intervals and intervals != source_intervals:
                reasons.append("mismatch:interpro_intervals")
            if not interpro_location_id:
                intervals = source_intervals
            evidence.append(
                _provider_evidence(
                    "interpro_frame",
                    context.interpro_path or Path("."),
                    accession,
                    source_intervals,
                    context.interpro_meta,
                    trait_id=source_trait_id,
                )
            )
        provider_release = _clean_text(context.interpro_meta.get("release"))
        if interpro_location_id:
            grouped_matches = context.interpro_grouped.get(accession)
            raw_groups = (
                grouped_matches.get(source_trait_id)
                if isinstance(grouped_matches, dict)
                else None
            )
            grouped_by_id: dict[str, list[dict[str, int]]] = {}
            if raw_groups is None:
                reasons.append("missing:interpro_grouped_location")
            else:
                grouped_by_id, grouped_reasons = _normalise_interpro_location_groups(
                    raw_groups,
                    protein_id,
                    source_trait_id,
                )
                reasons.extend(grouped_reasons)
            grouped_intervals = grouped_by_id.get(interpro_location_id)
            if grouped_intervals is None:
                reasons.append("missing:exact_interpro_grouped_location")
            else:
                if intervals and intervals != grouped_intervals:
                    reasons.append("mismatch:interpro_grouped_intervals")
                intervals = grouped_intervals
                evidence.append(
                    _provider_evidence(
                        "interpro_grouped_location",
                        context.interpro_grouped_path or Path("."),
                        interpro_location_id,
                        grouped_intervals,
                        context.interpro_grouped_meta,
                        trait_id=source_trait_id,
                    )
                )
            grouped_release = _clean_text(context.interpro_grouped_meta.get("release"))
            if provider_release and grouped_release and provider_release != grouped_release:
                reasons.append("mismatch:interpro_grouped_release")
        if source_release and provider_release and source_release != provider_release:
            reasons.append("mismatch:source_release")
        source_release = provider_release or source_release
        if evidence_source and evidence_source.lower() != "interpro":
            reasons.append("mismatch:evidence_source")
        evidence_source = "InterPro"
    elif mapping_method in _UNIPROT_FACT_METHODS:
        from uniprot_membership_snapshot import expected_mapping_method

        if mapping_method != expected_mapping_method(str(source_trait_id or "")):
            reasons.append("mismatch:uniprot_fact_mapping_method")
        if scope != "WHOLE_PROTEIN":
            reasons.append("invalid:membership_requires_whole_protein")
        if not _whole_protein_allowed(record):
            reasons.append("invalid:whole_protein_membership_not_permitted")
        if source_trait_id != trait_id:
            go_reason = _go_true_path_failure(
                mapping_method, str(source_trait_id or ""), str(trait_id or ""), inheritance, context
            )
            if go_reason:
                reasons.append(go_reason)
        if "uniprot-membership" not in context.providers:
            reasons.append("missing:uniprot_membership_provider")
        if reference is None:
            reasons.append("missing:protein_reference_for_membership")
        elif "uniprot-membership" in context.providers:
            try:
                from uniprot_membership_snapshot import (
                    MembershipSnapshotError,
                    find_exact_membership,
                    membership_entry_sha256,
                )

                membership = find_exact_membership(
                    context.memberships,
                    protein_id=protein_id,
                    source_trait_id=str(source_trait_id or ""),
                    uniprot_release=reference["uniprot_release"],
                    sequence_sha256=reference["sequence_sha256"],
                )
            except MembershipSnapshotError as exc:
                reasons.append(f"ambiguous:uniprot_membership:{exc}")
            if membership is None:
                reasons.append("missing:exact_uniprot_membership")
            else:
                from uniprot_membership_snapshot import fact_evidence_failure

                evidence_failure = fact_evidence_failure(membership)
                if evidence_failure:
                    # Captured, exact, and still only candidate evidence (#974).
                    reasons.append(f"unqualifiable:uniprot_evidence:{evidence_failure}")
                provider_release = membership["uniprot_release"]
                # The producer's source_release may describe the earlier discovery
                # search.  The exact-accession snapshot is self-contained and bound to
                # the selected ProteinReference release/checksum, so it replaces (and
                # must not be vetoed by) that discovery metadata.
                source_release = provider_release
                if evidence_source and evidence_source != "UniProtKB":
                    reasons.append("mismatch:evidence_source")
                evidence_source = "UniProtKB"
                membership_evidence = _provider_evidence(
                    "uniprot_membership",
                    context.membership_path or Path("."),
                    membership["membership_id"],
                    membership,
                    {"source": "UniProtKB", "release": provider_release},
                    trait_id=source_trait_id,
                    stable_path=context.membership_evidence_path,
                )
                membership_evidence["entry_sha256"] = membership_entry_sha256(membership)
                evidence.append(membership_evidence)
    elif _native_provider_kind(candidate) == "iedb_peptide":
        if "iedb-peptide" not in context.providers:
            reasons.append("missing:iedb_peptide_provider")
        if reference is None:
            reasons.append("missing:protein_reference_for_iedb")
        if scope != "LOCALIZED" or source_trait_id != trait_id:
            reasons.append("mismatch:iedb_requires_exact_localized_trait")
        if positions or any(candidate.get(key) is not None for key in (
            "inheritance_path", "expected_residues", "mapping_completeness",
            "source_residue_count", "mapped_residue_count", "structure_id", "chain_id",
        )):
            reasons.append("invalid:iedb_additional_coordinate_claims")
        if reference is not None and "iedb-peptide" in context.providers:
            from iedb_peptide_grounding import (
                PROVIDER_KIND, SOURCE, SOURCE_PATH, SOURCE_RELEASE,
                resolve_occurrence, source_path,
            )

            try:
                path = candidate["record_path"]
                fact, exact_occurrence, exact_evidence = resolve_occurrence(record, reference, path)
                if intervals and intervals != exact_occurrence["intervals"]:
                    reasons.append("mismatch:iedb_peptide_intervals")
                if evidence_source and evidence_source != SOURCE:
                    reasons.append("mismatch:iedb_evidence_source")
                if source_release and source_release != SOURCE_RELEASE:
                    reasons.append("mismatch:iedb_source_release")
                source_evidence = _provider_evidence(
                    PROVIDER_KIND, source_path(), fact["fact_sha256"], fact,
                    {"source": SOURCE, "release": SOURCE_RELEASE},
                    trait_id=trait_id, stable_path=SOURCE_PATH,
                )
                source_evidence["entry_sha256"] = fact["fact_sha256"]
                evidence.append(source_evidence)
                intervals = exact_occurrence["intervals"]
                evidence_source, source_release = SOURCE, SOURCE_RELEASE
                preserved_occurrence = {
                    **exact_occurrence, "qualification_status": "QUALIFIED",
                    "source_evidence_id": exact_evidence["evidence_id"],
                }
                preserved_grounding_evidence = exact_evidence
            except (OSError, ValueError, KeyError, TypeError) as exc:
                reasons.append(f"invalid:iedb_source_replay:{exc}")
    elif _native_provider_kind(candidate) == "mcsa_native":
        if "mcsa-native" not in context.providers:
            reasons.append("missing:mcsa_native_provider")
        if reference is None:
            reasons.append("missing:protein_reference_for_mcsa")
        if scope != "LOCALIZED" or source_trait_id != trait_id:
            reasons.append("mismatch:mcsa_requires_exact_localized_trait")
        if intervals or any(candidate.get(key) is not None for key in (
            "inheritance_path", "mapping_completeness", "source_residue_count",
            "mapped_residue_count", "structure_id", "chain_id",
        )):
            reasons.append("invalid:mcsa_additional_coordinate_claims")
        if reference is not None and "mcsa-native" in context.providers:
            from mcsa_native_grounding import (
                PROVIDER_KIND, SOURCE, SOURCE_PATH, SOURCE_RELEASE,
                resolve_occurrence, source_path,
            )

            try:
                path = candidate["record_path"]
                fact, exact_occurrence, exact_evidence = resolve_occurrence(record, reference, path)
                if positions and positions != exact_occurrence["residue_positions"]:
                    reasons.append("mismatch:mcsa_native_residues")
                if (candidate.get("expected_residues") is not None
                        and candidate["expected_residues"] != exact_occurrence["expected_residues"]):
                    reasons.append("mismatch:mcsa_expected_residues")
                if evidence_source and evidence_source != SOURCE:
                    reasons.append("mismatch:mcsa_evidence_source")
                if source_release and source_release != SOURCE_RELEASE:
                    reasons.append("mismatch:mcsa_source_release")
                source_evidence = _provider_evidence(
                    PROVIDER_KIND, source_path(), fact["fact_sha256"], fact,
                    {"source": SOURCE, "release": SOURCE_RELEASE},
                    trait_id=trait_id, stable_path=SOURCE_PATH,
                )
                source_evidence["entry_sha256"] = fact["fact_sha256"]
                evidence.append(source_evidence)
                positions = exact_occurrence["residue_positions"]
                evidence_source, source_release = SOURCE, SOURCE_RELEASE
                preserved_occurrence = {
                    **exact_occurrence, "qualification_status": "QUALIFIED",
                    "source_evidence_id": exact_evidence["evidence_id"],
                }
                preserved_grounding_evidence = exact_evidence
            except (OSError, ValueError, KeyError, TypeError) as exc:
                reasons.append(f"invalid:mcsa_source_replay:{exc}")
    elif mapping_method == "SIFTS_RESIDUE_MAPPING":
        branch_reason_count = len(reasons)
        if "sifts-mapping" not in context.providers:
            reasons.append("missing:sifts_mapping_provider")
        if reference is None:
            reasons.append("missing:protein_reference_for_sifts")
        registry_reference = context.registry.get(protein_id)
        if registry_reference is None:
            reasons.append("missing:exact_protein_reference_for_sifts")
        elif reference is not None and _staged_reference(registry_reference) != reference:
            reasons.append("mismatch:exact_protein_reference_for_sifts")
        mapping_id = _clean_text(candidate.get("sifts_mapping_id"))
        if not mapping_id:
            reasons.append("missing:sifts_mapping_id")
        mapping = context.sifts_mappings.get(mapping_id or "")
        if mapping is None:
            reasons.append("missing:exact_sifts_mapping")
        else:
            entry_sha = _sifts_mapping_entry_sha256(mapping)
            expected_mapping_id = _sifts_expected_mapping_id(mapping, entry_sha)
            if (
                mapping_id != expected_mapping_id
                or mapping.get("mapping_id") != expected_mapping_id
            ):
                reasons.append("mismatch:sifts_mapping_content_address")
            expected_pairs = {
                "trait_id": trait_id,
                "protein_id": protein_id,
                "sequence_sha256": (reference or {}).get("sequence_sha256"),
                "uniprot_release": (reference or {}).get("uniprot_release"),
            }
            for field_name, expected_value in expected_pairs.items():
                if mapping.get(field_name) != expected_value:
                    reasons.append(f"mismatch:sifts_mapping_{field_name}")
            if mapping.get("sifts_uniprot_release") != (reference or {}).get("uniprot_release"):
                reasons.append("mismatch:sifts_mapping_release")
            structure_id = _clean_text(mapping.get("structure_id"))
            chain_id = _clean_text(mapping.get("chain_id"))
            if not structure_id or not structure_id.upper().startswith("PDB:"):
                reasons.append("invalid:sifts_structure_id")
            if not chain_id:
                reasons.append("missing:sifts_chain_id")
            elif chain_id != _sifts_expected_chain(mapping):
                reasons.append("mismatch:sifts_mapping_chain")
            mapped_residues = mapping.get("mapped_residues")
            mapped_by_position: dict[int, str] = {}
            if not isinstance(mapped_residues, list) or not mapped_residues:
                reasons.append("invalid:sifts_mapped_residues")
                mapped_residues = []
            sequence = str((reference or {}).get("sequence") or "")
            for number, mapped in enumerate(mapped_residues, 1):
                if not isinstance(mapped, dict):
                    reasons.append(f"invalid:sifts_mapped_residue_{number}")
                    continue
                position = mapped.get("uniprot_position")
                amino_acid = mapped.get("uniprot_amino_acid")
                pdb_amino_acid = mapped.get("pdb_amino_acid")
                pdbe_position = mapped.get("pdbe_sequence_position")
                author_number = mapped.get("author_residue_number")
                insertion_code = mapped.get("author_insertion_code")
                if (author_number is None) != (insertion_code is None):
                    reasons.append(f"invalid:sifts_author_position_{number}")
                    continue
                if author_number is not None and (
                    isinstance(author_number, bool)
                    or not isinstance(author_number, int)
                    or not isinstance(insertion_code, str)
                ):
                    reasons.append(f"invalid:sifts_author_position_{number}")
                    continue
                if (
                    isinstance(position, bool)
                    or not isinstance(position, int)
                    or position < 1
                    or position > len(sequence)
                ):
                    reasons.append(f"invalid:sifts_uniprot_position_{number}")
                    continue
                if position in mapped_by_position:
                    reasons.append("ambiguous:sifts_duplicate_uniprot_position")
                    continue
                if (
                    not isinstance(amino_acid, str)
                    or len(amino_acid) != 1
                    or amino_acid != sequence[position - 1]
                ):
                    reasons.append(f"mismatch:sifts_uniprot_residue_{number}")
                    continue
                if pdb_amino_acid != amino_acid:
                    reasons.append(f"mismatch:sifts_pdb_residue_{number}")
                    continue
                if (
                    isinstance(pdbe_position, bool)
                    or not isinstance(pdbe_position, int)
                    or pdbe_position < 1
                ):
                    reasons.append(f"invalid:sifts_pdbe_position_{number}")
                    continue
                if mapped.get("chain_id") != chain_id:
                    reasons.append(f"mismatch:sifts_residue_chain_{number}")
                    continue
                mapped_by_position[position] = amino_acid
            mapped_positions = sorted(mapped_by_position)
            mapped_expected = "".join(mapped_by_position[position] for position in mapped_positions)
            mapped_intervals = _compress_positions(mapped_positions)
            provider_release = _sifts_provider_release(mapping)
            if provider_release is None:
                reasons.append("missing:sifts_provider_release")
            authoritative_source_release = _sifts_authoritative_source_release(mapping)
            if not authoritative_source_release:
                reasons.append("missing:sifts_source_release")
            sifts_evidence_source = _sifts_evidence_source(mapping)
            expected_occurrence: dict[str, Any] = {
                "trait_id": trait_id,
                "protein_id": protein_id,
                "scope": "LOCALIZED",
                "coordinate_frame": (
                    "UNIPROT_ISOFORM"
                    if _UNIPROT.fullmatch(protein_id).group(2)
                    else "UNIPROT_CANONICAL"
                ),
                "residue_positions": mapped_positions,
                "expected_residues": mapped_expected,
                "source_trait_id": trait_id,
                "mapping_method": "SIFTS_RESIDUE_MAPPING",
                "evidence_source": sifts_evidence_source,
                "source_release": authoritative_source_release,
                "sequence_sha256": (reference or {}).get("sequence_sha256"),
                "structure_id": structure_id,
                "chain_id": chain_id,
                "mapping_completeness": "COMPLETE",
                "source_residue_count": len(mapped_residues),
                "mapped_residue_count": len(mapped_residues),
                "qualification_status": "QUALIFIED",
            }
            flat_projection = {
                "scope": expected_occurrence["scope"],
                "coordinate_frame": expected_occurrence["coordinate_frame"],
                "intervals": mapped_intervals,
                "residue_positions": mapped_positions,
                "expected_residues": mapped_expected,
                "source_trait_id": expected_occurrence["source_trait_id"],
                "evidence_source": expected_occurrence["evidence_source"],
                "source_release": expected_occurrence["source_release"],
                "mapping_completeness": expected_occurrence["mapping_completeness"],
                "source_residue_count": expected_occurrence["source_residue_count"],
                "mapped_residue_count": expected_occurrence["mapped_residue_count"],
                "structure_id": structure_id,
                "chain_id": chain_id,
            }
            if _sifts_mapping_family(mapping) == "metalpdb":
                flat_projection["metalpdb_site_id"] = mapping["metalpdb_site"]["site_id"]
            for field_name, expected_value in flat_projection.items():
                if candidate.get(field_name) != expected_value:
                    reasons.append(f"mismatch:sifts_candidate_{field_name}")
            if candidate.get("evidence_tier") != "B":
                reasons.append("mismatch:sifts_candidate_evidence_tier")
            if candidate.get("sifts_release") != provider_release:
                reasons.append("mismatch:sifts_candidate_provider_release")
            producer_path = _display_path(context.sifts_path or Path("."))
            verified_pdxk = (
                _sifts_mapping_family(mapping) == "metalpdb"
                and context.pdxk_source_root is not None
            )
            if verified_pdxk:
                # The sealed proposal binds its historical mapping locator. The
                # independently replayed, qualified evidence uses a portable receipt.
                from pdxk_fetch_generation import STAGE_PATH

                producer_path = (STAGE_PATH / "mapping.jsonl").as_posix()
            expected_candidate_provider_evidence = [
                {
                    "kind": "sifts_mapping",
                    "path": producer_path,
                    "key": mapping_id,
                    "source": "PDBe SIFTS",
                    "release": provider_release,
                    "entry_sha256": entry_sha,
                    "trait_id": trait_id,
                }
            ]
            if candidate.get("provider_evidence") != expected_candidate_provider_evidence:
                reasons.append("mismatch:sifts_candidate_provider_evidence")
            if (
                provider_release
                and authoritative_source_release
                and len(reasons) == branch_reason_count
            ):
                from validate_uniprot_grounding import (
                    build_grounding_evidence,
                    validate_grounding_evidence,
                )

                expected_evidence = build_grounding_evidence(
                    expected_occurrence,
                    provider_kind="SIFTS",
                    provider_source=producer_path,
                    provider_release=provider_release,
                    provider_entry_sha256=entry_sha,
                )
                expected_occurrence["source_evidence_id"] = expected_evidence["evidence_id"]
                expected_candidate_occurrence = {
                    **expected_occurrence,
                    "qualification_status": "LOCATION_VERIFIED",
                }
                evidence_findings = validate_grounding_evidence(
                    expected_evidence,
                    path=context.sifts_path or Path("."),
                    line=0,
                )
                if _sifts_mapping_family(mapping) == "metalpdb":
                    if candidate.get("proposed_evidence_id") != expected_evidence["evidence_id"]:
                        reasons.append("mismatch:sifts_proposed_evidence_id")
                    if candidate.get("staging_validation_findings") != [
                        finding.code for finding in evidence_findings
                    ]:
                        reasons.append("mismatch:sifts_staging_validation_findings")
                if candidate.get("trait_occurrence") != expected_candidate_occurrence:
                    reasons.append("mismatch:sifts_trait_occurrence_projection")
                if candidate.get("grounding_evidence") != expected_evidence:
                    reasons.append("mismatch:sifts_grounding_evidence_projection")
                if (
                    verified_pdxk
                    and not reasons
                    and [f.code for f in evidence_findings]
                    == ["metalpdb_provider_receipt_required"]
                ):
                    try:
                        expected_evidence = _verified_pdxk_projection(
                            mapping, expected_evidence, reference, context.pdxk_source_root
                        )
                    except (OSError, ValueError) as exc:
                        reasons.append(f"invalid:pdxk_receipt_replay:{exc}")
                    else:
                        evidence_findings = validate_grounding_evidence(
                            expected_evidence,
                            path=context.sifts_path,
                            line=0,
                            reference=reference,
                            pdxk_source_root=context.pdxk_source_root,
                            pdxk_receipt_root=context.pdxk_receipt_root,
                        )
                        expected_occurrence["source_evidence_id"] = expected_evidence["evidence_id"]
                if evidence_findings:
                    reasons.extend(
                        f"invalid:sifts_grounding_evidence:{finding.code}"
                        for finding in evidence_findings
                    )
                if len(reasons) == branch_reason_count:
                    preserved_occurrence = copy.deepcopy(expected_occurrence)
                    preserved_grounding_evidence = copy.deepcopy(expected_evidence)
            mapping_evidence = _provider_evidence(
                "sifts_mapping",
                context.sifts_path or Path("."),
                str(mapping_id or ""),
                mapping,
                {"source": "PDBe SIFTS", "release": provider_release},
                trait_id=trait_id,
            )
            mapping_evidence["entry_sha256"] = entry_sha
            evidence.append(mapping_evidence)
            source_trait_id = trait_id
            evidence_source = sifts_evidence_source
            source_release = authoritative_source_release
            scope = "LOCALIZED"
            intervals = copy.deepcopy(mapped_intervals)
            positions = copy.deepcopy(mapped_positions)
    else:
        reasons.append(f"unsupported:mapping_method:{mapping_method or 'NONE'}")
    if not evidence_source:
        reasons.append("missing:evidence_source")
    if not source_release:
        reasons.append("missing:source_release")
    evidence_tier = _clean_text(candidate.get("evidence_tier"))
    if (mapping_method == "INTERPRO_MATCH" or mapping_method in _UNIPROT_FACT_METHODS) and (
        not evidence_tier
    ):
        evidence_tier = "A"
    if evidence_tier not in {"A", "B"}:
        reasons.append(f"unqualifiable:evidence_tier:{evidence_tier or 'NONE'}")
    coordinate_frame = _clean_text(candidate.get("coordinate_frame"))
    if scope == "LOCALIZED":
        if not coordinate_frame:
            coordinate_frame = (
                "UNIPROT_ISOFORM"
                if _UNIPROT.fullmatch(protein_id).group(2)
                else "UNIPROT_CANONICAL"
            )
        expected_frame = (
            "UNIPROT_ISOFORM" if _UNIPROT.fullmatch(protein_id).group(2) else "UNIPROT_CANONICAL"
        )
        if coordinate_frame != expected_frame:
            reasons.append("mismatch:coordinate_frame")
        if not intervals and not positions:
            reasons.append("missing:localized_coordinates")
        # interpro_frame.json preserves the set of flattened ranges for an entry/protein,
        # but not the hit/location grouping from the InterPro API.  More than one range
        # can therefore mean a discontinuous occurrence, repeated independent hits, or a
        # PRINTS-style fingerprint.  Treating that list as one occurrence would invent a
        # biological assertion.  A richer provider must group it before qualification.
        if (
            mapping_method == "INTERPRO_MATCH"
            and len(intervals) > 1
            and not _clean_text(candidate.get("interpro_location_id"))
        ):
            reasons.append("ambiguous:ungrouped_interpro_locations")
    else:
        if coordinate_frame is not None:
            reasons.append("invalid:whole_protein_coordinate_frame")
        if mapping_method in _UNIPROT_FACT_METHODS and intervals:
            reasons.append("invalid:membership_coordinates")
        if positions:
            reasons.append("invalid:whole_protein_residue_positions")
        if candidate.get("expected_residues") is not None:
            reasons.append("invalid:whole_protein_expected_residues")
        coordinate_frame = None
    length = (reference or {}).get("sequence_length")
    sequence = (reference or {}).get("sequence") or ""
    for interval in intervals:
        if interval["start"] < 1 or interval["end"] < interval["start"]:
            reasons.append("invalid:interval_order")
        elif length and interval["end"] > length:
            reasons.append("invalid:interval_out_of_bounds")
    for position in positions:
        if position < 1 or (length and position > length):
            reasons.append("invalid:residue_position_out_of_bounds")
    expected_residues = _clean_text(candidate.get("expected_residues"))
    if expected_residues:
        expected_residues = expected_residues.upper()
        if len(expected_residues) != len(positions):
            reasons.append("mismatch:expected_residue_count")
        elif sequence and any(
            sequence[pos - 1] != aa for pos, aa in zip(positions, expected_residues)
        ):
            reasons.append("mismatch:expected_residues")
    if any(
        reason.startswith(
            ("missing:", "invalid:", "mismatch:", "unsupported:", "unqualifiable:", "ambiguous:")
        )
        for reason in reasons
    ):
        return None, None, evidence, intervals
    if mapping_method == "SIFTS_RESIDUE_MAPPING":
        if preserved_occurrence is None or preserved_grounding_evidence is None:
            reasons.append("missing:verified_sifts_projection")
            return None, None, evidence, intervals
        return preserved_occurrence, preserved_grounding_evidence, evidence, intervals
    if mapping_method in {"PATTERN_MATCH", "SOURCE_NATIVE_COORDINATES"}:
        source_key = "iedb" if mapping_method == "PATTERN_MATCH" else "mcsa_native"
        if preserved_occurrence is None or preserved_grounding_evidence is None:
            reasons.append(f"missing:verified_{source_key}_projection")
            return None, None, evidence, intervals
        from validate_uniprot_grounding import validate_grounding_evidence

        findings = validate_grounding_evidence(
            preserved_grounding_evidence, path=Path(f"<{source_key} source>"), line=0,
        )
        if findings:
            reasons.extend(f"invalid:{source_key}_grounding_evidence:{finding.code}" for finding in findings)
            return None, None, evidence, intervals
        return preserved_occurrence, preserved_grounding_evidence, evidence, intervals
    occurrence: dict[str, Any] = {
        "trait_id": trait_id,
        "protein_id": protein_id,
        "scope": scope,
        "source_trait_id": source_trait_id,
        "mapping_method": mapping_method,
        "evidence_source": evidence_source,
        "source_release": source_release,
        "sequence_sha256": reference["sequence_sha256"],
        "qualification_status": "QUALIFIED",
    }
    if source_trait_id != trait_id and isinstance(inheritance, list):
        occurrence["inheritance_path"] = inheritance
    if scope == "LOCALIZED":
        occurrence["coordinate_frame"] = coordinate_frame
        if intervals:
            occurrence["intervals"] = intervals
        if positions:
            occurrence["residue_positions"] = positions
        if expected_residues:
            occurrence["expected_residues"] = expected_residues
    for key in (
        "mapping_completeness",
        "source_residue_count",
        "mapped_residue_count",
        "structure_id",
        "chain_id",
    ):
        if candidate.get(key) is not None:
            occurrence[key] = candidate[key]
    if mapping_method in _UNIPROT_FACT_METHODS:
        source_kind = "uniprot_membership"
    elif _clean_text(candidate.get("interpro_location_id")):
        source_kind = "interpro_grouped_location"
    else:
        source_kind = "interpro_frame"
    source_evidence = next((item for item in evidence if item.get("kind") == source_kind), None)
    if source_evidence is None:
        reasons.append("missing:source_provider_evidence")
        return None, None, evidence, intervals
    from validate_uniprot_grounding import (
        build_grounding_evidence,
        validate_grounding_evidence,
    )

    provider_kind = "UNIPROT" if mapping_method in _UNIPROT_FACT_METHODS else "INTERPRO"
    provider_source = (
        _display_path(context.durable_membership_path)
        if mapping_method in _UNIPROT_FACT_METHODS
        else str(source_evidence.get("source") or "InterPro")
    )
    evidence_occurrence = dict(occurrence)
    if mapping_method == "INTERPRO_MATCH" and interpro_location_id:
        evidence_occurrence["interpro_location_id"] = interpro_location_id
    grounding_evidence = build_grounding_evidence(
        evidence_occurrence,
        provider_kind=provider_kind,
        provider_source=provider_source,
        provider_release=str(source_evidence.get("release") or source_release),
        provider_entry_sha256=str(source_evidence.get("entry_sha256") or ""),
    )
    evidence_findings = validate_grounding_evidence(
        grounding_evidence,
        path=Path(str(source_evidence.get("path") or ".")),
        line=0,
    )
    if evidence_findings:
        reasons.extend(
            f"invalid:grounding_evidence:{finding.code}" for finding in evidence_findings
        )
        return None, None, evidence, intervals
    occurrence["source_evidence_id"] = grounding_evidence["evidence_id"]
    return occurrence, grounding_evidence, evidence, intervals


def _resolve_native_occurrences(candidate, record, reference, context, reasons):
    """Resolve all source locations as one protein alternative, preserving grouping."""
    from interpro_native_grounding import candidate_fields, resolve_occurrences, source_path
    from validate_uniprot_grounding import validate_grounding_evidence

    if "interpro-native" not in context.providers or reference is None:
        reasons.append("missing:interpro_native_provider_or_reference")
        return [], [], []
    try:
        source = candidate.get("native_source")
        fact, occurrences, evidence = resolve_occurrences(
            record, reference, _display_path(_safe_record_path(candidate.get("record_path"),
                                                              REPO_ROOT / "data/traits")), source)
        expected_fields = candidate_fields(evidence[0])
        conflicts = []
        if "interpro_location_id" in candidate:
            conflicts.append("invalid:native_interpro_location_id")
        for key, expected in expected_fields.items():
            if candidate.get(key) is not None and candidate[key] != expected:
                conflicts.append(f"mismatch:{key}")
        for key in ("trait_id", "protein_id", "source_trait_id", "mapping_method", "scope",
                    "coordinate_frame", "evidence_source", "source_release", "sequence_sha256"):
            if candidate.get(key) is not None and candidate[key] != occurrences[0].get(key):
                conflicts.append(f"mismatch:native_{key}")
        for key in ("intervals", "residue_positions", "inheritance_path", "expected_residues",
                    "structure_id", "chain_id", "mapping_completeness", "source_residue_count",
                    "mapped_residue_count"):
            if candidate.get(key) not in (None, [], ""):
                conflicts.append(f"invalid:native_{key}")
        for item in evidence:
            conflicts.extend(f"invalid:interpro_native_evidence:{finding.code}" for finding in
                             validate_grounding_evidence(item, path=source_path(source), line=0))
        if conflicts:
            reasons.extend(conflicts)
            return [], [], []
        candidate.update(expected_fields)
        claims = [{**occurrence, "qualification_status": "QUALIFIED",
                   "source_evidence_id": item["evidence_id"]}
                  for occurrence, item in zip(occurrences, evidence, strict=True)]
        proof = {"kind": "interpro_native", "path": source,
                 "key": fact["location_set_sha256"], "source": "InterPro",
                 "release": occurrences[0]["source_release"], "built": None,
                 "entry_sha256": fact["location_set_sha256"], "trait_id": fact["trait_id"]}
        return claims, evidence, [proof]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        reasons.append(f"invalid:interpro_native_source:{exc}")
        return [], [], []


def _resolve_candidate(
    candidate: dict[str, Any], context: ProviderContext, traits_root: Path
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    row = dict(candidate)
    row.pop("resolution_digest", None)
    # Embedded claims from producers are inputs to provider-specific verification,
    # never trusted resolved output.  Only a successfully verified projection is
    # installed again below.
    producer_occurrence = row.pop("trait_occurrence", None)
    producer_grounding_evidence = row.pop("grounding_evidence", None)
    # Plural producer claims are recomputed from the registered complete source set.
    row.pop("trait_occurrences", None)
    row.pop("grounding_evidence_rows", None)
    original_candidate_id = _clean_text(row.get("candidate_id"))
    producer_reasons = row.pop("reasons", None)
    reasons: list[str] = []
    if producer_reasons is not None:
        if not isinstance(producer_reasons, list) or any(
            not isinstance(reason, str) or not reason.strip() for reason in producer_reasons
        ):
            reasons.append("invalid:producer_reasons")
        else:
            # Producer reasons are promotion blockers, not commentary.  Dropping them
            # would let `resolve` without the intended queue boundary reconsider an
            # explicitly blocked lossy/mismatched candidate.
            for reason in producer_reasons:
                normalized_reason = reason.strip()
                if (
                    candidate.get("mapping_method") in _UNIPROT_FACT_METHODS
                    and normalized_reason in _MEMBERSHIP_RESOLUTION_REASONS
                ):
                    # These two discovery-state reasons are discharged only by the
                    # exact release/checksum/membership checks below. Every other
                    # producer reason remains a promotion blocker.
                    continue
                reasons.append(f"producer:{normalized_reason}")
    trait_id = _clean_text(row.get("trait_id"))
    protein_id = _clean_text(row.get("protein_id"))
    record: dict = {}
    record_path: Path | None = None
    record_sha: str | None = None
    record_text: str | None = None
    if not trait_id or not _CURIE.fullmatch(trait_id):
        reasons.append("missing_or_invalid:trait_id")
    if not protein_id or not _UNIPROT.fullmatch(protein_id):
        reasons.append("missing_or_invalid:protein_id")
    try:
        record_path = _safe_record_path(row.get("record_path"), traits_root)
        row["record_path"] = _display_path(record_path)
        record, record_text, record_sha = _record_facts(record_path, context)
        authoritative_id = _clean_text(record.get("identifier"))
        if trait_id and authoritative_id != trait_id:
            reasons.append("mismatch:record_identifier")
        trait_id = authoritative_id or trait_id
        for field_name in ("trait_axis", "trait_category"):
            supplied = _clean_text(row.get(field_name))
            authoritative = _clean_text(record.get(field_name))
            if supplied and authoritative and supplied != authoritative:
                reasons.append(f"mismatch:{field_name}")
            row[field_name] = authoritative or supplied
    except GroundingError as exc:
        reasons.append(str(exc))
    content_findings = []
    if record and context.content_gate is not None:
        try:
            content_findings = context.content_gate.evaluate(record)
        except ContentGateError as exc:
            raise GroundingError(
                f"{trait_id or row.get('record_path')}: record-content source replay "
                f"failed closed: {exc}"
            ) from exc
        reasons.extend(record_content_hard_reasons(content_findings))
    row["record_content_findings"] = [finding.as_dict() for finding in content_findings]
    reference: dict[str, Any] | None = None
    provider_evidence: list[dict[str, Any]] = []
    occurrence: dict[str, Any] | None = None
    grounding_evidence: dict[str, Any] | None = None
    native_occurrences: list[dict] = []
    native_evidence: list[dict] = []
    if protein_id and _UNIPROT.fullmatch(protein_id):
        reference, sequence_evidence = _build_protein_reference(row, protein_id, context, reasons)
        provider_evidence.extend(sequence_evidence)
    if record and protein_id and _UNIPROT.fullmatch(protein_id):
        row["trait_id"] = trait_id
        _apply_go_true_path(row, reference, context)
        occurrence_candidate = row
        if producer_occurrence is not None or producer_grounding_evidence is not None:
            occurrence_candidate = {
                **row,
                "trait_occurrence": producer_occurrence,
                "grounding_evidence": producer_grounding_evidence,
            }
        if _native_candidate(row):
            native_occurrences, native_evidence, occurrence_evidence = _resolve_native_occurrences(
                row, record, reference, context, reasons)
            occurrence = native_occurrences[0] if native_occurrences else None
            ledger_intervals = []
        else:
            (
                occurrence,
                grounding_evidence,
                occurrence_evidence,
                ledger_intervals,
            ) = _resolve_occurrence(
                occurrence_candidate, record, protein_id, reference, context, reasons
            )
        provider_evidence.extend(occurrence_evidence)
    else:
        ledger_intervals = []
    # A fragment entry cannot exemplify a whole-protein claim; a LOCALIZED occurrence
    # rests only on residues the entry has, so it stays admissible but flagged (#1081).
    # Producers cannot supply this field: it is always the registry's value.
    fragment = _registry_fragment_status(context, protein_id)
    row["uniprot_fragment"] = fragment
    if occurrence is not None and occurrence.get("scope") == "WHOLE_PROTEIN":
        if fragment is True:
            reasons.append("invalid:whole_protein_scope_for_uniprot_fragment")
        elif fragment is None:
            reasons.append("missing:uniprot_fragment_status_for_whole_protein")
    row["trait_id"] = trait_id
    row["protein_id"] = protein_id
    if record_sha:
        row["record_sha256"] = record_sha
    if record_text is not None:
        # The reviewed text itself, so the promoter can verify against what was
        # reviewed without reading a moving Git reference (#607).
        row["record_preimage"] = record_text
    if reference:
        for key in (
            "protein_label",
            "taxon_id",
            "taxon_label",
            "sequence_length",
            "sequence_sha256",
            "reviewed",
            "uniprot_release",
            "sequence_version",
        ):
            if key in reference:
                row[key] = reference[key]
        row.pop("sequence_release", None)
        row["protein_reference_sha256"] = _value_digest(reference)
    if occurrence:
        row["scope"] = occurrence["scope"]
        row["source_trait_id"] = occurrence["source_trait_id"]
        row["mapping_method"] = occurrence["mapping_method"]
        row["evidence_source"] = occurrence["evidence_source"]
        row["source_release"] = occurrence["source_release"]
        row["coordinate_frame"] = occurrence.get("coordinate_frame")
        # A WHOLE_PROTEIN family assertion is not localized.  Keep the real HMM
        # footprint in the review ledger/candidate identity, but do not turn it into a
        # fabricated whole-protein TraitOccurrence interval.
        row["intervals"] = ledger_intervals
        row["residue_positions"] = occurrence.get("residue_positions", [])
        row["evidence_tier"] = row.get("evidence_tier") or "A"
        if _native_candidate(row):
            row["trait_occurrences"] = native_occurrences
            row["grounding_evidence_rows"] = native_evidence
        else:
            row["trait_occurrence"] = occurrence
            row["grounding_evidence"] = grounding_evidence
    if (
        record
        and context.content_gate is not None
        and reference is not None
        and occurrence is not None
    ):
        try:
            for member in native_occurrences or [occurrence]:
                gate_row = {**row, "intervals": member.get("intervals", [])} if native_occurrences else row
                content_findings.extend(context.content_gate.evaluate_candidate(record, gate_row))
        except ContentGateError as exc:
            raise GroundingError(
                f"{trait_id or row.get('record_path')}: record-content source replay "
                f"failed closed: {exc}"
            ) from exc
    row["record_content_findings"] = [finding.as_dict() for finding in content_findings]
    if _is_sfld_grounding(row, record, occurrence, grounding_evidence):
        # SFLD v3/v4 hierarchy rows currently conflate source levels and labels.
        # Provider evidence may still be replayed for review diagnostics, but no SFLD
        # candidate can cross the machine-qualification boundary until that source
        # model is repaired and regression-validated.
        reasons.append(_SFLD_SOURCE_MODEL_REPAIR_REASON)
    if _is_prints_grounding(row, record, occurrence, grounding_evidence):
        diagnostic, diagnostic_evidence, diagnostic_reasons = _prints_interval_shape_diagnostic(
            row,
            record,
            ledger_intervals,
            context,
        )
        if diagnostic is not None:
            row["prints_interval_shape_diagnostic"] = diagnostic
        provider_evidence.extend(diagnostic_evidence)
        reasons.extend(diagnostic_reasons)
        # A PRINTS hit is an ordered, multi-motif fingerprint, not an anonymous
        # collection of provider intervals.  Until motif identities, occurrence
        # grouping, and a pinned matcher replay are durable resolution inputs, even a
        # model-compatible interval shape cannot qualify a PRINTS exemplar.
        reasons.append(_PRINTS_FINGERPRINT_MODEL_REPLAY_REASON)
    row["provider_evidence"] = sorted(
        provider_evidence,
        key=lambda item: (item["kind"], item["path"], item["key"], item.get("trait_id", "")),
    )
    row["qualification_status"] = (
        "QUALIFIED" if reference and occurrence and not reasons else "REJECTED"
    )
    row["candidate_status"] = row["qualification_status"]
    row["reasons"] = sorted(set(reasons))
    # Producer IDs identify ledger rows, including deliberately incomplete discovery
    # rows.  Enrichment may change every evidence field, so approval freshness is bound
    # to resolution_digest rather than by silently changing the producer's key.
    row["candidate_id"] = original_candidate_id or derive_candidate_id(row)
    return row, reference if row["qualification_status"] == "QUALIFIED" else None


def _review_inheritance_path(value: Any) -> str:
    """Readable path for a well-formed list of terms, canonical JSON for anything else.

    A malformed producer path is already REJECTED by the resolver; showing it must not
    abort the run after half its staging outputs are written (#1045).
    """

    if not value:
        return ""
    if isinstance(value, list) and all(isinstance(term, str) for term in value):
        return " > ".join(value)
    return _canonical_json(value)


def _review_flags(row: dict[str, Any]) -> list[str]:
    """Return deterministic flags whose cases the review protocol samples exhaustively."""

    flags: list[str] = []
    if row.get("archive_control"):
        flags.extend(["SWISSPROT_DAT_CONTROL", "PRIOR_HOLD_RELEASE_CONFLICT"])
    preview = row.get("archive_review_only")
    if isinstance(preview, dict):
        flags.append("ARCHIVE_PREVIEW_ONLY_NO_REST_RECEIPT")
        if preview.get("previous_status") == "HOLD_RELEASE_CONFLICT":
            flags.append("PRIOR_HOLD_RELEASE_CONFLICT")
    protein_id = _clean_text(row.get("protein_id")) or ""
    match = _UNIPROT.fullmatch(protein_id)
    if match and match.group(2):
        flags.append("ISOFORM")
    intervals, _ = _normalise_intervals(row.get("intervals"))
    if len(intervals) > 1:
        flags.append("MULTI_INTERVAL_OR_HIT")
    if _native_candidate(row):
        locations = row.get("native_locations") or []
        if not isinstance(locations, list):
            locations = []
        locations = [location for location in locations if isinstance(location, list)]
        if len(locations) > 1:
            flags.extend(["MULTI_INTERVAL_OR_HIT", "MULTIPLE_NATIVE_LOCATIONS"])
        if any(len(location) > 1 for location in locations):
            flags.append("DISCONTINUOUS_NATIVE_LOCATION")
        if any(location == [{"start": 1, "end": row.get("sequence_length")}]
               for location in locations):
            flags.append("FULL_SEQUENCE_NATIVE_LOCATION")
    positions, _ = _normalise_positions(row.get("residue_positions"))
    if positions:
        flags.append("DISCONTINUOUS_RESIDUE_SET")
    if row.get("source_trait_id") != row.get("trait_id") or row.get("inheritance_path"):
        flags.append("ANCESTOR_INHERITANCE")
    if row.get("mapping_method") == "SIFTS_RESIDUE_MAPPING":
        flags.append("SIFTS")
    if row.get("mapping_completeness") == "PARTIAL":
        flags.append("PARTIAL_SIFTS")
    if row.get("uniprot_fragment") is True:
        flags.append("UNIPROT_FRAGMENT")
    elif row.get("scope") == "LOCALIZED" and row.get("uniprot_fragment") is None:
        flags.append("UNIPROT_FRAGMENT_UNKNOWN")
    if row.get("duplicate_sequence"):
        flags.append("DUPLICATE_SEQUENCE")
    if row.get("candidate_state") == "AMBIGUOUS_LOCAL_EXACT_CANDIDATES":
        flags.append("MULTI_CANDIDATE")
    for finding in row.get("record_content_findings") or []:
        if (
            isinstance(finding, dict)
            and finding.get("severity") == "REVIEW"
            and _clean_text(finding.get("code"))
        ):
            flags.append(f"RECORD_CONTENT:{finding['code']}")
    return sorted(set(flags))


def _review_fragment(value: Any) -> str:
    """Review-TSV spelling of UniProt fragment status; empty means not recorded."""

    return "" if value is None else ("true" if value is True else "false")


def _select_batch(candidates: list[dict], batch: str | None) -> list[dict]:
    if not batch:
        return candidates
    selected: list[dict] = []
    for row in candidates:
        value = _clean_text(row.get("batch") or row.get("batch_id"))
        if value == batch:
            selected.append(row)
    return selected


def _registry_projection(reference: dict[str, Any]) -> dict[str, Any]:
    return {key: reference[key] for key in sorted(reference)}


def _assert_exact_staging_projection(
    resolved: list[dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    evidence_registry: dict[str, dict[str, Any]],
) -> None:
    """Require replace-mode staging outputs to equal the final qualified projection."""

    qualified = [row for row in resolved if row.get("qualification_status") == "QUALIFIED"]
    expected_protein_ids = {
        str(row.get("protein_id") or "") for row in qualified if row.get("protein_id")
    }
    expected_evidence: dict[str, dict[str, Any]] = {}
    for row in qualified:
        candidate_id = str(row.get("candidate_id") or "")
        for embedded in _row_evidence(row):
            if not isinstance(embedded, dict):
                raise GroundingError(
                    f"{candidate_id}: exact staging projection lacks embedded GroundingEvidence"
                )
            evidence_id = _clean_text(embedded.get("evidence_id"))
            if not evidence_id:
                raise GroundingError(f"{candidate_id}: exact staging projection lacks evidence_id")
            previous = expected_evidence.get(evidence_id)
            if previous is not None and previous != embedded:
                raise GroundingError(
                    f"{candidate_id}: conflicting exact staging evidence {evidence_id}"
                )
            expected_evidence[evidence_id] = embedded

    if set(registry) != expected_protein_ids:
        missing = sorted(expected_protein_ids - set(registry))
        extra = sorted(set(registry) - expected_protein_ids)
        raise GroundingError(
            "exact staging ProteinReference projection mismatch; "
            f"missing={missing[:5]}, extra={extra[:5]}"
        )
    if set(evidence_registry) != set(expected_evidence):
        missing = sorted(set(expected_evidence) - set(evidence_registry))
        extra = sorted(set(evidence_registry) - set(expected_evidence))
        raise GroundingError(
            "exact staging GroundingEvidence projection mismatch; "
            f"missing={missing[:5]}, extra={extra[:5]}"
        )

    for evidence_id, expected in expected_evidence.items():
        evidence = evidence_registry[evidence_id]
        if evidence != expected:
            raise GroundingError(
                f"exact staging GroundingEvidence differs from resolved row: {evidence_id}"
            )
        protein_id = _clean_text(evidence.get("protein_id")) or ""
        reference = registry.get(protein_id)
        if reference is None:
            raise GroundingError(
                f"exact staging evidence {evidence_id} lacks ProteinReference {protein_id!r}"
            )
        if evidence.get("sequence_sha256") != reference.get("sequence_sha256"):
            raise GroundingError(
                f"exact staging evidence {evidence_id} has ProteinReference sequence mismatch"
            )


def resolve(args: argparse.Namespace) -> int:
    _validate_resolve_output_paths(args)
    verified_fetch = _verify_resolve_fetch_boundary(args)
    if args.replace_staging_outputs and args.limit is not None:
        raise GroundingError("--replace-staging-outputs cannot be combined with --limit")
    candidate_rows = (
        _read_verified_jsonl(verified_fetch.candidate_jsonl_bytes, source=args.queue)
        if verified_fetch is not None
        else _read_jsonl(args.queue)
    )
    if args.providers == "pdxk-public-site" and len(candidate_rows) != 1:
        raise GroundingError("public PDXK resolution requires exactly one candidate")
    candidates = _select_batch(candidate_rows, args.batch)
    if args.limit is not None:
        if args.limit < 1:
            raise GroundingError("--limit must be positive")
        candidates = candidates[: args.limit]
    context = _provider_context(args, candidates, verified_fetch=verified_fetch)
    traits_root = args.traits.resolve()
    gate_records: dict[Path, dict[str, Any]] = {}
    for candidate in candidates:
        try:
            path = _safe_record_path(candidate.get("record_path"), traits_root)
            gate_records[path] = _record_facts(path, context)[0]
        except GroundingError:
            # The normal candidate resolver records invalid/missing paths as stable
            # rejection reasons.  They cannot request a source-aware content check.
            continue
    context.content_gate = _prepare_content_gate(gate_records.values(), args)
    resolved: list[dict[str, Any]] = []
    fresh_references: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        row, reference = _resolve_candidate(candidate, context, traits_root)
        resolved.append(row)
        if reference:
            protein_id = reference["protein_id"]
            previous = fresh_references.get(protein_id)
            if previous is not None and previous != reference:
                row["qualification_status"] = "REJECTED"
                row["candidate_status"] = "REJECTED"
                row["reasons"] = sorted(row["reasons"] + ["mismatch:protein_reference_in_batch"])
            else:
                fresh_references[protein_id] = reference
    # Distinct accessions may share one sequence on the same record. Repeated
    # locations on a single protein do not constitute an alternative example.
    carriers = defaultdict(set)
    for path, record in gate_records.items():
        for example in record.get("canonical_examples") or []:
            if not isinstance(example, dict) or example.get("qualification_status") != "QUALIFIED":
                continue
            sha = _clean_text(example.get("sequence_sha256"))
            protein = _clean_text(example.get("protein_id"))
            if sha and protein:
                carriers[_display_path(path), sha].add(protein)
    for row in resolved:
        row.pop("duplicate_sequence", None)
        if row["qualification_status"] == "QUALIFIED":
            carriers[row["record_path"], row["sequence_sha256"]].add(row["protein_id"])

    duplicate_ids = sorted(
        candidate_id
        for candidate_id, count in Counter(row["candidate_id"] for row in resolved).items()
        if count > 1
    )
    if duplicate_ids:
        raise GroundingError(
            "candidate ledger contains duplicate candidate_id values: "
            + ", ".join(duplicate_ids[:5])
        )
    existing_registry = (
        {} if args.replace_staging_outputs else _load_object_or_jsonl(args.registry_out)
    )
    existing_registry.update(fresh_references)
    registry_rows = [
        _registry_projection(existing_registry[key]) for key in sorted(existing_registry)
    ]
    registry_path = args.registry_out.resolve()
    registry_evidence_by_id = {
        reference["protein_id"]: _provider_evidence(
            "protein_registry",
            registry_path,
            reference["protein_id"],
            reference,
            {"source": "UniProt", "release": reference.get("uniprot_release")},
        )
        for reference in registry_rows
    }
    from validate_uniprot_grounding import load_evidence_registry

    evidence_by_id: dict[str, dict[str, Any]] = {}
    if not args.replace_staging_outputs and args.evidence_out.is_file():
        evidence_by_id, evidence_findings = load_evidence_registry(
            args.evidence_out,
            registry=existing_registry,
            pdxk_source_root=context.pdxk_source_root,
            pdxk_receipt_root=context.pdxk_receipt_root,
        )
        if evidence_findings:
            detail = "; ".join(
                f"{finding.code}: {finding.message}" for finding in evidence_findings[:3]
            )
            raise GroundingError(f"existing evidence registry is invalid: {detail}")
    for row in resolved:
        if row["qualification_status"] == "QUALIFIED":
            if len(carriers[row["record_path"], row["sequence_sha256"]]) > 1:
                row["duplicate_sequence"] = True
            if "pdxk-public-site" not in context.providers:
                row["provider_evidence"].append(registry_evidence_by_id[row["protein_id"]])
            row["provider_evidence"] = sorted(
                row["provider_evidence"],
                key=lambda item: (
                    item["kind"],
                    item["path"],
                    item["key"],
                    item.get("trait_id", ""),
                ),
            )
            for grounding_evidence in _row_evidence(row):
                if not isinstance(grounding_evidence, dict):
                    raise GroundingError(
                        f"{row['candidate_id']}: qualified row lacks grounding_evidence"
                    )
                evidence_id = str(grounding_evidence.get("evidence_id") or "")
                previous = evidence_by_id.get(evidence_id)
                if previous is not None and previous != grounding_evidence:
                    raise GroundingError(f"conflicting grounding evidence for {evidence_id}")
                evidence_by_id[evidence_id] = grounding_evidence
        row["resolution_digest"] = _resolution_digest(row)
    if args.replace_staging_outputs:
        _assert_exact_staging_projection(resolved, existing_registry, evidence_by_id)
    resolved.sort(
        key=lambda row: (
            row.get("trait_id") or "",
            row.get("protein_id") or "",
            row["candidate_id"],
        )
    )
    if verified_fetch is not None:
        rechecked_fetch = _verify_resolve_fetch_boundary(args)
        if rechecked_fetch != verified_fetch:
            raise GroundingError("verified UniProt fetch generation changed during resolution")
    if "pdxk-public-site" in context.providers:
        from pdxk_public_site import public_candidate, public_reference

        if _canonical_json(_read_jsonl(args.queue)) != _canonical_json(
            [public_candidate(public_reference())]
        ):
            raise GroundingError("public PDXK input changed during resolution")
    _write_jsonl(args.registry_out, registry_rows)
    _write_jsonl(args.evidence_out, [evidence_by_id[key] for key in sorted(evidence_by_id)])
    _write_jsonl(args.out, resolved)
    _atomic_text(args.review, render_review_tsv(resolved, interpro=context.interpro))
    counts = Counter(row["qualification_status"] for row in resolved)
    print(
        f"resolved {len(resolved):,} candidate(s): "
        f"{counts['QUALIFIED']:,} QUALIFIED, {counts['REJECTED']:,} REJECTED"
    )
    print(f"WROTE {_display_path(args.out)}")
    print(f"WROTE {_display_path(args.review)}")
    print(f"WROTE {_display_path(args.registry_out)} ({len(registry_rows):,} proteins)")
    print(
        f"WROTE {_display_path(args.evidence_out)} ({len(evidence_by_id):,} source-evidence rows)"
    )
    return 1 if args.fail_on_rejected and counts["REJECTED"] else 0


def render_review_tsv(
    resolved: list[dict], *, interpro: dict, approvals: dict | None = None,
    legacy_layout: bool = False,
) -> str:
    """Render the native curator template, with optional supplied adjudication fields."""
    review_rows = []
    duf_batch = any(isinstance(row.get("duf_lead_provenance"), dict) for row in resolved)
    native_batch = any(_native_candidate(row) for row in resolved)
    for row in resolved:
        occurrence = row.get("trait_occurrence") or row
        review_rows.append(
            {
                "candidate_id": row["candidate_id"],
                "resolution_digest": row["resolution_digest"],
                "decision": "",
                "qualification_status": row["qualification_status"],
                "trait_id": row.get("trait_id") or "",
                "protein_id": row.get("protein_id") or "",
                "record_path": row.get("record_path") or "",
                "source_namespace": row.get("source_namespace")
                or str(row.get("trait_id") or "").split(":", 1)[0],
                "trait_axis": row.get("trait_axis") or "",
                "trait_category": row.get("trait_category") or "",
                "scope": row.get("scope") or "",
                "evidence_tier": row.get("evidence_tier") or "",
                "mapping_method": row.get("mapping_method") or "",
                # What an inherited row actually rests on (#1042).
                "source_trait_id": row.get("source_trait_id") or "",
                "inheritance_path": _review_inheritance_path(row.get("inheritance_path")),
                "evidence_source": row.get("evidence_source") or "",
                "source_release": row.get("source_release") or "",
                "uniprot_release": row.get("uniprot_release") or "",
                "uniprot_fragment": _review_fragment(row.get("uniprot_fragment")),
                "intervals": _canonical_json(row.get("intervals") or []),
                **({} if legacy_layout else {
                    "residue_positions": _canonical_json(occurrence.get("residue_positions") or []),
                    "expected_residues": occurrence.get("expected_residues") or "",
                }),
                "review_flags": ";".join(_review_flags(row)),
                "reasons": ";".join(row.get("reasons") or []),
                **(_duf_review_fields(row, interpro) if duf_batch else {}),
                "reviewer": "",
                "reviewed_at": "",
                "review_notes": "",
            }
        )
        if native_batch:
            review_rows[-1]["native_locations"] = _canonical_json(row.get("native_locations") or [])
        if approvals is not None:
            decision = approvals[row["candidate_id"]]
            review_rows[-1].update({key: decision[key] for key in ("decision", "reviewer", "reviewed_at", "review_notes")})
    from io import StringIO

    buffer = StringIO(newline="")
    columns = _review_columns(duf_batch, native_batch)
    if legacy_layout:
        columns = tuple(c for c in columns if c not in _REVIEW_RESIDUE_COLUMNS)
    writer = csv.DictWriter(
        buffer, fieldnames=columns, delimiter="\t", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(review_rows)
    return buffer.getvalue()


_REVIEW_RESIDUE_COLUMNS = {"residue_positions", "expected_residues"}


def matches_native_review(raw: bytes, row: dict, *, approvals: dict | None = None) -> bool:
    """Replay the exact native header and row, including previously sealed ledgers."""
    header = raw.partition(b"\n")[0].split(b"\t")
    legacy = b"residue_positions" not in header and b"expected_residues" not in header
    return raw == render_review_tsv([row], interpro={}, approvals=approvals, legacy_layout=legacy).encode()


def _review_columns(duf: bool, native: bool = False) -> tuple[str, ...]:
    # Ordinary review receipts are byte-pinned. Extend only the relevant batches.
    columns = _REVIEW_COLUMNS
    if native:
        split = columns.index("review_flags")
        columns = columns[:split] + ("native_locations",) + columns[split:]
    if duf:
        split = columns.index("reviewer")
        columns = columns[:split] + _DUF_REVIEW_COLUMNS + columns[split:]
    return columns


def _duf_review_fields(row: dict[str, Any], interpro: dict[str, Any]) -> dict[str, str]:
    """Lead provenance and the carrier's other Pfam signatures, for the reviewer only.

    ``other_pfam_signatures`` lists every other ``Pfam:`` signature the bound InterPro
    frame places on the protein. Pfam alone, because the frame also holds InterPro
    entries and other member databases that integrate the DUF itself and would read as
    a second family. ``multi_domain_whole_protein`` is ``yes`` for a WHOLE_PROTEIN row
    whose carrier has another Pfam signature: the review rule in
    research/duf-discovery-leads.md applies. Nothing here enters the resolution digest.
    """
    provenance = row.get("duf_lead_provenance") or {}
    trait_id = str(row.get("source_trait_id") or row.get("trait_id") or "")
    matches = interpro.get(_accession(str(row.get("protein_id") or "")) or "")
    if isinstance(matches, dict):
        others = sorted(key for key in matches if key.startswith("Pfam:") and key != trait_id)
        listed = ";".join(others)
        multi = "yes" if others else "no"
    else:
        listed, multi = "", "unknown"
    snapshot = provenance.get("snapshot_id") or ""
    if snapshot and provenance.get("commit"):
        snapshot = f"{snapshot}@{provenance['commit']}"
    reviewed = provenance.get("lead_reviewed")
    return {
        "duf_lead_status": str(provenance.get("lead_status") or ""),
        "duf_lead_rank": str(provenance.get("lead_rank") or ""),
        "duf_lead_reviewed": "" if reviewed is None else str(bool(reviewed)).lower(),
        "duf_snapshot": snapshot,
        "other_pfam_signatures": listed,
        "multi_domain_whole_protein": multi if row.get("scope") == "WHOLE_PROTEIN" else "",
    }


def _read_approvals(
    path: Path, *, expected_sha256: str | None = None
) -> tuple[dict[str, dict[str, str]], bytes, str]:
    from io import StringIO

    if not path.is_file():
        raise GroundingError(f"explicit approval TSV does not exist: {path}")
    raw = path.read_bytes()
    observed_sha256 = hashlib.sha256(raw).hexdigest()
    if expected_sha256 is not None and expected_sha256 != observed_sha256:
        raise GroundingError(f"--approved-sha256 does not match the supplied approval TSV: {path}")
    with StringIO(raw.decode("utf-8"), newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        required = {
            "candidate_id",
            "resolution_digest",
            "decision",
            "reviewer",
            "reviewed_at",
            "review_notes",
        }
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise GroundingError(
                f"approval TSV must contain columns: {', '.join(sorted(required))}"
            )
        out: dict[str, dict[str, str]] = {}
        for line_number, row in enumerate(reader, 2):
            candidate_id = (row.get("candidate_id") or "").strip()
            decision = (row.get("decision") or "").strip().upper()
            if not candidate_id:
                raise GroundingError(f"{path}:{line_number}: missing candidate_id")
            if candidate_id in out:
                raise GroundingError(f"{path}:{line_number}: duplicate approval for {candidate_id}")
            if decision not in {"", "APPROVED", "REJECTED", "SKIP"}:
                raise GroundingError(f"{path}:{line_number}: unknown decision {decision!r}")
            if decision in {"APPROVED", "REJECTED"}:
                reviewer = (row.get("reviewer") or "").strip()
                reviewed_at = (row.get("reviewed_at") or "").strip()
                if not reviewer:
                    raise GroundingError(f"{path}:{line_number}: reviewed row lacks reviewer")
                if not _REVIEW_DATE.fullmatch(reviewed_at):
                    raise GroundingError(
                        f"{path}:{line_number}: reviewed_at must have form YYYY-MM-DD"
                    )
            out[candidate_id] = {**row, "decision": decision}
    return out, raw, observed_sha256


def _provider_projection(
    kind: str,
    evidence: dict[str, Any],
    cache: dict[tuple[str, Path], tuple[dict[str, Any], dict]],
    path: Path,
) -> Any:
    key = evidence.get("key")
    payload, _ = cache[(kind, path)]
    if kind in {"residue_frame", "interpro_frame"}:
        entry = payload.get(key)
        if kind == "residue_frame":
            if not isinstance(entry, dict):
                return None
            sequence = _clean_text(entry.get("seq") or entry.get("sequence")) or ""
            return {"sequence": "".join(sequence.split()).upper()}
        if not isinstance(entry, dict):
            return None
        intervals, reasons = _normalise_intervals(entry.get(evidence.get("trait_id")))
        return None if reasons else intervals
    if kind == "interpro_grouped_location":
        return payload.get(str(key))
    if kind == "profiles":
        return _metadata_projection(payload.get(str(key), {}))
    if kind in {"source_protein_registry", "protein_registry"}:
        return payload.get(str(key))
    if kind == "uniprot_membership":
        return payload.get(str(key))
    if kind in {"sifts_mapping", "iedb_peptide", "mcsa_native", "interpro_native"}:
        return payload.get(str(key))
    return None


def _provider_override(kind: str, evidence: dict[str, Any], args: argparse.Namespace) -> Path:
    if kind == "interpro_native":
        from interpro_native_grounding import source_path

        try:
            return source_path(evidence.get("path")).resolve()
        except (OSError, ValueError, TypeError) as exc:
            raise GroundingError(f"invalid native InterPro provider path: {exc}") from exc
    if kind == "mcsa_native":
        from mcsa_native_grounding import source_path

        return source_path().resolve()
    if kind == "iedb_peptide":
        from iedb_peptide_grounding import source_path

        return source_path().resolve()
    override = {
        "residue_frame": args.residue_frame,
        "interpro_frame": args.interpro_frame,
        "interpro_grouped_location": args.interpro_grouped_frame,
        "profiles": args.profiles,
        # A source registry and the normalized output registry can differ in shape.
        # Never redirect source evidence to the output registry merely because the
        # promoter's --protein-registry points there.
        "source_protein_registry": None,
        "protein_registry": args.protein_registry,
        "uniprot_membership": args.membership_registry,
        "sifts_mapping": args.sifts_registry,
    }.get(kind)
    return override.resolve() if override else _stored_path(evidence["path"]).resolve()


def _provider_cache(
    rows: list[dict[str, Any]], args: argparse.Namespace
) -> dict[tuple[str, Path], tuple[dict[str, Any], dict]]:
    wanted: dict[tuple[str, Path], set[str]] = defaultdict(set)
    for row in rows:
        for evidence in row.get("provider_evidence") or []:
            if not isinstance(evidence, dict) or not evidence.get("kind"):
                continue
            kind = str(evidence["kind"])
            try:
                path = _provider_override(kind, evidence, args)
            except (KeyError, TypeError):
                continue
            wanted[(kind, path)].add(str(evidence.get("key") or ""))
    cache: dict[tuple[str, Path], tuple[dict[str, Any], dict]] = {}
    for (kind, path), keys in wanted.items():
        if not path.is_file():
            continue
        if kind in {"residue_frame", "interpro_frame"}:
            cache[(kind, path)] = _load_sidecar(path)
        elif kind == "interpro_grouped_location":
            grouped, grouped_meta = _load_sidecar(path)
            location_index: dict[str, list[dict[str, int]]] = {}
            for accession, matches in grouped.items():
                if not isinstance(accession, str) or not isinstance(matches, dict):
                    continue
                for source_trait_id, raw_groups in matches.items():
                    if not isinstance(source_trait_id, str):
                        continue
                    by_id, _ = _normalise_interpro_location_groups(
                        raw_groups,
                        f"UniProtKB:{accession}",
                        source_trait_id,
                    )
                    for location_id in keys:
                        if location_id in by_id:
                            location_index[location_id] = by_id[location_id]
            cache[(kind, path)] = (location_index, grouped_meta)
        elif kind == "profiles":
            cache[(kind, path)] = (_load_profiles(path, keys), {})
        elif kind in {"source_protein_registry", "protein_registry"}:
            cache[(kind, path)] = (_load_object_or_jsonl(path, keys), {})
        elif kind == "uniprot_membership":
            try:
                from uniprot_membership_snapshot import (
                    MembershipSnapshotError,
                    load_memberships,
                )

                rows = load_memberships(path)
            except MembershipSnapshotError as exc:
                raise GroundingError(f"invalid UniProt membership registry: {exc}") from exc
            cache[(kind, path)] = (
                {row["membership_id"]: row for row in rows if row["membership_id"] in keys},
                {},
            )
        elif kind == "mcsa_native":
            from mcsa_native_grounding import SOURCE, SOURCE_RELEASE, source_facts

            try:
                cache[(kind, path)] = (source_facts(keys), {"source": SOURCE, "release": SOURCE_RELEASE})
            except (OSError, ValueError) as exc:
                raise GroundingError(f"invalid M-CSA source facts: {exc}") from exc
        elif kind == "interpro_native":
            from interpro_native_grounding import source_facts

            try:
                cache[(kind, path)] = (source_facts(_display_path(path), keys), {})
            except (OSError, ValueError, TypeError) as exc:
                raise GroundingError(f"invalid native InterPro source facts: {exc}") from exc
        elif kind == "iedb_peptide":
            from iedb_peptide_grounding import SOURCE, SOURCE_RELEASE, source_facts

            try:
                cache[(kind, path)] = (source_facts(keys), {"source": SOURCE, "release": SOURCE_RELEASE})
            except (OSError, ValueError) as exc:
                raise GroundingError(f"invalid IEDB source facts: {exc}") from exc
        elif kind == "sifts_mapping":
            mappings = _load_sifts_mapping_registry(path)
            cache[(kind, path)] = (
                {key: mappings[key] for key in keys if key in mappings},
                {},
            )
    return cache


def _fragment_matches(row: dict, reference: dict) -> bool:
    """Fragment status only applies to the exact fetched protein and release."""
    return (
        all(reference.get(k) == row.get(k) for k in ("protein_id", "uniprot_release", "sequence_sha256"))
        and reference.get("fragment") is row.get("uniprot_fragment")
    )


def _native_projection_errors(row, proof, current):
    """Require the whole reviewed set, even after caller-side hashes are recomputed."""
    from interpro_native_grounding import candidate_fields, project_set

    try:
        fact, occurrences, evidence = project_set(
            row.get("native_source"), row.get("native_location_set_sha256"))
        expected_fields = candidate_fields(evidence[0])
        expected_claims = [{**o, "qualification_status": "QUALIFIED",
                            "source_evidence_id": e["evidence_id"]}
                           for o, e in zip(occurrences, evidence, strict=True)]
        expected_proof = {
            "kind": "interpro_native", "path": row["native_source"],
            "key": fact["location_set_sha256"], "source": "InterPro",
            "release": occurrences[0]["source_release"], "built": None,
            "entry_sha256": fact["location_set_sha256"], "trait_id": fact["trait_id"],
        }
        _row_members(row)
        if ("interpro_location_id" in row or proof != expected_proof or current != fact
                or row.get("record_path") != fact["record_path"]
                or _row_occurrences(row) != expected_claims or _row_evidence(row) != evidence
                or any(row.get(key) != value for key, value in expected_fields.items())
                or any(row.get(key) != occurrences[0].get(key) for key in
                       ("trait_id", "protein_id", "source_trait_id", "mapping_method", "scope",
                        "coordinate_frame", "evidence_source", "source_release", "sequence_sha256"))
                or row.get("intervals") not in (None, [])
                or row.get("residue_positions") not in (None, [])):
            return ["mismatch:interpro_native_complete_projection"]
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return [f"invalid:interpro_native_complete_projection:{exc}"]
    return []


def _verify_provider_evidence(
    row: dict[str, Any],
    args: argparse.Namespace,
    cache: dict[tuple[str, Path], tuple[dict[str, Any], dict]],
) -> list[str]:
    from pdxk_reference_reuse import is_public_claim, native_reference_for, verify_public

    if _is_native_pdxk_selection(row):
        from pdxk_reference_reuse import verify_private

        evidence = row.get("grounding_evidence") or {}
        try:
            verify_private(
                evidence,
                native_reference_for(evidence),
                source_root=args.pdxk_source_root,
                receipt_root=args.pdxk_receipt_root,
            )
        except (OSError, ValueError) as exc:
            return [f"invalid:pdxk_native_provider:{exc}"]
        return []
    public_evidence = row.get("grounding_evidence") or {}
    if is_public_claim(public_evidence) or is_public_claim(row):
        from qualifying_resolution import verify_selected_resolution_ledger

        try:
            reference = native_reference_for(public_evidence)
            verify_public(public_evidence, reference)
            selected = verify_selected_resolution_ledger(
                args.resolved, evidence=public_evidence, native_reference=reference
            )
            if _canonical_json(selected) != _canonical_json(row):
                raise ValueError("public PDXK row differs from its selected resolution")
        except (OSError, ValueError) as exc:
            return [f"invalid:public_pdxk_resolution:{exc}"]
        return []
    reasons: list[str] = []
    evidence_rows = row.get("provider_evidence")
    if not isinstance(evidence_rows, list) or not evidence_rows:
        return ["missing:provider_evidence"]
    kinds = set()
    for evidence in evidence_rows:
        if not isinstance(evidence, dict):
            reasons.append("invalid:provider_evidence")
            continue
        kind = _clean_text(evidence.get("kind")) or ""
        kinds.add(kind)
        try:
            path = _provider_override(kind, evidence, args)
        except (KeyError, TypeError):
            reasons.append(f"missing:provider_path:{kind}")
            continue
        if not path.is_file():
            reasons.append(f"stale:provider_missing:{kind}")
            continue
        if (kind, path) not in cache:
            reasons.append(f"unsupported:provider_kind:{kind}")
            continue
        current = _provider_projection(kind, evidence, cache, path)
        if current is None:
            reasons.append(f"stale:provider_entry_missing:{kind}")
            continue
        if kind in {"iedb_peptide", "mcsa_native"}:
            observed_digest = current["fact_sha256"]
        elif kind == "interpro_native":
            observed_digest = current["location_set_sha256"]
        elif kind == "uniprot_membership":
            from uniprot_membership_snapshot import membership_entry_sha256

            observed_digest = membership_entry_sha256(current)
        elif kind == "sifts_mapping":
            observed_digest = _sifts_mapping_entry_sha256(current)
        else:
            observed_digest = _value_digest(current)
        if observed_digest != evidence.get("entry_sha256"):
            reasons.append(f"stale:provider_entry_changed:{kind}")
            continue
        if kind == "source_protein_registry" and not _fragment_matches(row, current):
            reasons.append("mismatch:uniprot_fragment")
        if kind == "interpro_native":
            reasons.extend(_native_projection_errors(row, evidence, current))
        if kind == "mcsa_native":
            from mcsa_native_grounding import SOURCE, SOURCE_PATH, SOURCE_RELEASE, contract_errors

            grounding_evidence = row.get("grounding_evidence")
            if (evidence.get("path") != SOURCE_PATH or evidence.get("source") != SOURCE
                    or evidence.get("release") != SOURCE_RELEASE
                    or evidence.get("key") != observed_digest
                    or evidence.get("trait_id") != current["record_semantics"]["identifier"]
                    or row.get("trait_id") != current["record_semantics"]["identifier"]
                    or row.get("record_path") != current["record_path"]
                    or row.get("protein_id") != current["protein_reference"]["protein_id"]
                    or not isinstance(grounding_evidence, dict)
                    or grounding_evidence.get("provider_entry_sha256") != observed_digest):
                reasons.append("mismatch:mcsa_grounding_provider_binding")
            elif contract_errors(grounding_evidence):
                reasons.append("invalid:mcsa_grounding_source_contract")
        if kind == "iedb_peptide":
            from iedb_peptide_grounding import SOURCE, SOURCE_PATH, SOURCE_RELEASE, contract_errors

            grounding_evidence = row.get("grounding_evidence")
            if (evidence.get("path") != SOURCE_PATH or evidence.get("source") != SOURCE
                    or evidence.get("release") != SOURCE_RELEASE
                    or evidence.get("key") != observed_digest
                    or evidence.get("trait_id") != current["record_semantics"]["identifier"]
                    or row.get("trait_id") != current["record_semantics"]["identifier"]
                    or row.get("record_path") != current["record_path"]
                    or row.get("protein_id") != current["protein_reference"]["protein_id"]
                    or not isinstance(grounding_evidence, dict)
                    or grounding_evidence.get("provider_entry_sha256") != observed_digest):
                reasons.append("mismatch:iedb_grounding_provider_binding")
            elif contract_errors(grounding_evidence):
                reasons.append("invalid:iedb_grounding_source_contract")
        if kind in {"residue_frame", "interpro_frame", "interpro_grouped_location"}:
            _, meta = cache[(kind, path)]
            if evidence.get("release") != meta.get("release"):
                reasons.append(f"stale:provider_release_changed:{kind}")
        if kind == "sifts_mapping" and evidence.get("release") != _sifts_provider_release(current):
            reasons.append("stale:provider_release_changed:sifts_mapping")
        if kind == "sifts_mapping":
            try:
                stored_provider_path = _stored_path(str(evidence["path"])).resolve()
            except (KeyError, TypeError):
                reasons.append("missing:provider_path:sifts_mapping")
                continue
            if path != stored_provider_path:
                reasons.append("mismatch:sifts_provider_path_override")
            grounding_evidence = row.get("grounding_evidence")
            if not isinstance(grounding_evidence, dict):
                reasons.append("missing:sifts_grounding_evidence")
                continue
            try:
                evidence_provider_path = _stored_path(
                    str(grounding_evidence["provider_source"])
                ).resolve()
            except (KeyError, TypeError):
                reasons.append("missing:sifts_grounding_provider_source")
                continue
            if evidence_provider_path != stored_provider_path:
                reasons.append("mismatch:sifts_grounding_provider_source")
            if any(
                (
                    grounding_evidence.get("provider_kind") != "SIFTS",
                    grounding_evidence.get("provider_release") != _sifts_provider_release(current),
                    grounding_evidence.get("provider_entry_sha256") != observed_digest,
                    row.get("sifts_mapping_id") != current.get("mapping_id"),
                )
            ):
                reasons.append("mismatch:sifts_grounding_provider_binding")
    if row.get("uniprot_fragment") is not None and "source_protein_registry" not in kinds:
        reasons.append("missing:source_protein_registry_evidence")
    if "protein_registry" not in kinds:
        reasons.append("missing:protein_registry_evidence")
    if (row.get("mapping_method") == "INTERPRO_MATCH"
            and not kinds & {"interpro_frame", "interpro_native"}):
        reasons.append("missing:interpro_evidence")
    if _native_candidate(row) and "interpro_native" not in kinds:
        reasons.append("missing:interpro_native_evidence")
    if row.get("mapping_method") in _UNIPROT_FACT_METHODS and "uniprot_membership" not in kinds:
        reasons.append("missing:uniprot_membership_evidence")
    if row.get("mapping_method") == "SIFTS_RESIDUE_MAPPING" and "sifts_mapping" not in kinds:
        reasons.append("missing:sifts_mapping_evidence")
    native_kind = _native_provider_kind(row)
    if native_kind and native_kind not in kinds:
        reasons.append(f"missing:{native_kind}_evidence")
    return sorted(set(reasons))


def _authoritative_example(row: dict[str, Any]) -> dict[str, Any]:
    occurrences = _row_occurrences(row)
    example: dict[str, Any] = {
        "protein_id": row["protein_id"],
        "protein_label": row["protein_label"],
        "taxon_id": row["taxon_id"],
        "taxon_label": row["taxon_label"],
        "sequence_length": row["sequence_length"],
        "reviewed": row["reviewed"],
        "sequence_sha256": row["sequence_sha256"],
        "uniprot_release": row["uniprot_release"],
        "source": "UNIPROT_GROUNDING",
        "qualification_status": "QUALIFIED",
        "trait_occurrences": copy.deepcopy(occurrences),
    }
    example["coordinate_status"] = coordinate_status(example, occurrences[0]["trait_id"])
    if row.get("sequence_version") is not None:
        example["sequence_version"] = row["sequence_version"]
    return example


def _distinct_interpro_occurrences(left: dict, right: dict) -> bool:
    """Allow separate, non-overlapping source matches in one unchanged frame.

    Provider/evidence replay remains mandatory in promotion. This is not permission
    to overwrite a qualified claim, combine fragments, or change its sequence frame.
    """
    if any(
        occurrence.get("qualification_status") != "QUALIFIED"
        or occurrence.get("scope") != "LOCALIZED"
        or occurrence.get("mapping_method") != "INTERPRO_MATCH"
        or not occurrence.get("source_evidence_id")
        or occurrence.get("residue_positions")
        for occurrence in (left, right)
    ):
        return False
    if left["source_evidence_id"] == right["source_evidence_id"]:
        return False
    context = (
        "trait_id", "protein_id", "sequence_sha256", "coordinate_frame",
        "source_trait_id", "inheritance_path", "evidence_source", "source_release",
    )
    if any(left.get(key) != right.get(key) for key in context):
        return False
    left_intervals, left_errors = _normalise_intervals(left.get("intervals"))
    right_intervals, right_errors = _normalise_intervals(right.get("intervals"))
    if left_errors or right_errors or not left_intervals or not right_intervals:
        return False
    return all(
        first["end"] < second["start"] or second["end"] < first["start"]
        for first in left_intervals for second in right_intervals
    )


def _merge_qualified_example(existing: dict, authoritative: dict) -> tuple[dict, bool]:
    if existing.get("sequence"):
        existing_sha = hashlib.sha256(str(existing["sequence"]).encode("ascii")).hexdigest()
        if existing_sha != authoritative["sequence_sha256"]:
            raise GroundingError("mismatch:existing_inline_sequence")
    merged = copy.deepcopy(existing)
    original_source = merged.get("source")
    for key, value in authoritative.items():
        if key not in {"source", "trait_occurrences", "coordinate_status"}:
            merged[key] = value
    merged["source"] = original_source or authoritative["source"]
    occurrences = merged.get("trait_occurrences") or []
    if not isinstance(occurrences, list):
        raise GroundingError("invalid:existing_trait_occurrences")
    wanted_set = authoritative["trait_occurrences"]
    if (not isinstance(wanted_set, list) or not wanted_set
            or any(not isinstance(o, dict) for o in wanted_set)):
        raise GroundingError("invalid:authoritative_trait_occurrences")
    wanted = wanted_set[0]
    if any((o.get("trait_id"), o.get("protein_id")) !=
           (wanted.get("trait_id"), wanted.get("protein_id")) for o in wanted_set):
        raise GroundingError("invalid:mixed_authoritative_trait_protein")
    if len(wanted_set) > 1:
        keys = [o.get("source_evidence_id") for o in wanted_set]
        if any(not isinstance(key, str) or not key for key in keys) or len(set(keys)) != len(keys):
            raise GroundingError("invalid:duplicate_authoritative_trait_occurrence")
    matching = [
        index
        for index, occurrence in enumerate(occurrences)
        if isinstance(occurrence, dict)
        and occurrence.get("trait_id") == wanted.get("trait_id")
        and occurrence.get("protein_id") == wanted.get("protein_id")
    ]
    identities = [
        occurrences[index].get("source_evidence_id") or _value_digest(occurrences[index])
        for index in matching
    ]
    if len(identities) != len(set(identities)):
        raise GroundingError("invalid:duplicate_existing_trait_occurrence")
    if len(wanted_set) > 1 and matching:
        current_set = [occurrences[index] for index in matching]
        # Replaying the same complete set must preserve the record's original order.
        if Counter(map(_value_digest, current_set)) != Counter(map(_value_digest, wanted_set)):
            if any(o.get("qualification_status") == "QUALIFIED" for o in current_set):
                raise GroundingError("conflict:different_qualified_trait_occurrence")
            first = matching[0]
            occurrences = [o for index, o in enumerate(occurrences) if index not in matching]
            occurrences[first:first] = copy.deepcopy(wanted_set)
    elif any(occurrences[index] == wanted for index in matching):
        pass  # Idempotent replay, including a record with several distinct matches.
    elif len(matching) == 1 and occurrences[matching[0]].get("qualification_status") != "QUALIFIED":
        index = matching[0]
        occurrences[index] = wanted
    elif matching:
        if not all(_distinct_interpro_occurrences(occurrences[index], wanted) for index in matching):
            raise GroundingError("conflict:different_qualified_trait_occurrence")
        occurrences.append(wanted)
    else:
        occurrences.extend(copy.deepcopy(wanted_set))
    merged["trait_occurrences"] = occurrences
    # Recheck explicit labels on replay, but leave an unchanged legacy omission intact.
    if "coordinate_status" in existing or merged != existing:
        merged["coordinate_status"] = coordinate_status(merged, wanted["trait_id"])
    return merged, merged != existing


def _install_example(record: dict, row: dict[str, Any]) -> tuple[dict, bool]:
    examples = record.get("canonical_examples") or []
    if not isinstance(examples, list):
        raise GroundingError("invalid:canonical_examples_not_a_list")
    authoritative = _authoritative_example(row)
    matching = [
        index
        for index, example in enumerate(examples)
        if isinstance(example, dict) and example.get("protein_id") == row["protein_id"]
    ]
    if len(matching) > 1:
        raise GroundingError("invalid:duplicate_existing_protein_example")
    changed = False
    if matching:
        index = matching[0]
        examples[index], changed = _merge_qualified_example(examples[index], authoritative)
    else:
        examples.append(authoritative)
        changed = True
    updated = dict(record)
    updated["canonical_examples"] = examples
    return updated, changed


def _replace_examples_block(text: str, record: dict) -> str:
    block = yaml.safe_dump(
        {"canonical_examples": record["canonical_examples"]},
        sort_keys=False,
        allow_unicode=True,
        width=100,
    )
    return replace_block(text, "canonical_examples", block)


def _strict_errors_for_text(text: str) -> list[dict]:
    """Run the same closed-schema gate as the atomic writer during batch preflight."""
    from validate_strict import validate_one

    descriptor, temporary_name = tempfile.mkstemp(suffix=".yaml")
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
        return validate_one(temporary)
    finally:
        temporary.unlink(missing_ok=True)


def _semantic_registry(path: Path, *, fetch_staging: bool = False) -> dict[str, dict[str, Any]]:
    """Load the registry through the grounding validator, refusing registry findings."""
    from validate_uniprot_grounding import load_registry

    registry, findings = load_registry(path, fetch_staging=fetch_staging)
    if findings:
        detail = "; ".join(f"{finding.code}: {finding.message}" for finding in findings[:3])
        raise GroundingError(f"semantic registry validation rejected preflight: {detail}")
    return registry


def _semantic_registry_bytes(raw: bytes, path: Path) -> dict[str, dict[str, Any]]:
    """Validate a fetch-verifier ProteinReference image without reopening its path."""

    from validate_uniprot_grounding import validate_protein_reference

    registry: dict[str, dict[str, Any]] = {}
    findings = []
    for line_number, row in enumerate(_read_verified_jsonl(raw, source=path), 1):
        findings.extend(
            validate_protein_reference(row, path=path, line=line_number, fetch_staging=True)
        )
        protein_id = row.get("protein_id")
        if not isinstance(protein_id, str):
            continue
        if protein_id in registry:
            raise GroundingError(
                f"semantic registry validation rejected duplicate protein_id: {protein_id}"
            )
        registry[protein_id] = row
    if findings:
        detail = "; ".join(f"{finding.code}: {finding.message}" for finding in findings[:3])
        raise GroundingError(f"semantic registry validation rejected preflight: {detail}")
    return registry


def _membership_rows_from_bytes(raw: bytes, path: Path) -> list[dict[str, Any]]:
    """Validate a fetch-verifier membership image without reopening its path."""

    from uniprot_membership_snapshot import MembershipSnapshotError, merge_memberships

    rows = _read_verified_jsonl(raw, source=path)
    try:
        normalized = merge_memberships(rows)
    except MembershipSnapshotError as exc:
        raise GroundingError(f"invalid UniProt membership registry: {exc}") from exc
    if normalized != rows:
        raise GroundingError("verified UniProt membership registry is not canonically ordered")
    return normalized


def _semantic_evidence_registry(path: Path, *, registry=None, **verification) -> dict[str, dict[str, Any]]:
    """Load content-addressed source evidence and refuse every registry finding."""
    from validate_uniprot_grounding import load_evidence_registry

    evidence, findings = load_evidence_registry(path, registry=registry, **verification)
    if findings:
        detail = "; ".join(f"{finding.code}: {finding.message}" for finding in findings[:3])
        raise GroundingError(f"semantic evidence validation rejected preflight: {detail}")
    return evidence


def _artifact_digest(path: Path) -> str | None:
    """Return a content digest, distinguishing a missing durable artifact.

    A sharded ``.jsonl.d`` registry is hashed by its logical digest, the sha256 of
    its shards joined in name order, which equals the flat file it replaced.  That
    digest is returned only after the listing, every row's placement, order and
    canonical form, and the manifest verify, so a torn or hand-edited directory is
    refused rather than hashed.  A flat path whose sharded twin exists is refused the
    same way (#801).
    """

    twin = layout.legacy_twin(path)
    if layout.is_sharded(path) or (
        twin is not None and layout.is_sharded(twin) and os.path.lexists(twin)
    ):
        try:
            return layout.sharded_digest(path)
        except layout.RegistryLayoutError as exc:
            raise GroundingError(f"durable registry layout rejected: {exc}") from exc
    if not path.exists():
        return None
    if not path.is_file():
        raise GroundingError(f"durable registry path is not a file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_durable_registry(path: Path) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Load one optional durable ProteinReference registry from a stable snapshot."""

    before = _artifact_digest(path)
    if before is None:
        return {}, None
    registry = _semantic_registry(path)
    after = _artifact_digest(path)
    if before != after:
        raise GroundingError(f"durable protein registry changed during preflight: {path}")
    return registry, before


def _refuse_missing_protected_registry(path: Path, kind: str) -> None:
    """Refuse a fresh start for a missing evidence or bindings registry in production.

    Reading an absent registry as empty is only for scratch fixture paths.  Under
    ``data/grounding`` it means a lost or unmigrated registry, and promoting over it
    would silently drop every durable row.
    """

    if _path_is_under(path, PROTECTED_GROUNDING_ROOT):
        raise GroundingError(
            f"durable {kind} registry missing under data/grounding: {path}; restore it from "
            "git -- the sharded layout is created only by just migrate-grounding-registries"
        )


def _load_durable_evidence_registry(
    path: Path,
    *,
    registry=None,
    **verification,
) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Load one optional durable GroundingEvidence registry from a stable snapshot."""

    before = _artifact_digest(path)
    if before is None:
        _refuse_missing_protected_registry(path, "evidence")
        return {}, None
    evidence = _semantic_evidence_registry(path, registry=registry, **verification)
    after = _artifact_digest(path)
    if before != after:
        raise GroundingError(f"durable evidence registry changed during preflight: {path}")
    return evidence, before


def _load_durable_qualified_record_bindings(
    path: Path,
    durable_evidence: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], str | None]:
    """Load the complete evidence-to-record receipt registry from a stable image.

    A missing registry is acceptable only for an empty durable evidence registry.  The
    receipt file is intentionally not inferred from trait records: doing so would turn
    the historical unreceipted state into an implicit bypass of the new gate.
    """

    from qualifying_resolution import binding_fields

    before = _artifact_digest(path)
    if before is None:
        _refuse_missing_protected_registry(path, "qualified-record binding")
        if durable_evidence:
            raise GroundingError(
                "durable qualified-record binding registry is missing while durable "
                f"evidence contains {len(durable_evidence):,} row(s): {path}"
            )
        return {}, None

    bindings: dict[str, dict[str, Any]] = {}
    image = layout.read_registry(path)
    if image.issues:
        issue = image.issues[0]
        where = f"{issue.file}:{issue.line}" if issue.line else str(issue.file)
        raise GroundingError(f"{where}: {issue.code}: {issue.message}")
    if image.logical_sha256 != before:
        raise GroundingError(
            f"durable qualified-record binding registry changed during preflight: {path}"
        )
    for source, line_number, line in image.lines:
        if not line.strip():
            continue
        try:
            binding = json.loads(line)
        except json.JSONDecodeError as exc:
            raise GroundingError(
                f"{source}:{line_number}: invalid qualified-record binding JSON: {exc}"
            ) from exc
        if not isinstance(binding, dict):
            raise GroundingError(
                f"{source}:{line_number}: qualified-record binding is not an object"
            )
        fields = set(binding)
        expected_fields = binding_fields(binding.get("schema_version"))
        if fields != expected_fields:
            missing = sorted(expected_fields - fields)
            extra = sorted(fields - expected_fields)
            raise GroundingError(
                f"{source}:{line_number}: qualified-record binding schema mismatch; "
                f"missing={missing}, extra={extra}"
            )
        if type(binding.get("schema_version")) is not int or binding["schema_version"] not in (1, 2):
            raise GroundingError(
                f"{source}:{line_number}: qualified-record binding schema_version must be 1 or 2"
            )
        evidence_id = binding.get("evidence_id")
        if (
            not isinstance(evidence_id, str)
            or re.fullmatch(r"ug-evidence:[0-9a-f]{64}", evidence_id) is None
        ):
            raise GroundingError(
                f"{source}:{line_number}: invalid qualified-record binding evidence_id"
            )
        if evidence_id in bindings:
            raise GroundingError(
                f"{source}:{line_number}: duplicate qualified-record binding for {evidence_id}"
            )
        for field_name in ("candidate_id", "trait_id", "record_path"):
            if _clean_text(binding.get(field_name)) is None:
                raise GroundingError(
                    f"{source}:{line_number}: qualified-record binding lacks {field_name}"
                )
        for field_name in ("record_sha256", "content_gate_digest"):
            value = binding.get(field_name)
            if not isinstance(value, str) or _SHA256.fullmatch(value) is None:
                raise GroundingError(
                    f"{source}:{line_number}: qualified-record binding has invalid {field_name}"
                )
        projection = binding.get("content_gate_projection")
        if not isinstance(projection, dict):
            raise GroundingError(
                f"{source}:{line_number}: content_gate_projection is not an object"
            )
        if binding["content_gate_digest"] != _value_digest(projection):
            raise GroundingError(
                f"{source}:{line_number}: tampered qualified-record content-gate digest "
                f"for {evidence_id}"
            )
        bindings[evidence_id] = binding

    missing = sorted(set(durable_evidence) - set(bindings))
    extra = sorted(set(bindings) - set(durable_evidence))
    if missing or extra:
        raise GroundingError(
            "durable qualified-record bindings do not exactly cover durable evidence; "
            f"missing={missing[:5]}, extra={extra[:5]}"
        )
    after = _artifact_digest(path)
    if before != after:
        raise GroundingError(
            f"durable qualified-record binding registry changed during preflight: {path}"
        )
    return bindings, before


def _same_json_value(left: Any, right: Any) -> bool:
    return _canonical_json(left) == _canonical_json(right)


def _content_gate_candidate_projection(row: dict[str, Any]) -> dict[str, Any]:
    """Project exactly the candidate facts consumed by the current content gate."""

    projection = {
        field_name: copy.deepcopy(row.get(field_name))
        for field_name in _CONTENT_GATE_CANDIDATE_FIELDS
    }
    projection["intervals"] = projection.get("intervals") or []
    return projection


def _durable_gate_candidate(
    binding: dict[str, Any],
    evidence: dict[str, Any],
    protein_registry: dict[str, dict[str, Any]],
    *,
    binding_resolution_ledger: Path | None = None,
    binding_approval_ledger: Path | None = None,
    binding_approval_sha256: str | None = None,
) -> dict[str, Any]:
    """Reconstruct gate inputs from durable facts, never from mutable receipt claims."""

    protein_id = _clean_text(evidence.get("protein_id")) or ""
    reference = protein_registry.get(protein_id)
    if reference is None:
        raise GroundingError(
            f"{binding['evidence_id']}: qualified-record binding lacks ProteinReference "
            f"{protein_id!r}"
        )
    stored_projection = binding.get("content_gate_projection")
    stored_candidate = (
        stored_projection.get("candidate") if isinstance(stored_projection, dict) else None
    )
    if not isinstance(stored_candidate, dict):
        raise GroundingError(
            f"{binding['evidence_id']}: qualified-record binding lacks a gate candidate"
        )
    if evidence.get("sequence_sha256") != reference.get("sequence_sha256"):
        raise GroundingError(
            f"{binding['evidence_id']}: evidence and ProteinReference checksum mismatch"
        )
    intervals = evidence.get("intervals")
    if isinstance(intervals, list) and all(isinstance(item, dict) for item in intervals):
        # Sequence assertions remain in the evidence; the producer identity hashes coordinates.
        intervals = [
            {key: value for key, value in item.items() if key != "expected_sequence"}
            for item in intervals
        ]
    sifts_mapping_id = evidence.get("sifts_mapping_id")
    if (
        intervals is None
        and evidence.get("mapping_method") == "INTERPRO_MATCH"
        and evidence.get("scope") == "WHOLE_PROTEIN"
    ):
        # The occurrence has no interval claim. Its provider entry hashes the native
        # match intervals, independently authenticating this part of the projection.
        intervals = stored_candidate.get("intervals")
    from qualifying_resolution import pdxk_binding_coordinates

    try:
        site = pdxk_binding_coordinates(
            binding,
            evidence,
            reference,
            ledger=binding_resolution_ledger,
            approval_ledger=binding_approval_ledger,
            approval_sha256=binding_approval_sha256,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise GroundingError(f"{binding['evidence_id']}: {exc}") from exc
    if site is not None:
        intervals, sifts_mapping_id = site
    if evidence.get("mapping_method") == "SIFTS_RESIDUE_MAPPING" and not sifts_mapping_id:
        raise GroundingError(
            f"{binding['evidence_id']}: cannot reconstruct the original SIFTS producer mapping ID"
        )
    normalized_intervals, interval_reasons = _normalise_intervals(intervals)
    if interval_reasons or normalized_intervals != (intervals or []):
        raise GroundingError(
            f"{binding['evidence_id']}: qualified-record binding has non-canonical intervals"
        )
    sequence_length = reference.get("sequence_length")
    if (
        isinstance(sequence_length, bool)
        or not isinstance(sequence_length, int)
        or sequence_length < 1
        or any(
            interval["start"] < 1
            or interval["end"] < interval["start"]
            or interval["end"] > sequence_length
            for interval in normalized_intervals
        )
    ):
        raise GroundingError(
            f"{binding['evidence_id']}: qualified-record binding intervals exceed the "
            "durable ProteinReference"
        )
    identity = {
        **evidence,
        "uniprot_release": reference.get("uniprot_release"),
        "intervals": normalized_intervals,
        "sifts_mapping_id": sifts_mapping_id,
    }
    from interpro_native_grounding import is_native_source

    if is_native_source(evidence.get("provider_source")):
        from interpro_native_grounding import candidate_fields

        try:
            identity.update(candidate_fields(evidence))
            identity["intervals"] = []
            identity["residue_positions"] = []
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise GroundingError(f"native durable candidate cannot be replayed: {exc}") from exc
    expected_candidate_id = derive_candidate_id(identity)
    if binding["candidate_id"] != expected_candidate_id:
        raise GroundingError(
            f"{binding['evidence_id']}: qualified-record binding candidate_id does not "
            "match its durable scientific identity"
        )
    if evidence.get("mapping_method") == "INTERPRO_MATCH" and not is_native_source(evidence.get("provider_source")):
        # The flat frame and the selected grouped location both hash their
        # normalized coordinates. The grouped locator also binds the protein and signature.
        if _value_digest(normalized_intervals) != evidence.get("provider_entry_sha256"):
            raise GroundingError(
                f"{binding['evidence_id']}: candidate intervals differ from the native InterPro provider entry"
            )
        location_id = evidence.get("interpro_location_id")
        if location_id is not None and location_id != derive_interpro_location_id(
            protein_id, evidence.get("source_trait_id") or "", normalized_intervals
        ):
            raise GroundingError(
                f"{binding['evidence_id']}: InterPro location ID differs from its protein, source trait, and intervals"
            )
    return {
        "candidate_id": binding["candidate_id"],
        "trait_id": evidence.get("trait_id"),
        "source_trait_id": evidence.get("source_trait_id"),
        "mapping_method": evidence.get("mapping_method"),
        "scope": evidence.get("scope"),
        "sequence_length": sequence_length,
        "intervals": copy.deepcopy(normalized_intervals),
    }


def _content_gate_projection(
    gate: RecordContentGate,
    record: dict[str, Any],
    candidate: dict[str, Any],
    args: argparse.Namespace,
) -> tuple[dict[str, Any], list[Any]]:
    """Return the reviewable, digestable result of one current pinned-gate replay."""

    try:
        findings = [*gate.evaluate(record), *gate.evaluate_candidate(record, candidate)]
    except ContentGateError as exc:
        raise GroundingError(
            f"{record.get('identifier')}: record-content source replay failed closed: {exc}"
        ) from exc
    projection = {
        "schema_version": 1,
        "policy": {
            "hard_severity": CONTENT_GATE_HARD,
            "hard_codes": sorted(CONTENT_GATE_HARD_CODES),
        },
        "source_artifact_sha256": {
            "interpro_xml": args.interpro_xml_sha256,
            "pfam_clans": args.pfam_clans_sha256,
            "pfam_types": args.pfam_types_sha256,
            "panther_classifications": args.panther_classifications_sha256,
        },
        "record_identifier": record.get("identifier"),
        "candidate": _content_gate_candidate_projection(candidate),
        "findings": [finding.as_dict() for finding in findings],
    }
    return projection, findings


def _qualified_record_binding(
    *,
    evidence_id: str,
    candidate_id: str,
    trait_id: str,
    record_path: Path,
    record_sha256: str,
    content_gate_projection: dict[str, Any],
    selected_candidate_id: str | None = None,
    selected_resolution_digest: str | None = None,
    selected_approval: dict | None = None,
) -> dict[str, Any]:
    supplied = (selected_candidate_id, selected_resolution_digest, selected_approval)
    if any(value is not None for value in supplied) and any(value is None for value in supplied):
        raise GroundingError(
            "release reuse requires the original selected identity, resolution digest and approval"
        )

    if selected_approval is not None:
        from qualifying_resolution import validate_approval_commitment

        try:
            validate_approval_commitment(selected_approval)
        except ValueError as exc:
            raise GroundingError(str(exc)) from exc
    selected = (
        {
            "selected_candidate_id": selected_candidate_id,
            "selected_resolution_digest": selected_resolution_digest,
            "selected_approval": selected_approval,
        }
        if selected_candidate_id is not None
        else {}
    )
    return {
        "schema_version": 2 if selected else 1,
        **selected,
        "evidence_id": evidence_id,
        "candidate_id": candidate_id,
        "trait_id": trait_id,
        "record_path": _display_path(record_path),
        "record_sha256": record_sha256,
        "content_gate_projection": content_gate_projection,
        "content_gate_digest": _value_digest(content_gate_projection),
    }


def _load_membership_rows(path: Path, *, required: bool) -> list[dict[str, Any]]:
    """Load a strict membership snapshot, optionally treating absence as empty."""

    if not path.exists() and not required:
        return []
    try:
        from uniprot_membership_snapshot import MembershipSnapshotError, load_memberships

        return load_memberships(path)
    except MembershipSnapshotError as exc:
        raise GroundingError(f"invalid UniProt membership registry: {exc}") from exc


def _load_durable_memberships(
    path: Path,
) -> tuple[list[dict[str, Any]], str | None]:
    """Load an optional durable membership snapshot from a stable file image."""

    before = _artifact_digest(path)
    if before is None:
        return [], None
    memberships = _load_membership_rows(path, required=True)
    after = _artifact_digest(path)
    if before != after:
        raise GroundingError(f"durable membership registry changed during preflight: {path}")
    return memberships, before


def _validate_registry_mapping(registry: dict[str, dict[str, Any]], path: Path) -> None:
    """Strictly validate a complete merged ProteinReference mapping in memory."""

    from validate_uniprot_grounding import validate_protein_reference

    findings: list[Any] = []
    for line_number, protein_id in enumerate(sorted(registry), 1):
        reference = registry[protein_id]
        if reference.get("protein_id") != protein_id:
            raise GroundingError(
                f"durable ProteinReference key {protein_id!r} disagrees with its row"
            )
        findings.extend(validate_protein_reference(reference, path=path, line=line_number))
    if findings:
        detail = "; ".join(f"{finding.code}: {finding.message}" for finding in findings[:3])
        raise GroundingError(f"merged durable protein registry is invalid: {detail}")


def _validate_evidence_mapping(evidence_registry: dict[str, dict[str, Any]], path: Path, *, registry=None, **verification) -> None:
    """Strictly validate a complete merged GroundingEvidence mapping in memory."""

    from validate_uniprot_grounding import validate_grounding_evidence

    findings: list[Any] = []
    for line_number, evidence_id in enumerate(sorted(evidence_registry), 1):
        evidence = evidence_registry[evidence_id]
        if evidence.get("evidence_id") != evidence_id:
            raise GroundingError(
                f"durable GroundingEvidence key {evidence_id!r} disagrees with its row"
            )
        reference = (registry or {}).get(evidence.get("protein_id"))
        findings.extend(validate_grounding_evidence(evidence, path=path, line=line_number, reference=reference, **verification))
    if findings:
        detail = "; ".join(f"{finding.code}: {finding.message}" for finding in findings[:3])
        raise GroundingError(f"merged durable evidence registry is invalid: {detail}")


def _validate_registry_links(
    registry: dict[str, dict[str, Any]],
    evidence_registry: dict[str, dict[str, Any]],
) -> None:
    """Require every durable evidence row to bind to the same durable sequence."""

    errors: list[str] = []
    for evidence_id in sorted(evidence_registry):
        evidence = evidence_registry[evidence_id]
        protein_id = _clean_text(evidence.get("protein_id")) or ""
        reference = registry.get(protein_id)
        if reference is None:
            errors.append(f"{evidence_id}: missing ProteinReference {protein_id!r}")
        elif evidence.get("sequence_sha256") != reference.get("sequence_sha256"):
            errors.append(f"{evidence_id}: ProteinReference sequence_sha256 mismatch")
    if errors:
        raise GroundingError(
            "merged durable registries have broken cross-references: " + "; ".join(errors[:3])
        )


def _selected_registry_rows(
    selected: list[dict[str, Any]],
    staging_registry: dict[str, dict[str, Any]],
    staging_evidence: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Project only explicitly approved references and evidence from staging."""

    references: dict[str, dict[str, Any]] = {}
    evidence_rows: dict[str, dict[str, Any]] = {}
    for row in selected:
        candidate_id = str(row["candidate_id"])
        protein_id = _clean_text(row.get("protein_id")) or ""
        reference = staging_registry.get(protein_id)
        if reference is None:
            raise GroundingError(
                f"{candidate_id}: selected protein {protein_id!r} is absent from staging registry"
            )
        expected_reference_digest = _clean_text(row.get("protein_reference_sha256"))
        observed_reference_digest = _value_digest(reference)
        if expected_reference_digest != observed_reference_digest:
            raise GroundingError(
                f"{candidate_id}: staging ProteinReference differs from reviewed resolution"
            )
        previous_reference = references.get(protein_id)
        if previous_reference is not None and previous_reference != reference:
            raise GroundingError(f"conflicting selected ProteinReference rows for {protein_id}")
        references[protein_id] = reference

        for occurrence, embedded_evidence in _row_members(row):
            evidence_id = _clean_text(occurrence.get("source_evidence_id"))
            if not evidence_id:
                raise GroundingError(f"{candidate_id}: selected occurrence lacks source_evidence_id")
            evidence = staging_evidence.get(evidence_id)
            if evidence is None:
                raise GroundingError(
                    f"{candidate_id}: source evidence {evidence_id!r} is absent from staging registry"
                )
            if not isinstance(embedded_evidence, dict) or embedded_evidence != evidence:
                raise GroundingError(
                    f"{candidate_id}: staging GroundingEvidence differs from reviewed resolution"
                )
            previous_evidence = evidence_rows.get(evidence_id)
            if previous_evidence is not None and previous_evidence != evidence:
                raise GroundingError(f"conflicting selected GroundingEvidence rows for {evidence_id}")
            evidence_rows[evidence_id] = evidence
    return references, evidence_rows


def _record_has_inheritance(record: dict[str, Any]) -> bool:
    """Whether any example occurrence in a record claims an inheritance_path."""

    for example in record.get("canonical_examples") or []:
        if not isinstance(example, dict):
            continue
        for occurrence in example.get("trait_occurrences") or []:
            if isinstance(occurrence, dict) and occurrence.get("inheritance_path"):
                return True
    return False


def _merged_go_edges(
    selected: list[dict[str, Any]], edges_path: Path, obo_path: Path
) -> tuple[list[dict[str, str]], str, str | None, bool]:
    """Prove each selected GO true-path edge in the local GO release and merge it (#1002)."""

    from go_true_path import dump_edges, load_edges, merge_edges

    paths = [
        [str(term) for term in row["inheritance_path"]]
        for row in selected
        if row.get("mapping_method") == "SOURCE_ANNOTATION"
        and str(row.get("trait_id") or "").startswith("GO:")
        and row.get("source_trait_id") != row.get("trait_id")
        and isinstance(row.get("inheritance_path"), list)
    ]
    if not paths:
        return [], "", None, False
    # Digest before reading and re-check after the slow OBO parse, like the other
    # durable registries, so a concurrent install is never silently overwritten (#1040).
    digest = _artifact_digest(edges_path)
    try:
        existing = load_edges(edges_path)
        release = load_go_obo(obo_path.resolve())
        tracked = {(row["child"], row["parent"]): row for row in existing}
        new_rows = []
        for edge in (edge for path in paths for edge in release.edge_rows(path)):
            kept = tracked.get((edge["child"], edge["parent"]))
            if kept is None:
                new_rows.append(edge)
            elif kept["relation"] != edge["relation"]:
                raise GoTruePathError(
                    f"tracked {kept['relation']} edge {edge['child']} -> {edge['parent']} "
                    f"({kept['go_release']}) is {edge['relation']} in {release.release}"
                )
            # Otherwise the tracked row, proven by its own release, still holds in this
            # one; it keeps its provenance rather than conflicting on a re-fetch (#1039).
        merged = merge_edges(existing, new_rows)
        text = dump_edges(merged)
    except GoTruePathError as exc:
        raise GroundingError(f"GO true-path edges rejected preflight: {exc}") from exc
    if _artifact_digest(edges_path) != digest:
        raise GroundingError(f"durable GO true-path edges changed during preflight: {edges_path}")
    return merged, text, digest, digest != _text_digest(text)


def _verify_uniprot_fact_receipt(args: argparse.Namespace, selected: list[dict[str, Any]]) -> None:
    """Admit UniProt-lane ComplexPortal/Rhea/GO facts only from a verified fetch receipt."""

    needing = sorted(
        str(row["candidate_id"])
        for row in selected
        if row.get("mapping_method") in _UNIPROT_FACT_METHODS
        and str(row.get("source_trait_id") or "").split(":", 1)[0]
        in _UNIPROT_RECEIPT_REQUIRED_NAMESPACES
    )
    if not needing and args.fetch_request_plan is None and args.fetch_receipt is None:
        return
    if args.fetch_request_plan is None or args.fetch_receipt is None:
        if not needing:
            raise GroundingError("provide --fetch-request-plan and --fetch-receipt together")
        raise GroundingError(
            f"{len(needing)} UniProt-lane ComplexPortal/Rhea/GO fact(s) need "
            "--fetch-request-plan and --fetch-receipt: the lane is admitted only from a "
            "verified UniProt fetch receipt"
        )
    from fetch_uniprot_registry import RegistryBuildError, verify_fetch_receipt

    try:
        verified = verify_fetch_receipt(
            receipt_path=args.fetch_receipt.resolve(),
            request_plan_path=args.fetch_request_plan.resolve(),
        )
    except (RegistryBuildError, OSError) as exc:
        raise GroundingError(f"UniProt fetch receipt does not verify: {exc}") from exc
    mode = verified.request_plan.get("acquisition_mode")
    if mode != "UNIPROT_REST" and not args.allow_offline_uniprot_fixture:
        raise GroundingError(
            f"UniProt-lane facts need a network UNIPROT_REST fetch receipt, not {mode!r}"
        )
    fetched = _semantic_registry_bytes(verified.protein_registry_jsonl_bytes, args.fetch_receipt)
    for row in selected:
        if not _fragment_matches(row, fetched.get(row["protein_id"], {})):
            raise GroundingError(f"{row['candidate_id']}: mismatch:uniprot_fragment in verified fetch")
    if needing and args.membership_registry.resolve().read_bytes() != verified.membership_registry_jsonl_bytes:
        raise GroundingError(
            "staging membership registry is not the fetch output its receipt binds"
        )


def _require_installed_uniprot_facts(
    selected: list[dict[str, Any]],
    references: dict[str, dict[str, Any]],
    merged_memberships: list[dict[str, Any]],
) -> None:
    """Every UniProt-fact occurrence must find its exact fact in what is installed (#976)."""

    from uniprot_membership_snapshot import MembershipSnapshotError, find_exact_membership

    for row in selected:
        if row.get("mapping_method") not in _UNIPROT_FACT_METHODS:
            continue
        reference = references.get(str(row["protein_id"]))
        try:
            fact = (
                find_exact_membership(
                    merged_memberships,
                    protein_id=str(row["protein_id"]),
                    source_trait_id=str(row.get("source_trait_id") or ""),
                    uniprot_release=reference["uniprot_release"],
                    sequence_sha256=reference["sequence_sha256"],
                )
                if reference
                else None
            )
        except MembershipSnapshotError as exc:
            raise GroundingError(f"{row['candidate_id']}: ambiguous installed fact: {exc}") from exc
        if fact is None:
            raise GroundingError(
                f"{row['candidate_id']}: no exact UniProt fact in the merged membership registry"
            )


def _selected_membership_rows(
    selected: list[dict[str, Any]],
    references: dict[str, dict[str, Any]],
    staging_memberships: list[dict[str, Any]],
    durable_path: Path,
) -> list[dict[str, Any]]:
    """Select exact reviewed membership facts and verify their evidence binding."""

    from uniprot_membership_snapshot import (
        MembershipSnapshotError,
        find_exact_membership,
        membership_entry_sha256,
        merge_memberships,
    )

    selected_memberships: list[dict[str, Any]] = []
    for row in selected:
        if row.get("mapping_method") not in _UNIPROT_FACT_METHODS:
            continue
        candidate_id = str(row["candidate_id"])
        protein_id = str(row["protein_id"])
        source_trait_id = str(row.get("source_trait_id") or "")
        reference = references.get(protein_id)
        if reference is None:
            raise GroundingError(
                f"{candidate_id}: membership promotion lacks selected ProteinReference"
            )
        try:
            membership = find_exact_membership(
                staging_memberships,
                protein_id=protein_id,
                source_trait_id=source_trait_id,
                uniprot_release=reference["uniprot_release"],
                sequence_sha256=reference["sequence_sha256"],
            )
        except MembershipSnapshotError as exc:
            raise GroundingError(f"{candidate_id}: ambiguous staging membership: {exc}") from exc
        if membership is None:
            raise GroundingError(f"{candidate_id}: exact staging membership disappeared")
        grounding_evidence = row.get("grounding_evidence")
        expected_provider_source = _display_path(durable_path)
        expected_entry_sha = membership_entry_sha256(membership)
        if not isinstance(grounding_evidence, dict) or any(
            (
                grounding_evidence.get("mapping_method") != row.get("mapping_method"),
                grounding_evidence.get("scope") != "WHOLE_PROTEIN",
                grounding_evidence.get("evidence_source") != "UniProtKB",
                grounding_evidence.get("source_release") != membership["uniprot_release"],
                grounding_evidence.get("provider_kind") != "UNIPROT",
                grounding_evidence.get("provider_source") != expected_provider_source,
                grounding_evidence.get("provider_release") != membership["uniprot_release"],
                grounding_evidence.get("provider_entry_sha256") != expected_entry_sha,
            )
        ):
            raise GroundingError(
                f"{candidate_id}: membership GroundingEvidence provider binding changed"
            )
        selected_memberships.append(membership)
    try:
        return merge_memberships(selected_memberships)
    except MembershipSnapshotError as exc:
        raise GroundingError(f"selected membership rows conflict: {exc}") from exc


def _merge_registry_rows(
    existing: dict[str, dict[str, Any]],
    additions: dict[str, dict[str, Any]],
    *,
    kind: str,
) -> dict[str, dict[str, Any]]:
    """Merge immutable reviewed rows, rejecting any same-key content conflict."""

    merged = dict(existing)
    for key in sorted(additions):
        row = additions[key]
        previous = merged.get(key)
        if previous is not None and previous != row:
            raise GroundingError(f"conflict: durable {kind} already has different row for {key}")
        merged[key] = row
    return merged


def _same_protein_reference_except_release(
    first: dict[str, Any], second: dict[str, Any]
) -> bool:
    """Return true when two ProteinReference rows only disagree on UniProt release."""

    return {
        key: value for key, value in first.items() if key != "uniprot_release"
    } == {key: value for key, value in second.items() if key != "uniprot_release"}


def _is_native_pdxk_selection(row: dict[str, Any]) -> bool:
    from pdxk_verified_receipt import PROVIDER_SOURCE_PREFIX

    evidence = row.get("grounding_evidence")
    return isinstance(evidence, dict) and str(evidence.get("provider_source", "")).startswith(
        PROVIDER_SOURCE_PREFIX
    )


def _requires_same_release_protein_reference(row: dict[str, Any]) -> bool:
    """Whether promotion must keep the selected ProteinReference release byte-exact."""
    return row.get("mapping_method") in _UNIPROT_FACT_METHODS or _is_native_pdxk_selection(row)


def _verified_pdxk_release_reuse(
    row,
    selected_reference,
    durable_reference,
    *,
    binding_resolution_ledger=None,
    pdxk_source_root=None,
    pdxk_receipt_root=None,
) -> bool:
    """Check both reference versions, the provider and the original selected scientific identity."""
    from pdxk_reference_reuse import (
        is_public_claim,
        native_reference_for,
        check_reference,
        verify_public,
        verify_private,
    )

    evidence = row.get("grounding_evidence") or {}
    public = is_public_claim(evidence) or is_public_claim(row)
    private = row.get(
        "mapping_method"
    ) == "SIFTS_RESIDUE_MAPPING" and _requires_same_release_protein_reference(row)
    if not public and not (private and binding_resolution_ledger is not None):
        return False
    if binding_resolution_ledger is None:
        raise GroundingError("PDXK release reuse requires the pinned original resolution ledger")
    from qualifying_resolution import verify_selected_resolution_ledger

    try:
        native = native_reference_for(evidence)
        if _canonical_json(selected_reference) != _canonical_json(native):
            raise ValueError(
                "selected ProteinReference differs from the actual native PDXK release"
            )
        check_reference(native, durable_reference)
        original = verify_selected_resolution_ledger(
            binding_resolution_ledger, evidence=evidence, native_reference=native
        )
        if _canonical_json(original) != _canonical_json(row):
            raise ValueError("PDXK selected row differs from its pinned original resolution")
        if public:
            verify_public(evidence, durable_reference)
        elif pdxk_source_root is not None and pdxk_receipt_root is not None:
            verify_private(
                evidence, native, source_root=pdxk_source_root, receipt_root=pdxk_receipt_root
            )
        else:
            raise ValueError("original MetalPDB release reuse requires both verified native roots")
    except (ValueError, OSError) as exc:
        raise GroundingError(f"invalid PDXK reference reuse: {exc}") from exc
    return True


def _merge_protein_reference_rows(
    existing: dict[str, dict[str, Any]],
    additions: dict[str, dict[str, Any]],
    selected: list[dict[str, Any]],
    **pdxk_proof,
) -> dict[str, dict[str, Any]]:
    """Merge selected ProteinReference rows, reusing older same-sequence rows when safe."""

    merged = dict(existing)
    for protein_id in sorted(additions):
        row = additions[protein_id]
        previous = merged.get(protein_id)
        if previous is None or previous == row:
            merged[protein_id] = row
            continue
        if _same_protein_reference_except_release(previous, row) and all(
            _verified_pdxk_release_reuse(candidate, row, previous, **pdxk_proof)
            or not _requires_same_release_protein_reference(candidate)
            for candidate in selected
            if candidate["protein_id"] == protein_id
        ):
            continue
        raise GroundingError(
            f"conflict: durable ProteinReference already has different row for {protein_id}"
        )
    return merged


def _selected_rows_for_merged_protein_references(
    selected: list[dict[str, Any]],
    selected_references: dict[str, dict[str, Any]],
    registry: dict[str, dict[str, Any]],
    **pdxk_proof,
) -> list[dict[str, Any]]:
    """Return selected rows whose UniProt release matches the durable registry."""

    effective: list[dict[str, Any]] = []
    for row in selected:
        protein_id = str(row["protein_id"])
        selected_reference = selected_references[protein_id]
        durable_reference = registry[protein_id]
        if durable_reference == selected_reference:
            effective.append(row)
            continue
        pdxk_reuse = _verified_pdxk_release_reuse(
            row, selected_reference, durable_reference, **pdxk_proof
        )
        if not pdxk_reuse and _requires_same_release_protein_reference(row):
            raise GroundingError(
                f"{row['candidate_id']}: {row.get('mapping_method')} ProteinReference changed "
                "uniprot_release"
            )
        if not _same_protein_reference_except_release(durable_reference, selected_reference):
            raise GroundingError(
                f"{row['candidate_id']}: merged ProteinReference changed more than "
                "uniprot_release"
            )
        effective_row = dict(row)
        effective_row["uniprot_release"] = durable_reference["uniprot_release"]
        effective_row["candidate_id"] = derive_candidate_id(effective_row)
        if pdxk_reuse:
            effective_row["selected_candidate_id"] = row["candidate_id"]
            effective_row["selected_resolution_digest"] = row["resolution_digest"]
            effective_row["protein_reference_sha256"] = _value_digest(durable_reference)
            effective_row["resolution_digest"] = _resolution_digest(effective_row)
        effective.append(effective_row)
    return effective


def _registry_text(registry: dict[str, dict[str, Any]]) -> str:
    return "".join(_canonical_json(registry[key]) + "\n" for key in sorted(registry))


def _validate_durable_paths(args: argparse.Namespace, traits_root: Path) -> None:
    outputs = {
        "durable protein registry": args.durable_protein_registry,
        "durable evidence registry": args.durable_evidence_registry,
        "durable membership registry": args.durable_membership_registry,
        "durable GO true-path edges": args.durable_go_edges,
        "durable qualified-record bindings": args.durable_qualified_record_bindings,
    }
    output_keys = {name: _physical_path_key(path) for name, path in outputs.items()}
    if len(set(output_keys.values())) != len(output_keys):
        raise GroundingError(
            "durable protein, evidence, membership, and qualified-record binding paths must differ"
        )
    protected_input_keys = {
        _physical_path_key(args.resolved),
        _physical_path_key(args.approved),
        _physical_path_key(args.protein_registry),
        _physical_path_key(args.evidence_registry),
        _physical_path_key(args.membership_registry),
    }
    for optional in (
        args.residue_frame,
        args.interpro_frame,
        args.interpro_grouped_frame,
        args.profiles,
        args.sifts_registry,
        args.fetch_request_plan,
        args.fetch_receipt,
        getattr(args, "archived_rhea_control", None),
        args.interpro_xml,
        args.pfam_clans,
        args.pfam_types,
        args.panther_classifications,
        args.go_obo,
        getattr(args, "binding_resolution_ledger", None),
        getattr(args, "binding_approval_ledger", None),
    ):
        if optional is not None:
            protected_input_keys.add(_physical_path_key(optional))
    from interpro_native_grounding import SOURCES, source_path

    protected_input_keys.update(_physical_path_key(source_path(name)) for name in SOURCES)
    for name, output in outputs.items():
        for proof_root in (args.pdxk_source_root, args.pdxk_receipt_root):
            if proof_root is not None and _path_is_under(output, proof_root):
                raise GroundingError(
                    f"durable registry output overlaps a native proof directory: {output}"
                )
        if output_keys[name] in protected_input_keys:
            raise GroundingError(
                f"durable registry output must differ from staging/review input: {output}"
            )
        if _path_is_under(output, traits_root) or _path_is_under(output, DEFAULT_TRAITS):
            raise GroundingError(f"durable registry output must be outside trait records: {output}")
    # A sharded registry is a directory the transaction owns entry by entry (#801):
    # nothing else may live inside one, and production evidence and bindings are
    # always sharded, so a flat path there can never shadow the real registry.
    for name, output in outputs.items():
        for other_name, other in outputs.items():
            if other_name != name and _path_is_under(output, other):
                raise GroundingError(
                    f"durable registry outputs must not nest: {output} is inside {other}"
                )
    output_attributes = {
        "durable_protein_registry",
        "durable_evidence_registry",
        "durable_membership_registry",
        "durable_qualified_record_bindings",
    }
    sharded_outputs = [output for output in outputs.values() if layout.is_sharded(output)]
    for attribute, value in sorted(vars(args).items()):
        if attribute in output_attributes or not isinstance(value, Path):
            continue
        for output in sharded_outputs:
            if _path_is_under(value, output):
                raise GroundingError(
                    f"--{attribute.replace('_', '-')} must not be inside the sharded durable "
                    f"registry {output}: {value}"
                )
    for name in ("durable evidence registry", "durable qualified-record bindings"):
        output = outputs[name]
        if _path_is_under(output, PROTECTED_GROUNDING_ROOT) and not layout.is_sharded(output):
            raise GroundingError(
                f"{name} under data/grounding must be a sharded {layout.SHARD_SUFFIX} "
                f"registry: {output}"
            )
    # The layout reader, and with it the validator and `check`, refuses a symlinked
    # sharded registry (registry_layout_conflict). Every durable load and write below
    # resolves its path first, so without this the promoter would accept the symlink and
    # write through it into its target (#867).
    for name, output in outputs.items():
        if layout.is_sharded(output) and os.path.islink(output):
            raise GroundingError(
                f"registry_layout_conflict: {name} must not be a symlink: {output}"
            )
    # Also any sharded registry that is not one of these outputs, in any letter case:
    # APFS resolves X.jsonl.D to X.jsonl.d, which the exact-name checks above miss.
    for output in outputs.values():
        enclosing = layout.sharded_ancestor(output.resolve().parent)
        if enclosing is not None:
            raise GroundingError(
                f"durable registry output must not be inside the sharded registry "
                f"{enclosing}: {output}"
            )


def _semantic_errors_for_record(
    record: dict[str, Any],
    registry: dict[str, dict[str, Any]],
    path: Path,
    *,
    evidence_registry: dict[str, dict[str, Any]] | None = None,
    hierarchy_index: dict[str, frozenset[str]] | None = None,
    **verification,
) -> list[Any]:
    """Run sequence/cross-object validation that closed LinkML cannot express."""
    from validate_uniprot_grounding import validate_record

    return validate_record(
        record,
        registry,
        evidence_registry=evidence_registry,
        hierarchy_index=hierarchy_index,
        file=str(path),
        require_qualified=False,
        **verification,
    )


def _validate_resolved_row(row: dict[str, Any], approval: dict[str, str]) -> list[str]:
    reasons: list[str] = []
    if row.get("candidate_id") != derive_candidate_id(row):
        reasons.append("invalid:candidate_id_scientific_identity")
    if row.get("qualification_status") != "QUALIFIED" or row.get("reasons"):
        reasons.append("not_qualified")
    expected_digest = _resolution_digest(row)
    if row.get("resolution_digest") != expected_digest:
        reasons.append("invalid:resolution_digest")
    if approval.get("resolution_digest") != row.get("resolution_digest"):
        reasons.append("stale:approval_resolution_digest")
    members = []
    try:
        members = _row_members(row)
        if any(o.get("qualification_status") != "QUALIFIED" for o, _ in members):
            reasons.append("missing:qualified_trait_occurrence")
    except GroundingError as exc:
        reasons.append(str(exc))
    required = (
        "candidate_id",
        "record_path",
        "record_sha256",
        "trait_id",
        "protein_id",
        "protein_label",
        "taxon_id",
        "taxon_label",
        "sequence_length",
        "sequence_sha256",
        "uniprot_release",
        "mapping_method",
        "evidence_source",
        "source_release",
    )
    for key in required:
        if row.get(key) in (None, ""):
            reasons.append(f"missing:{key}")
    if row.get("evidence_tier") not in {"A", "B"}:
        reasons.append("unqualifiable:evidence_tier")
    # Re-applied at promotion so a row resolved before #1081, which never recorded
    # fragment status, cannot install a WHOLE_PROTEIN claim; re-fetch and re-resolve.
    if any(o.get("scope") == "WHOLE_PROTEIN" for o, _ in members):
        if row.get("uniprot_fragment") is True:
            reasons.append("invalid:whole_protein_scope_for_uniprot_fragment")
        elif row.get("uniprot_fragment") is not False:
            reasons.append("missing:uniprot_fragment_status_for_whole_protein")
    return sorted(set(reasons))


def _review_source(row: dict[str, Any]) -> str:
    """Return the source stratum used by both selection and promotion review gates."""

    return (
        _clean_text(row.get("source_namespace")) or str(row.get("trait_id") or "").split(":", 1)[0]
    )


def _review_record_key(row: dict[str, Any]) -> tuple[str, str]:
    """Identify one trait record without letting alternatives inflate coverage."""

    trait_id = _clean_text(row.get("trait_id")) or ""
    record_path = _clean_text(row.get("record_path")) or ""
    if trait_id or record_path:
        return trait_id, record_path
    # Malformed, unselected rows still need a stable singleton group so review
    # accounting cannot accidentally merge them.  Selected rows fail the normal
    # required-field preflight below.
    return "", str(row.get("candidate_id") or "")


def _review_record_label(key: tuple[str, str]) -> str:
    trait_id, record_path = key
    if trait_id and record_path:
        return f"{trait_id} ({record_path})"
    return trait_id or record_path or "(missing record identity)"


def _load_bound_durable_records(
    bindings: dict[str, dict[str, Any]],
    durable_evidence: dict[str, dict[str, Any]],
    durable_registry: dict[str, dict[str, Any]],
    traits_root: Path,
    *,
    binding_resolution_ledger: Path | None = None,
    binding_approval_ledger: Path | None = None,
    binding_approval_sha256: str | None = None,
    selected_reviews: dict[tuple[str, str], tuple[Path, str]] | None = None,
) -> tuple[
    dict[Path, dict[str, Any]],
    dict[Path, str],
    dict[str, tuple[Path, dict[str, Any]]],
]:
    """Dereference every durable receipt and verify its immutable preimage binding."""

    from validate_uniprot_grounding import OCCURRENCE_EVIDENCE_FIELDS

    records: dict[Path, dict[str, Any]] = {}
    record_sha256: dict[Path, str] = {}
    replay_rows: dict[str, tuple[Path, dict[str, Any]]] = {}
    for evidence_id in sorted(bindings):
        binding = bindings[evidence_id]
        evidence = durable_evidence[evidence_id]
        if binding["trait_id"] != evidence.get("trait_id"):
            raise GroundingError(
                f"{evidence_id}: qualified-record binding trait_id disagrees with durable evidence"
            )
        path = _safe_record_path(binding["record_path"], traits_root)
        if binding["record_path"] != _display_path(path):
            raise GroundingError(
                f"{evidence_id}: qualified-record binding record_path is not canonical and "
                f"repo-relative: {binding['record_path']!r}"
            )
        if path not in records:
            try:
                text = path.read_text(encoding="utf-8")
                record = yaml.safe_load(text)
            except (OSError, UnicodeDecodeError, yaml.YAMLError, RecursionError) as exc:
                raise GroundingError(
                    f"{path}: cannot load durable qualified-record binding: {exc}"
                ) from exc
            if not isinstance(record, dict):
                raise GroundingError(f"{path}: durable qualified record is not a YAML mapping")
            records[path] = record
            record_sha256[path] = _text_digest(text)
        if binding["record_sha256"] != record_sha256[path]:
            raise GroundingError(
                f"{evidence_id}: stale qualified-record binding record_sha256 for "
                f"{_display_path(path)}"
            )
        record = records[path]
        if record.get("identifier") != binding["trait_id"]:
            raise GroundingError(
                f"{evidence_id}: qualified-record binding trait_id disagrees with record"
            )
        matches: list[dict[str, Any]] = []
        for example in record.get("canonical_examples") or []:
            if not isinstance(example, dict):
                continue
            for occurrence in example.get("trait_occurrences") or []:
                if (
                    isinstance(occurrence, dict)
                    and occurrence.get("source_evidence_id") == evidence_id
                ):
                    matches.append(occurrence)
        if len(matches) != 1:
            raise GroundingError(
                f"{evidence_id}: qualified-record binding resolves to {len(matches)} "
                "installed occurrence(s), expected exactly one"
            )
        occurrence = matches[0]
        if occurrence.get("qualification_status") != "QUALIFIED":
            raise GroundingError(
                f"{evidence_id}: qualified-record binding occurrence is not QUALIFIED"
            )
        mismatched_fields = [
            field_name
            for field_name in OCCURRENCE_EVIDENCE_FIELDS
            if occurrence.get(field_name) != evidence.get(field_name)
        ]
        if mismatched_fields:
            raise GroundingError(
                f"{evidence_id}: qualified-record binding occurrence disagrees with durable "
                f"evidence fields {mismatched_fields[:5]}"
            )
        decision = (binding_approval_ledger, binding_approval_sha256)
        if binding_approval_ledger is None and selected_reviews:
            key = (binding.get("selected_candidate_id"), binding.get("selected_resolution_digest"))
            decision = selected_reviews.get(key, decision)
        candidate = _durable_gate_candidate(
            binding,
            evidence,
            durable_registry,
            binding_resolution_ledger=binding_resolution_ledger,
            binding_approval_ledger=decision[0],
            binding_approval_sha256=decision[1],
        )
        stored_candidate = (
            binding.get("content_gate_projection", {}).get("candidate")
            if isinstance(binding.get("content_gate_projection"), dict)
            else None
        )
        if not _same_json_value(stored_candidate, _content_gate_candidate_projection(candidate)):
            raise GroundingError(
                f"{evidence_id}: tampered qualified-record binding candidate projection"
            )
        replay_rows[evidence_id] = (path, candidate)
    return records, record_sha256, replay_rows


def _promotion_qualified_record_preflight(
    *,
    selected: list[dict[str, Any]],
    selected_evidence: dict[str, dict[str, Any]],
    approvals: dict[str, dict[str, str]],
    durable_bindings: dict[str, dict[str, Any]],
    durable_records: dict[Path, dict[str, Any]],
    durable_replay_rows: dict[str, tuple[Path, dict[str, Any]]],
    prospective_records: dict[Path, dict[str, Any]],
    prospective_sha256: dict[Path, str],
    args: argparse.Namespace,
    traits_root: Path,
) -> dict[str, dict[str, Any]]:
    """Replay durable and selected claims together and return the next receipt image."""

    gate_records = dict(durable_records)
    gate_records.update(prospective_records)
    gate = _prepare_content_gate(gate_records.values(), args)
    next_bindings: dict[str, dict[str, Any]] = {}
    blocked: list[str] = []
    stale: list[str] = []

    for evidence_id in sorted(durable_replay_rows):
        path, candidate = durable_replay_rows[evidence_id]
        record = gate_records[path]
        projection, findings = _content_gate_projection(gate, record, candidate, args)
        binding = durable_bindings[evidence_id]
        if not _same_json_value(projection, binding["content_gate_projection"]):
            stale.append(
                f"{evidence_id}: current content-gate projection differs from its receipt "
                f"({_display_path(path)})"
            )
        hard_codes = sorted(
            finding.code for finding in findings if finding.severity == CONTENT_GATE_HARD
        )
        if hard_codes:
            blocked.append(
                f"{binding['candidate_id']}: {','.join(hard_codes)} ({_display_path(path)})"
            )
        next_bindings[evidence_id] = _qualified_record_binding(
            evidence_id=evidence_id,
            candidate_id=binding["candidate_id"],
            trait_id=binding["trait_id"],
            record_path=path,
            record_sha256=prospective_sha256.get(path, binding["record_sha256"]),
            content_gate_projection=projection,
            selected_candidate_id=binding.get("selected_candidate_id"),
            selected_resolution_digest=binding.get("selected_resolution_digest"),
            selected_approval=binding.get("selected_approval"),
        )

    for row in selected:
        candidate_id = str(row["candidate_id"])
        path = _safe_record_path(row["record_path"], traits_root)
        record = gate_records[path]
        for occurrence in _row_occurrences(row):
            gate_row = {**row, "intervals": occurrence.get("intervals", [])} if _native_candidate(row) else row
            projection, findings = _content_gate_projection(gate, record, gate_row, args)
            hard_codes = sorted(
                finding.code for finding in findings if finding.severity == CONTENT_GATE_HARD
            )
            if hard_codes:
                blocked.append(f"{candidate_id}: {','.join(hard_codes)} ({_display_path(path)})")
            evidence_id = _clean_text(
                occurrence.get("source_evidence_id") if isinstance(occurrence, dict) else None
            )
            if evidence_id is None or evidence_id not in selected_evidence:
                raise GroundingError(f"{candidate_id}: cannot bind selected source evidence")
            approval = None
            if row.get("selected_candidate_id") is not None:
                from pdxk_reference_reuse import native_reference_for
                from qualifying_resolution import (
                    selected_approval_receipt,
                    verify_selected_resolution_ledger,
                )

                evidence = selected_evidence[evidence_id]
                try:
                    original = verify_selected_resolution_ledger(
                        args.resolved, evidence=evidence, native_reference=native_reference_for(evidence),
                    )
                    approval = selected_approval_receipt(
                        args.approved, args.selected_approval_sha256, original
                    )
                except (OSError, ValueError) as exc:
                    raise GroundingError(str(exc)) from exc
                if (
                    original["candidate_id"] != row["selected_candidate_id"]
                    or original["resolution_digest"] != row.get("selected_resolution_digest")
                    or derive_candidate_id({**original, "uniprot_release": row["uniprot_release"]})
                    != candidate_id
                ):
                    raise GroundingError(
                        "binding differs from the pinned selected resolution or its installed identity"
                    )
                if approval["row_sha256"] != _value_digest(approvals.get(original["candidate_id"])):
                    raise GroundingError("approval ledger changed after native promotion preflight")
            receipt = _qualified_record_binding(
                evidence_id=evidence_id,
                candidate_id=candidate_id,
                trait_id=str(row["trait_id"]),
                record_path=path,
                record_sha256=prospective_sha256[path],
                content_gate_projection=projection,
                selected_candidate_id=row.get("selected_candidate_id"),
                selected_resolution_digest=row.get("selected_resolution_digest"),
                selected_approval=approval,
            )
            previous = next_bindings.get(evidence_id)
            if previous is not None and previous != receipt:
                raise GroundingError(
                    f"{candidate_id}: selected receipt conflicts with durable binding {evidence_id}"
                )
            next_bindings[evidence_id] = receipt

    if stale:
        raise GroundingError(
            "durable qualified-record content-gate receipt(s) are stale; no registry or "
            "trait write was attempted:\n  " + "\n  ".join(stale[:10])
        )
    if blocked:
        raise GroundingError(
            "promotion record-content preflight rejected current record(s) "
            "(durable/selected); no registry or trait write was attempted:\n  "
            + "\n  ".join(blocked[:10])
        )
    return next_bindings


def _plan_artifact_updates(
    updates: list[tuple[Path, str | None]],
) -> tuple[list[tuple[Path, str | bytes | None]], list[tuple[Path, str]]]:
    """Expand artifact updates into exact file operations, before any write.

    A sharded ``.jsonl.d`` target becomes its changed shards, deletions of shards that
    are now empty, and ``manifest.json`` last; when anything changes, its expected
    logical digest is returned for the post-install verify.  ``(path, None)`` deletes a
    non-sharded file.  Every other target is written verbatim, as before #801.  A
    target whose layout twin exists, or is written by the same call, is refused unless
    that twin is deleted here, so an install can never leave both layouts on disk.
    """

    resolved = [(path.resolve(), text) for path, text in updates]
    deleted = {path for path, text in resolved if text is None}
    written = {path for path, text in resolved if text is not None}
    planned: list[tuple[Path, str | bytes | None]] = []
    verify: list[tuple[Path, str]] = []
    for path, text in resolved:
        twin = layout.legacy_twin(path)
        if (
            text is not None
            and twin is not None
            and (os.path.lexists(twin) or twin in written)
            and twin not in deleted
        ):
            raise GroundingError(
                f"refusing to write {path} while its other registry layout {twin} exists"
            )
        if not layout.is_sharded(path):
            planned.append((path, text))
            continue
        if text is None:
            raise GroundingError(f"a sharded registry cannot be deleted by a transaction: {path}")
        try:
            plan = layout.plan_sharded_write(path, text)
        except layout.RegistryLayoutError as exc:
            raise GroundingError(f"refusing sharded registry write to {path}: {exc}") from exc
        planned.extend(plan)
        if plan:
            verify.append((path, _text_digest(text)))
    return planned, verify


def _apply_artifact_operation(path: Path, payload: str | bytes | None) -> None:
    """Perform one planned step: delete, install exact shard bytes, or write text."""

    if payload is None:
        path.unlink()
    elif isinstance(payload, bytes):
        _atomic_bytes(path, payload)
    else:
        _atomic_text(path, payload)


def _missing_directories(paths: Iterable[Path]) -> list[Path]:
    """Directories an install would create, deepest first, so rollback can remove them."""

    missing: set[Path] = set()
    for path in paths:
        parent = path.parent
        while parent != parent.parent and not os.path.lexists(parent):
            missing.add(parent)
            parent = parent.parent
    return sorted(missing, key=lambda directory: len(directory.parts), reverse=True)


@contextmanager
def _interrupts_held() -> Iterator[list[int]]:
    """Hold Ctrl-C (SIGINT) until the block ends, recording each one that arrives.

    A rollback cut short by a second Ctrl-C would leave registries and trait records at
    different promotion generations.  Only the main thread receives Python signal
    handlers, so elsewhere nothing can interrupt the block and nothing is installed;
    the same holds when the current handler was not set from Python.
    """

    received: list[int] = []
    if (
        threading.current_thread() is not threading.main_thread()
        or signal.getsignal(signal.SIGINT) is None
    ):
        yield received
        return
    previous = signal.signal(signal.SIGINT, lambda signum, _frame: received.append(signum))
    try:
        yield received
    finally:
        signal.signal(signal.SIGINT, previous)


def _install_promotion_transaction(
    artifact_updates: list[tuple[Path, str | None]],
    trait_updates: dict[Path, str],
    *, expected_traits: dict[Path, bytes] | None = None,
) -> None:
    """Install a prevalidated promotion set with exact in-process rollback.

    ``os.replace`` is atomic for each file but not across files.  Snapshotting every
    target before the first replacement and restoring those bytes on any Python-level
    failure prevents an ordinary validation/I/O exception from leaving registries,
    receipts, and trait records at different promotion generations.  A sudden process
    or OS crash still requires a journal for true multi-file crash atomicity.

    Sharded registries are planned and refused before the first write, installed shard
    by shard with each manifest last, and re-verified against the intended text after
    any deletes and before the first trait write (#801).  Rollback also runs on an
    interrupt, restores in reverse order so a manifest is restored first, and removes
    the directories this install created.  A further Ctrl-C is held from the rollback's
    first step until it ends, and a restore that raises anything, an interrupt
    included, does not stop the others; it is reported as an incomplete rollback.
    """

    planned, verify = _plan_artifact_updates(artifact_updates)
    trait_writes = [
        (path.resolve(), text, expected_traits[path] if expected_traits is not None else None)
        for path, text in sorted(trait_updates.items())
    ]
    targets = [path for path, _payload in planned]
    targets.extend(path for path, _text, _expected in trait_writes)
    if len(targets) != len({_physical_path_key(path) for path in targets}):
        raise GroundingError("promotion transaction contains duplicate output paths")
    guarded_traits = {path: text for path, text, expected in trait_writes if expected is not None}
    snapshots = {path: path.read_bytes() if path.is_file() else None for path in targets}
    created = _missing_directories(targets)
    attempted: list[Path] = []
    try:
        for path, payload in planned:
            attempted.append(path)
            _apply_artifact_operation(path, payload)
        for path, expected in verify:
            installed = layout.sharded_digest(path)
            if installed != expected:
                raise GroundingError(
                    f"installed sharded registry does not verify as the intended image: "
                    f"{path} ({installed} != {expected})"
                )
        for path, text, expected in trait_writes:
            attempted.append(path)
            try:
                if expected is None:
                    write_validated_record(path, text, encoding="utf-8")
                else:
                    write_validated_record(path, text, expected_bytes=expected)
            except RecordChangedError:
                attempted.pop()  # this replacement refused a competing edit
                raise
    except BaseException as exc:
        with _interrupts_held() as interrupts:
            rollback_errors: list[str] = []
            for path in reversed(attempted):
                try:
                    snapshot = snapshots[path]
                    if path in guarded_traits:
                        observed = path.read_bytes() if path.is_file() else None
                        if observed not in (snapshot, guarded_traits[path].encode("utf-8")):
                            rollback_errors.append(f"{path}: preserved a later edit during rollback")
                            continue
                    if snapshot is None:
                        path.unlink(missing_ok=True)
                    else:
                        _atomic_bytes(path, snapshot)
                except BaseException as rollback_exc:
                    rollback_errors.append(
                        f"{path}: {type(rollback_exc).__name__}: {rollback_exc}"
                    )
            for directory in created:
                try:
                    if os.path.lexists(directory):
                        directory.rmdir()
                except OSError as rollback_exc:  # pragma: no cover - foreign entry appeared
                    rollback_errors.append(f"{directory}: {rollback_exc}")
        if rollback_errors:
            raise GroundingError(
                "promotion transaction failed and rollback was incomplete: "
                + "; ".join(rollback_errors[:5])
            ) from exc
        if isinstance(exc, KeyboardInterrupt) or (interrupts and isinstance(exc, Exception)):
            raise KeyboardInterrupt(
                "promotion transaction interrupted; the rollback completed, so every "
                "target holds its pre-transaction bytes again"
            ) from exc
        if not isinstance(exc, Exception):
            raise
        raise GroundingError(f"promotion transaction failed and was rolled back: {exc}") from exc


def promote(args: argparse.Namespace) -> int:
    resolved_rows = _read_jsonl(args.resolved)
    by_id: dict[str, dict[str, Any]] = {}
    for row in resolved_rows:
        candidate_id = _clean_text(row.get("candidate_id"))
        if not candidate_id:
            raise GroundingError("resolved ledger contains a row without candidate_id")
        if candidate_id in by_id:
            raise GroundingError(f"resolved ledger contains duplicate {candidate_id}")
        by_id[candidate_id] = row
    approvals, approval_bytes, args.selected_approval_sha256 = _read_approvals(
        args.approved, expected_sha256=getattr(args, "approved_sha256", None)
    )
    approved = {key: value for key, value in approvals.items() if value["decision"] == "APPROVED"}
    unknown = sorted(set(approvals) - set(by_id))
    if unknown:
        raise GroundingError(f"approval refers to unknown candidate(s): {', '.join(unknown[:5])}")
    if not approved:
        raise GroundingError("approval TSV contains no decision=APPROVED rows")
    if not 1 <= args.max_batch <= MAX_PROMOTION_BATCH:
        raise GroundingError(f"--max-batch must be between 1 and {MAX_PROMOTION_BATCH}")
    if args.min_source_reviews < 1:
        raise GroundingError("--min-source-reviews must be positive")
    if len(approved) > args.max_batch:
        raise GroundingError(
            f"approval batch has {len(approved):,} candidates; cap is {args.max_batch:,}"
        )
    candidates_by_record: dict[tuple[str, str], set[str]] = defaultdict(set)
    approved_by_record: dict[tuple[str, str], set[str]] = defaultdict(set)
    # Reject divergent spellings before review coverage or grouping by record path.
    record_paths: dict[tuple[Any, ...], str] = {}
    for candidate_id, row in by_id.items():
        record_key = _review_record_key(row)
        try:
            path = _safe_record_path(row.get("record_path"), args.traits)
        except GroundingError:
            # Rejected candidates may lack a record. Selected rows must pass preflight.
            pass
        else:
            previous = record_paths.setdefault(_physical_path_key(path), record_key[1])
            if previous != record_key[1]:
                raise GroundingError(f"aliased record paths: {previous} and {record_key[1]}")
        candidates_by_record[record_key].add(candidate_id)
        if candidate_id in approved:
            approved_by_record[record_key].add(candidate_id)
    multiply_approved = {
        record_key: candidate_ids
        for record_key, candidate_ids in approved_by_record.items()
        if len(candidate_ids) > 1
    }
    if args.enrich_existing_examples:
        for record_key, candidate_ids in sorted(multiply_approved.items()):
            proteins = [_clean_text(by_id[key].get("protein_id")) for key in candidate_ids]
            if len(proteins) != len(set(proteins)):
                raise GroundingError(
                    "review protocol approves multiple alternatives for one trait/protein pair: "
                    + _review_record_label(record_key)
                )
    undecided_approved_alternatives: dict[tuple[str, str], list[str]] = {}
    for record_key in approved_by_record:
        undecided = sorted(
            candidate_id
            for candidate_id in candidates_by_record[record_key]
            if approvals.get(candidate_id, {}).get("decision") not in {"APPROVED", "REJECTED"}
        )
        if undecided:
            undecided_approved_alternatives[record_key] = undecided
    if undecided_approved_alternatives:
        detail = "; ".join(
            f"{_review_record_label(record_key)}=[{', '.join(candidate_ids)}]"
            for record_key, candidate_ids in sorted(undecided_approved_alternatives.items())[:5]
        )
        raise GroundingError(
            "review protocol leaves alternatives undecided in an approved trait record: " + detail
        )
    selected = [by_id[key] for key in sorted(approved)]
    archive_fact = None
    if getattr(args, "archived_rhea_control", None) is not None:
        from archived_rhea_control import verify

        try:
            archive_fact = verify(args, selected, approval_bytes)
        except (KeyError, ValueError, OSError) as exc:
            raise GroundingError(f"invalid archive control: {exc}") from exc
    elif (getattr(args, "archive_history", None) or getattr(args, "archive_owner_cleared", False)
          or getattr(args, "acknowledge_archive_review", None) is not None
          or any("archive_control" in row or "archive_review_only" in row for row in selected)):
        raise GroundingError("archive evidence requires explicit --archived-rhea-control replay")
    traits_root = args.traits.resolve()
    sfld_candidates = sorted(
        row["candidate_id"]
        for row in selected
        if _is_sfld_grounding(
            row,
            row.get("trait_occurrence"),
            row.get("grounding_evidence"),
        )
    )
    if sfld_candidates:
        raise GroundingError(
            "SFLD promotion is disabled until the SFLD source-model repair is "
            "complete and regression-validated; no registry or trait write was "
            "attempted (candidate(s): " + ", ".join(sfld_candidates[:5]) + ")"
        )
    prints_candidates = sorted(
        row["candidate_id"]
        for row in selected
        if _is_prints_grounding(
            row,
            row.get("trait_occurrence"),
            row.get("grounding_evidence"),
        )
    )
    if prints_candidates:
        raise GroundingError(
            "PRINTS promotion is disabled until the pinned PRINTS KDAT "
            "representation and exact ordered fingerprint count/length replay are "
            "integrated into durable resolution; no registry or trait write was "
            "attempted (candidate(s): " + ", ".join(prints_candidates[:5]) + ")"
        )
    if (args.pdxk_source_root is None) != (args.pdxk_receipt_root is None):
        raise GroundingError("--pdxk-source-root and --pdxk-receipt-root must be supplied together")
    if (args.binding_approval_ledger is None) != (args.binding_approval_sha256 is None):
        raise GroundingError("installed approval replay requires both its ledger and SHA-256")
    selected_native_proof = {}
    if args.pdxk_fixture_root is not None or any(_is_native_pdxk_selection(row) for row in selected):
        from pdxk_fixture_promotion import native_promotion_context

        try:
            selected_native_proof = native_promotion_context(args, selected)
        except (ValueError, OSError) as exc:
            raise GroundingError(f"invalid native PDXK rehearsal: {exc}") from exc
    if not selected_native_proof and any(
        row.get("mapping_method") == "SIFTS_RESIDUE_MAPPING" for row in selected
    ):
        raise GroundingError(
            "SIFTS promotion is disabled until a durable mapping registry and "
            "standalone semantic replay bind each mapping to a pinned ECOD raw line "
            "and immutable SIFTS XML manifest; no registry or trait write was attempted"
        )
    reviewed_ids = {
        candidate_id
        for candidate_id, approval in approvals.items()
        if approval["decision"] in {"APPROVED", "REJECTED"}
    }
    fully_reviewed_records = {
        record_key
        for record_key, candidate_ids in candidates_by_record.items()
        if all(candidate_id in reviewed_ids for candidate_id in candidate_ids)
    }
    available_by_source: dict[str, set[tuple[str, str]]] = defaultdict(set)
    reviewed_by_source: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for row in by_id.values():
        source = _review_source(row)
        record_key = _review_record_key(row)
        available_by_source[source].add(record_key)
        if record_key in fully_reviewed_records:
            reviewed_by_source[source].add(record_key)
    approved_sources = {_review_source(row) for row in selected}
    required_by_source = {
        source: min(args.min_source_reviews, len(available_by_source[source]))
        for source in approved_sources
    }
    insufficient = {
        source: (len(reviewed_by_source[source]), required_by_source[source])
        for source in approved_sources
        if len(reviewed_by_source[source]) < required_by_source[source]
    }
    if insufficient:
        detail = ", ".join(
            f"{source or '(missing)'}={count}/{required}"
            for source, (count, required) in sorted(insufficient.items())
        )
        raise GroundingError(f"review protocol lacks source-stratified coverage: {detail}")
    coverage_detail = ", ".join(
        f"{source or '(missing)'}={len(reviewed_by_source[source])}/{required_by_source[source]}"
        for source in sorted(approved_sources)
    )
    print(f"review coverage: {coverage_detail}")
    unreviewed_special = sorted(
        row["candidate_id"]
        for row in resolved_rows
        if (
            (_review_source(row)) in approved_sources
            and _review_flags(row)
            and row["candidate_id"] not in reviewed_ids
        )
    )
    if unreviewed_special:
        raise GroundingError(
            "review protocol leaves flagged special case(s) undecided: "
            + ", ".join(unreviewed_special[:5])
        )
    from pdxk_reference_reuse import is_public_claim

    provider_cache = {} if selected_native_proof else _provider_cache(selected, args)
    preflight_errors: list[str] = []
    for row in selected:
        candidate_id = row["candidate_id"]
        reasons = _validate_resolved_row(row, approved[candidate_id])
        if selected_native_proof or is_public_claim(row):
            from pdxk_fixture_promotion import verify_review

            try:
                verify_review(row, approved[candidate_id], approval_bytes)
            except (OSError, ValueError) as exc:
                reasons.append(f"invalid:pdxk_review:{exc}")
        reasons.extend(_verify_provider_evidence(row, args, provider_cache))
        if reasons:
            preflight_errors.append(f"{candidate_id}: {', '.join(sorted(set(reasons)))}")
    if preflight_errors:
        raise GroundingError("promotion preflight rejected:\n  " + "\n  ".join(preflight_errors))
    _validate_durable_paths(args, traits_root)
    # An installed native row has its own resolver generation and curator decision.
    # The selected batch supplies these only when replaying that same PDXK selection.
    installed_proof = {
        "pdxk_source_root": args.pdxk_source_root,
        "pdxk_receipt_root": args.pdxk_receipt_root,
        "binding_resolution_ledger": args.binding_resolution_ledger
        or selected_native_proof.get("binding_resolution_ledger"),
    }
    selected_reviews = {
        (row["candidate_id"], row["resolution_digest"]): (args.approved, args.selected_approval_sha256)
        for row in selected
        if _is_native_pdxk_selection(row) or is_public_claim(row)
    }
    staging_registry = _semantic_registry(args.protein_registry.resolve())
    staging_evidence = _semantic_evidence_registry(
        args.evidence_registry.resolve(), registry=staging_registry, **installed_proof
    )
    existing_registry, durable_registry_digest = _load_durable_registry(
        args.durable_protein_registry.resolve()
    )
    existing_evidence, durable_evidence_digest = _load_durable_evidence_registry(
        args.durable_evidence_registry.resolve(), registry=existing_registry, **installed_proof
    )
    existing_bindings, durable_bindings_digest = _load_durable_qualified_record_bindings(
        args.durable_qualified_record_bindings.resolve(), existing_evidence
    )
    (
        durable_bound_records,
        durable_bound_record_sha256,
        durable_replay_rows,
    ) = _load_bound_durable_records(
        existing_bindings,
        existing_evidence,
        existing_registry,
        traits_root,
        binding_resolution_ledger=installed_proof["binding_resolution_ledger"],
        binding_approval_ledger=args.binding_approval_ledger,
        binding_approval_sha256=args.binding_approval_sha256,
        selected_reviews=selected_reviews,
    )
    selected_references, selected_evidence = _selected_registry_rows(
        selected, staging_registry, staging_evidence
    )
    membership_selected = any(
        row.get("mapping_method") in _UNIPROT_FACT_METHODS for row in selected
    )
    merged_memberships: list[dict[str, Any]] = []
    durable_membership_digest: str | None = None
    membership_text = ""
    membership_changed = False
    if archive_fact is None:
        _verify_uniprot_fact_receipt(args, selected)
    if membership_selected:
        staging_memberships = _load_membership_rows(
            args.membership_registry.resolve(), required=True
        )
        from uniprot_membership_snapshot import ARCHIVE_SCHEMA

        if archive_fact is not None:
            if not _same_json_value(staging_memberships, [archive_fact]):
                raise GroundingError("archive membership changed during promotion")
        elif any(fact["schema_version"] == ARCHIVE_SCHEMA for fact in staging_memberships):
            raise GroundingError("archive membership outside the control replay")
        existing_memberships, durable_membership_digest = _load_durable_memberships(
            args.durable_membership_registry.resolve()
        )
        selected_memberships = _selected_membership_rows(
            selected,
            selected_references,
            staging_memberships,
            args.durable_membership_registry.resolve(),
        )
        try:
            from uniprot_membership_snapshot import (
                MembershipSnapshotError,
                dump_memberships,
                merge_memberships,
            )

            merged_memberships = merge_memberships(existing_memberships, selected_memberships)
            membership_text = dump_memberships(merged_memberships)
        except MembershipSnapshotError as exc:
            raise GroundingError(f"durable membership merge conflict: {exc}") from exc
        _require_installed_uniprot_facts(selected, selected_references, merged_memberships)
        membership_changed = durable_membership_digest != _text_digest(membership_text)
    reuse_proof = selected_native_proof or {"binding_resolution_ledger": args.resolved}
    registry = _merge_protein_reference_rows(existing_registry, selected_references, selected, **reuse_proof)
    effective_selected = _selected_rows_for_merged_protein_references(
        selected, selected_references, registry, **reuse_proof
    )
    evidence_registry = _merge_registry_rows(
        existing_evidence, selected_evidence, kind="GroundingEvidence"
    )
    _validate_registry_mapping(registry, args.durable_protein_registry.resolve())
    _validate_evidence_mapping(
        evidence_registry, args.durable_evidence_registry.resolve(), registry=registry, **installed_proof
    )
    _validate_registry_links(registry, evidence_registry)
    registry_text = _registry_text(registry)
    evidence_text = _registry_text(evidence_registry)
    registry_changed = durable_registry_digest != _text_digest(registry_text)
    if archive_fact is not None and registry_changed:
        raise GroundingError("archive control would change the durable protein registry")
    evidence_changed = durable_evidence_digest != _text_digest(evidence_text)
    go_edges_path = args.durable_go_edges.resolve()
    go_edges, go_edges_text, go_edges_digest, go_edges_changed = _merged_go_edges(
        effective_selected, go_edges_path, args.go_obo
    )
    grouped: dict[Path, list[dict[str, Any]]] = defaultdict(list)
    for row in effective_selected:
        path = _safe_record_path(row["record_path"], traits_root)
        grouped[path].append(row)
    if len(grouped) > args.max_batch:
        raise GroundingError(
            f"approval batch touches {len(grouped):,} records; cap is {args.max_batch:,}"
        )
    candidates_to_write: dict[Path, tuple[str, str]] = {}
    prospective_records: dict[Path, dict[str, Any]] = {}
    prospective_sha256: dict[Path, str] = {}
    pending_splices: list[tuple[Path, str, str, dict[str, Any]]] = []
    record_install_errors: list[str] = []
    stale_selected_preimages: list[str] = []
    unchanged = 0
    for path in sorted(grouped):
        original_text = path.read_text(encoding="utf-8")
        try:
            record = yaml.safe_load(original_text)
        except (yaml.YAMLError, RecursionError) as exc:
            raise GroundingError(f"{path}: invalid YAML: {exc}") from exc
        if not isinstance(record, dict):
            raise GroundingError(f"{path}: record is not a mapping")
        original_sha = _text_digest(original_text)
        if args.enrich_existing_examples:
            examples = record.get("canonical_examples") or []
            if not isinstance(examples, list):
                raise GroundingError("invalid:canonical_examples_not_a_list")
            existing_ids = Counter(
                example["protein_id"] for example in examples
                if isinstance(example, dict) and isinstance(example.get("protein_id"), str)
            )
            selected_ids: set[str] = set()
            for row in grouped[path]:
                protein_id = row["protein_id"]
                if protein_id in selected_ids:
                    raise GroundingError(
                        "review protocol approves multiple alternatives for one trait/protein "
                        f"pair: {_display_path(path)} {protein_id}"
                    )
                selected_ids.add(protein_id)
                if existing_ids[protein_id] != 1:
                    raise GroundingError(
                        f"{row['candidate_id']}: --enrich-existing-examples requires exactly "
                        f"one existing {protein_id} example; found {existing_ids[protein_id]}"
                    )
        changed = False
        for row in sorted(grouped[path], key=lambda item: item["candidate_id"]):
            if record.get("identifier") != row.get("trait_id"):
                raise GroundingError(f"{row['candidate_id']}: record identifier changed")
            try:
                updated, row_changed = _install_example(record, row)
            except GroundingError as exc:
                record_install_errors.append(
                    f"{row['candidate_id']} ({row.get('trait_id')} / {row.get('protein_id')}): {exc}"
                )
                continue
            if row_changed and original_sha != row.get("record_sha256"):
                stale_selected_preimages.append(
                    f"{row['candidate_id']}: stale:record_changed_since_resolve"
                )
            record = updated
            changed = changed or row_changed
            unchanged += int(not row_changed)
        prospective_records[path] = record
        if not changed:
            prospective_sha256[path] = original_sha
            continue
        pending_splices.append((path, original_text, original_sha, record))
    if record_install_errors:
        raise GroundingError("\n".join([*record_install_errors, *stale_selected_preimages]))
    for path, original_text, original_sha, record in pending_splices:
        candidate_text = _replace_examples_block(original_text, record)
        if candidate_text == original_text:
            raise GroundingError(f"{path}: canonical_examples splice made no change")
        prospective_sha256[path] = _text_digest(candidate_text)
        candidates_to_write[path] = (original_sha, candidate_text)
    bindings = _promotion_qualified_record_preflight(
        selected=effective_selected,
        selected_evidence=selected_evidence,
        approvals=approvals,
        durable_bindings=existing_bindings,
        durable_records=durable_bound_records,
        durable_replay_rows=durable_replay_rows,
        prospective_records=prospective_records,
        prospective_sha256=prospective_sha256,
        args=args,
        traits_root=traits_root,
    )
    if stale_selected_preimages:
        raise GroundingError("\n".join(stale_selected_preimages))
    hierarchy_index: dict[str, frozenset[str]] = {}
    if any(row.get("source_trait_id") != row.get("trait_id") for row in effective_selected) or any(
        _record_has_inheritance(record) for record in prospective_records.values()
    ):
        # Whole records are validated below, so an example inherited in an earlier batch
        # needs the index even when this batch's own rows are exact (#1038).
        from go_true_path import union_index
        from validate_uniprot_grounding import build_hierarchy_index

        hierarchy_index, hierarchy_findings = build_hierarchy_index(
            sorted(traits_root.rglob("*.yaml")), go_edges=go_edges_path
        )
        if hierarchy_findings:
            detail = "; ".join(
                f"{finding.code}: {finding.message}" for finding in hierarchy_findings[:3]
            )
            raise GroundingError(f"trait hierarchy validation rejected preflight: {detail}")
        # The edges this batch installs, so its own paths validate before the write.
        hierarchy_index = union_index(hierarchy_index, go_edges)
    for path in sorted(prospective_records):
        semantic_errors = _semantic_errors_for_record(
            prospective_records[path],
            registry,
            path,
            evidence_registry=evidence_registry,
            hierarchy_index=hierarchy_index,
            **installed_proof,
        )
        if semantic_errors:
            detail = "; ".join(
                f"{finding.code}: {finding.message}" for finding in semantic_errors[:3]
            )
            raise GroundingError(f"{path}: semantic validation rejected preflight: {detail}")
        candidate = candidates_to_write.get(path)
        if candidate is None:
            continue
        strict_errors = _strict_errors_for_text(candidate[1])
        if strict_errors:
            detail = "; ".join(error.get("message", "") for error in strict_errors[:3])
            raise GroundingError(f"{path}: strict validation rejected preflight: {detail}")
    if set(bindings) != set(evidence_registry):
        missing = sorted(set(evidence_registry) - set(bindings))
        extra = sorted(set(bindings) - set(evidence_registry))
        raise GroundingError(
            "prospective qualified-record bindings do not exactly cover merged durable "
            f"evidence; missing={missing[:5]}, extra={extra[:5]}"
        )
    bindings_text = _registry_text(bindings)
    bindings_changed = durable_bindings_digest != _text_digest(bindings_text)
    action = "APPLY" if args.apply else "DRY-RUN"
    print(
        f"{action}: {len(selected):,} approved candidate(s), "
        f"{len(candidates_to_write):,} record write(s), {unchanged:,} already present; "
        f"durable registries: {len(registry):,} protein(s), "
        f"{len(evidence_registry):,} evidence row(s), "
        f"{len(bindings):,} qualified-record binding(s), "
        f"{len(merged_memberships):,} membership row(s) in this merge"
    )
    if not args.apply:
        print(
            "No durable registries or trait records written; pass --apply after "
            "reviewing this preflight."
        )
        return 0
    # Recheck every durable artifact and trait immediately before the first mutation.
    if archive_fact is not None:
        from archived_rhea_control import check_history

        try:
            check_history(args.archive_history, selected[0], args.acknowledge_archive_review)
            if args.approved.read_bytes() != approval_bytes:
                raise GroundingError("archive approval changed before installation")
        except (ValueError, OSError) as exc:
            raise GroundingError(f"archive decision recheck failed: {exc}") from exc
    # Atomic replacement prevents torn files; these comparisons also avoid overwriting
    # a curator edit that landed between batch preflight and commit.
    durable_changed_during_preflight = []
    durable_expectations = [
        (args.durable_protein_registry.resolve(), durable_registry_digest),
        (args.durable_evidence_registry.resolve(), durable_evidence_digest),
        (args.durable_qualified_record_bindings.resolve(), durable_bindings_digest),
    ]
    if membership_selected:
        durable_expectations.append(
            (
                args.durable_membership_registry.resolve(),
                durable_membership_digest,
            )
        )
    if go_edges_changed:
        durable_expectations.append((go_edges_path, go_edges_digest))
    for path, expected_digest in durable_expectations:
        if _artifact_digest(path) != expected_digest:
            durable_changed_during_preflight.append(path)
    record_expectations = dict(durable_bound_record_sha256)
    record_expectations.update(
        {path: expected_sha for path, (expected_sha, _) in candidates_to_write.items()}
    )
    changed_during_preflight = [
        path
        for path, expected_sha in record_expectations.items()
        if _text_digest(path.read_text(encoding="utf-8")) != expected_sha
    ]
    if durable_changed_during_preflight:
        raise GroundingError(
            "durable registry artifact(s) changed during promotion preflight: "
            + ", ".join(str(path) for path in sorted(durable_changed_during_preflight)[:5])
        )
    if changed_during_preflight:
        raise GroundingError(
            "record(s) changed during promotion preflight: "
            + ", ".join(str(path) for path in sorted(changed_during_preflight)[:5])
        )
    # Install normalized registries and their receipt generation before trait mutation.
    # The transaction helper restores exact preimages after any in-process failure.
    artifact_updates: list[tuple[Path, str]] = []
    if go_edges_changed:
        artifact_updates.append((args.durable_go_edges, go_edges_text))
    if membership_changed:
        artifact_updates.append((args.durable_membership_registry, membership_text))
    if registry_changed:
        artifact_updates.append((args.durable_protein_registry, registry_text))
    if evidence_changed:
        artifact_updates.append((args.durable_evidence_registry, evidence_text))
    if bindings_changed:
        artifact_updates.append((args.durable_qualified_record_bindings, bindings_text))
    if any(item.get("evidence_source") == "IEDB" for item in evidence_registry.values()):
        from iedb_peptide_grounding import assert_source_unchanged

        try:
            assert_source_unchanged()
        except (OSError, ValueError) as exc:
            raise GroundingError(f"IEDB source changed during promotion preflight: {exc}") from exc
    if any(item.get("evidence_source") == "M-CSA" for item in evidence_registry.values()):
        from mcsa_native_grounding import assert_source_unchanged

        try:
            assert_source_unchanged()
        except (OSError, ValueError) as exc:
            raise GroundingError(f"M-CSA source changed during promotion preflight: {exc}") from exc
    from interpro_native_grounding import assert_source_unchanged, is_native_source

    for source in {item.get("provider_source") for item in evidence_registry.values()
                   if is_native_source(item.get("provider_source"))}:
        try:
            assert_source_unchanged(source)
        except (OSError, ValueError) as exc:
            raise GroundingError(f"native InterPro source changed during promotion: {exc}") from exc
    _install_promotion_transaction(
        artifact_updates,
        {path: candidate_text for path, (_sha, candidate_text) in candidates_to_write.items()},
    )
    print(
        f"WROTE {int(go_edges_changed) + int(membership_changed) + int(registry_changed) + int(evidence_changed) + int(bindings_changed):,} "
        "durable registry "
        "artifact(s) before trait mutation"
    )
    print(f"WROTE {len(candidates_to_write):,} validated trait record(s)")
    return 0


def prepare_iedb_source(args: argparse.Namespace) -> int:
    """Install reviewed immutable provider input, independently of trait promotion."""
    from iedb_peptide_grounding import SOURCE_PINS, SOURCE_SHA256, source_path
    from iedb_peptide_snapshot import verify_snapshot

    try:
        raw = args.snapshot.read_bytes()
        verified = verify_snapshot(raw, SOURCE_SHA256, SOURCE_PINS)
        destination = source_path()
        if destination.is_symlink():
            raise GroundingError("IEDB source destination cannot be a symlink")
        if destination.exists():
            if destination.read_bytes() != raw:
                raise GroundingError("IEDB source destination already contains different bytes")
            print(f"UNCHANGED: {len(verified.facts):,} reviewed IEDB source facts already installed")
            return 0
        print(f"{'APPLY' if args.apply else 'DRY-RUN'}: {len(verified.facts):,} reviewed IEDB "
              "source facts; no trait, protein, evidence or qualification writes")
        if args.apply:
            _atomic_bytes(destination, raw, create_only=True)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise GroundingError(f"IEDB source preparation rejected: {exc}") from exc
    return 0


def prepare_mcsa_source(args: argparse.Namespace) -> int:
    """Install only the reviewed immutable native source input; never qualify traits."""
    from mcsa_native_grounding import SOURCE_PINS, SOURCE_SHA256, source_path
    from mcsa_native_snapshot import verify_snapshot

    try:
        raw = args.snapshot.read_bytes()
        verified = verify_snapshot(raw, SOURCE_SHA256, SOURCE_PINS)
        destination = source_path()
        if destination.is_symlink():
            raise GroundingError("M-CSA source destination cannot be a symlink")
        if destination.exists():
            if destination.read_bytes() != raw:
                raise GroundingError("M-CSA source destination already contains different bytes")
            print(f"UNCHANGED: {len(verified.facts):,} reviewed M-CSA source facts already installed")
            return 0
        print(f"{'APPLY' if args.apply else 'DRY-RUN'}: {len(verified.facts):,} reviewed M-CSA "
              "source facts; no trait, protein, evidence or qualification writes")
        if args.apply:
            _atomic_bytes(destination, raw, create_only=True)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise GroundingError(f"M-CSA source preparation rejected: {exc}") from exc
    return 0


def prepare_interpro_native_source(args: argparse.Namespace) -> int:
    """Install only an independently registered complete source snapshot."""
    from interpro_native_grounding import SOURCE_DIRECTORY, SOURCES, source_path
    from interpro_native_snapshot import sha, verify_snapshot

    try:
        raw = args.snapshot.read_bytes()
        name = SOURCE_DIRECTORY + sha(raw) + ".json"
        destination = source_path(name)  # refuses unregistered bytes and unsafe paths
        expected, pins = SOURCES[name]
        verified = verify_snapshot(raw, expected, dict(pins))
        if destination.exists():
            if destination.read_bytes() != raw:
                raise GroundingError("native InterPro source destination contains different bytes")
            print(f"UNCHANGED: {len(verified.sets):,} native location sets already installed")
            return 0
        print(f"{'APPLY' if args.apply else 'DRY-RUN'}: {len(verified.sets):,} native location "
              "sets; no trait, protein, evidence or qualification writes")
        if args.apply:
            _atomic_bytes(destination, raw, create_only=True)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise GroundingError(f"native InterPro source preparation rejected: {exc}") from exc
    return 0


def _parser() -> argparse.ArgumentParser:
    # allow_abbrev=False everywhere: the batch recipes forbid their fixed flags by exact
    # name, and a prefix such as --interpro-f would otherwise slip past them (#1080).
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subparsers = parser.add_subparsers(dest="command", required=True)
    resolver = subparsers.add_parser(
        "resolve", help="resolve candidates without writing traits", allow_abbrev=False
    )
    resolver.add_argument("--queue", type=Path, required=True, help="candidate JSONL ledger")
    resolver.add_argument("--providers", default="protein-registry,interpro")
    resolver.add_argument(
        "--batch",
        required=True,
        help="required exact batch/batch_id filter; unlabelled rows are never selected",
    )
    resolver.add_argument("--limit", type=int, help="debug-only deterministic input cap")
    resolver.add_argument(
        "--replace-staging-outputs",
        action="store_true",
        help=(
            "replace ProteinReference/GroundingEvidence staging outputs with the exact "
            "final QUALIFIED projection; incompatible with --limit"
        ),
    )
    resolver.add_argument("--traits", type=Path, default=DEFAULT_TRAITS)
    resolver.add_argument("--residue-frame", type=Path, default=DEFAULT_RESIDUE_FRAME)
    resolver.add_argument("--interpro-frame", type=Path, default=DEFAULT_INTERPRO_FRAME)
    resolver.add_argument(
        "--interpro-grouped-frame",
        type=Path,
        default=DEFAULT_INTERPRO_GROUPED_FRAME,
    )
    resolver.add_argument("--profiles", type=Path, default=DEFAULT_PROFILES)
    resolver.add_argument(
        "--prints-manifest",
        type=Path,
        default=DEFAULT_PRINTS_MANIFEST,
        help="content-addressed PRINTS raw-snapshot manifest",
    )
    resolver.add_argument(
        "--prints-api",
        type=Path,
        default=DEFAULT_PRINTS_API,
        help="captured PRINTS InterPro API JSONL bound by --prints-manifest",
    )
    resolver.add_argument(
        "--prints-kdat",
        type=Path,
        default=DEFAULT_PRINTS_KDAT,
        help="checksum-pinned PRINTS KDAT bound by --prints-manifest",
    )
    resolver.add_argument(
        "--prints-hierarchy",
        type=Path,
        default=DEFAULT_PRINTS_HIERARCHY,
        help="canonical PRINTS hierarchy JSONL bound by --prints-manifest",
    )
    resolver.add_argument(
        "--interpro-xml",
        type=Path,
        default=DEFAULT_INTERPRO_XML,
        help=(
            "InterPro XML used for record-content replay and whose PRINTS integrations "
            "are bound by --prints-manifest"
        ),
    )
    resolver.add_argument(
        "--interpro-xml-sha256",
        default=INTERPRO_109_XML_SHA256,
        help="required SHA-256 of --interpro-xml for record-content replay",
    )
    resolver.add_argument("--pfam-clans", type=Path, default=DEFAULT_CONTENT_GATE_PFAM_CLANS)
    resolver.add_argument("--pfam-clans-sha256", default=PFAM_A_CLANS_SHA256)
    resolver.add_argument("--pfam-types", type=Path, default=DEFAULT_CONTENT_GATE_PFAM_TYPES)
    resolver.add_argument("--pfam-types-sha256", default=PFAM_TYPES_SHA256)
    resolver.add_argument(
        "--panther-classifications",
        type=Path,
        default=DEFAULT_CONTENT_GATE_PANTHER_CLASSIFICATIONS,
    )
    resolver.add_argument(
        "--panther-classifications-sha256",
        default=PANTHER_19_CLASSIFICATIONS_SHA256,
    )
    resolver.add_argument(
        "--protein-registry", type=Path, help="optional authoritative input registry"
    )
    resolver.add_argument(
        "--fetch-receipt",
        type=Path,
        help="canonical completed UniProt fetch-generation receipt",
    )
    resolver.add_argument(
        "--fetch-request-plan",
        type=Path,
        help="canonical request plan independently supplied for receipt verification",
    )
    resolver.add_argument(
        "--selector-manifest",
        type=Path,
        help="exact selector manifest bound by the fetch request plan",
    )
    resolver.add_argument(
        "--membership-registry",
        type=Path,
        help="release-pinned UniProt databaseCrossReferences staging JSONL",
    )
    resolver.add_argument(
        "--registry-blocked",
        type=Path,
        help="exact blocked-accession TSV bound by the fetch receipt",
    )
    resolver.add_argument(
        "--expect-uniprot-release",
        help="exact YYYY_NN release required from the verified request plan and receipt",
    )
    resolver.add_argument(
        "--allow-offline-uniprot-fixture",
        action="store_true",
        help="test-only: admit a verified OFFLINE_FIXTURE UniProt fetch generation",
    )
    resolver.add_argument(
        "--allow-unreceipted-inputs",
        action="store_true",
        help="explicit historical/non-bounded resolver path without a fetch receipt",
    )
    resolver.add_argument(
        "--sifts-registry",
        type=Path,
        help="content-addressed residue-level PDBe SIFTS mapping provider JSONL",
    )
    resolver.add_argument(
        "--pdxk-source-root", type=Path, help="pinned 4EN4 native source directory"
    )
    resolver.add_argument("--pdxk-receipt-root", type=Path, help="verified 4EN4 receipt directory")
    resolver.add_argument(
        "--allow-offline-sifts-fixtures",
        action="store_true",
        help="test-only: admit explicitly marked offline SIFTS fixture mappings",
    )
    resolver.add_argument(
        "--durable-membership-registry",
        type=Path,
        default=DEFAULT_DURABLE_MEMBERSHIP_REGISTRY,
        help="future durable provider path recorded in membership GroundingEvidence",
    )
    resolver.add_argument(
        "--go-obo",
        type=Path,
        default=DEFAULT_GO_OBO,
        help="local go-basic.obo for GO true-path inheritance; skipped if absent (#1002)",
    )
    resolver.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR / "resolved.jsonl")
    resolver.add_argument("--review", type=Path, default=DEFAULT_OUT_DIR / "review.tsv")
    resolver.add_argument(
        "--registry-out", type=Path, default=DEFAULT_OUT_DIR / "protein_registry.jsonl"
    )
    resolver.add_argument("--evidence-out", type=Path, default=DEFAULT_EVIDENCE_REGISTRY)
    resolver.add_argument("--fail-on-rejected", action="store_true")
    resolver.set_defaults(func=resolve)

    promoter = subparsers.add_parser(
        "promote", help="promote explicitly approved rows", allow_abbrev=False
    )
    promoter.add_argument("--resolved", type=Path, required=True)
    promoter.add_argument("--approved", type=Path, required=True)
    promoter.add_argument("--archived-rhea-control", type=Path,
                          help="original pinned #2007 control receipt for archive-only replay")
    promoter.add_argument("--archive-history", type=Path,
                          help="PTM checkout holding prior review batches and structured reviews")
    promoter.add_argument("--acknowledge-archive-review", metavar="REVIEW_ID",
                          help="acknowledge a pinned archive observation, separate from approval")
    promoter.add_argument("--archive-owner-cleared", action="store_true",
                          help="attest separate owner clearance for the exact archive approval digest")
    promoter.add_argument(
        "--approved-sha256", help="independently supplied SHA-256 of the complete --approved TSV"
    )
    promoter.add_argument("--traits", type=Path, default=DEFAULT_TRAITS)
    promoter.add_argument("--pdxk-fixture-root", type=Path, help="separate three-record private rehearsal checkout")
    from validate_uniprot_grounding import add_pdxk_replay_arguments

    add_pdxk_replay_arguments(promoter)
    promoter.add_argument(
        "--protein-registry",
        type=Path,
        help="reviewed staging ProteinReference registry (default: beside --resolved)",
    )
    promoter.add_argument(
        "--evidence-registry",
        type=Path,
        help="reviewed staging GroundingEvidence registry (default: beside --resolved)",
    )
    promoter.add_argument(
        "--membership-registry",
        type=Path,
        help="reviewed staging UniProt membership snapshot (default: beside --resolved)",
    )
    promoter.add_argument(
        "--sifts-registry",
        type=Path,
        help="reviewed ECOD/PDBe SIFTS mapping provider (default: beside --resolved)",
    )
    promoter.add_argument(
        "--fetch-request-plan",
        type=Path,
        help="the batch's UniProt fetch request plan (required for ComplexPortal/Rhea/GO facts)",
    )
    promoter.add_argument(
        "--fetch-receipt",
        type=Path,
        help="the batch's UniProt fetch receipt (required for ComplexPortal/Rhea/GO facts)",
    )
    promoter.add_argument(
        "--allow-offline-uniprot-fixture",
        action="store_true",
        help="tests only: accept an OFFLINE_FIXTURE fetch receipt for UniProt-lane facts",
    )
    promoter.add_argument(
        "--durable-protein-registry",
        type=Path,
        default=DEFAULT_DURABLE_PROTEIN_REGISTRY,
        help=f"durable approved ProteinReference output (default: {DEFAULT_DURABLE_PROTEIN_REGISTRY})",
    )
    promoter.add_argument(
        "--durable-evidence-registry",
        type=Path,
        default=DEFAULT_DURABLE_EVIDENCE_REGISTRY,
        help=f"durable approved GroundingEvidence output (default: {DEFAULT_DURABLE_EVIDENCE_REGISTRY})",
    )
    promoter.add_argument(
        "--durable-membership-registry",
        type=Path,
        default=DEFAULT_DURABLE_MEMBERSHIP_REGISTRY,
        help=(
            "durable approved UniProt membership output "
            f"(default: {DEFAULT_DURABLE_MEMBERSHIP_REGISTRY})"
        ),
    )
    promoter.add_argument(
        "--durable-go-edges",
        type=Path,
        default=DEFAULT_GO_EDGES,
        help=f"tracked GO true-path edges (default: {DEFAULT_GO_EDGES})",
    )
    promoter.add_argument(
        "--go-obo",
        type=Path,
        default=DEFAULT_GO_OBO,
        help="local go-basic.obo that proves each GO true-path edge before install",
    )
    promoter.add_argument(
        "--durable-qualified-record-bindings",
        type=Path,
        default=DEFAULT_DURABLE_QUALIFIED_RECORD_BINDINGS,
        help=(
            "transactional evidence-to-record content-gate receipts "
            f"(default: {DEFAULT_DURABLE_QUALIFIED_RECORD_BINDINGS})"
        ),
    )
    promoter.add_argument("--residue-frame", type=Path)
    promoter.add_argument("--interpro-frame", type=Path)
    promoter.add_argument("--interpro-grouped-frame", type=Path)
    promoter.add_argument("--profiles", type=Path)
    promoter.add_argument("--interpro-xml", type=Path, default=DEFAULT_INTERPRO_XML)
    promoter.add_argument("--interpro-xml-sha256", default=INTERPRO_109_XML_SHA256)
    promoter.add_argument("--pfam-clans", type=Path, default=DEFAULT_CONTENT_GATE_PFAM_CLANS)
    promoter.add_argument("--pfam-clans-sha256", default=PFAM_A_CLANS_SHA256)
    promoter.add_argument("--pfam-types", type=Path, default=DEFAULT_CONTENT_GATE_PFAM_TYPES)
    promoter.add_argument("--pfam-types-sha256", default=PFAM_TYPES_SHA256)
    promoter.add_argument(
        "--panther-classifications",
        type=Path,
        default=DEFAULT_CONTENT_GATE_PANTHER_CLASSIFICATIONS,
    )
    promoter.add_argument(
        "--panther-classifications-sha256",
        default=PANTHER_19_CLASSIFICATIONS_SHA256,
    )
    promoter.add_argument(
        "--max-batch",
        type=int,
        default=MAX_PROMOTION_BATCH,
        help=f"review batch cap; cannot exceed {MAX_PROMOTION_BATCH}",
    )
    promoter.add_argument(
        "--min-source-reviews",
        type=int,
        default=MIN_SOURCE_REVIEWS,
        help=(
            "minimum decided unique trait records per promoted source, capped by "
            f"available records (default: {MIN_SOURCE_REVIEWS})"
        ),
    )
    promoter.add_argument(
        "--enrich-existing-examples",
        action="store_true",
        help=(
            "allow reviewed distinct existing proteins on the same trait; every selected "
            "protein must already occur exactly once, with at most one approval per "
            "trait/protein pair. Updates protein and taxon labels to the UniProt values. "
            "The candidate cap and all evidence and review checks still apply."
        ),
    )
    promoter.add_argument(
        "--apply",
        action="store_true",
        help="atomically install durable registries, then write validated trait records",
    )
    promoter.set_defaults(func=promote)
    from elife_metallophore_grounding import add_subcommands

    add_subcommands(subparsers)
    iedb = subparsers.add_parser(
        "iedb-prepare-source", help="prepare a reviewed immutable IEDB source input",
    )
    iedb.add_argument("--snapshot", type=Path, required=True)
    iedb.add_argument("--apply", action="store_true")
    iedb.set_defaults(func=prepare_iedb_source)
    mcsa = subparsers.add_parser(
        "mcsa-prepare-source", help="prepare a reviewed immutable M-CSA native source input",
    )
    mcsa.add_argument("--snapshot", type=Path, required=True)
    mcsa.add_argument("--apply", action="store_true")
    mcsa.set_defaults(func=prepare_mcsa_source)
    native = subparsers.add_parser(
        "interpro-native-prepare-source", help="prepare a registered complete native InterPro source",
    )
    native.add_argument("--snapshot", type=Path, required=True)
    native.add_argument("--apply", action="store_true")
    native.set_defaults(func=prepare_interpro_native_source)
    return parser


def _promotion_lock_directories(args: argparse.Namespace) -> list[Path]:
    """Every directory ``promote --apply`` writes a durable registry into, once each.

    That is ``data/grounding`` alone for the default outputs.  The outputs may be split
    across directories, and each one is locked, so no other promote, eLife promote or
    migration can write any of them concurrently.  Call it only after
    ``_validate_durable_paths``, which keeps every output, and so every directory here,
    outside the trait roots and outside any sharded registry: a lock file must never be
    created there.  Directories are deduplicated by filesystem identity and sorted, so
    concurrent writers take them in one order.
    """

    directories: dict[tuple[Any, ...], Path] = {}
    for output in (
        args.durable_protein_registry,
        args.durable_evidence_registry,
        args.durable_membership_registry,
        args.durable_qualified_record_bindings,
    ):
        directory = output.resolve().parent
        directories.setdefault(_physical_path_key(directory), directory)
    return sorted(directories.values())


def _default_promote_sibling(resolved: Path, filename: str) -> Path:
    """Resolve a staging registry beside ``--resolved``, preferring ``<batch>.<filename>``."""

    resolved_path = resolved.resolve()
    parent = resolved_path.parent
    name = resolved_path.name
    suffix = ".resolved.jsonl"
    if name.endswith(suffix) and len(name) > len(suffix):
        stem = name[: -len(suffix)]
        prefixed = parent / f"{stem}.{filename}"
        if prefixed.is_file():
            return prefixed
    return parent / filename


def _default_optional_promote_sibling(resolved: Path, filename: str) -> Path | None:
    """Resolve an optional stem-prefixed batch artifact beside ``--resolved`` when present."""

    resolved_path = resolved.resolve()
    parent = resolved_path.parent
    name = resolved_path.name
    suffix = ".resolved.jsonl"
    if name.endswith(suffix) and len(name) > len(suffix):
        stem = name[: -len(suffix)]
        prefixed = parent / f"{stem}.{filename}"
        if prefixed.is_file():
            return prefixed
    return None


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "resolve" and args.protein_registry:
        if args.protein_registry.resolve() == args.registry_out.resolve():
            raise SystemExit("input --protein-registry and --registry-out must differ")
    if args.command == "promote" and args.protein_registry is None:
        args.protein_registry = _default_promote_sibling(
            args.resolved, "protein_registry.jsonl"
        )
    if args.command == "promote" and args.evidence_registry is None:
        args.evidence_registry = _default_promote_sibling(
            args.resolved, "occurrence_evidence.jsonl"
        )
    if args.command == "promote" and args.membership_registry is None:
        args.membership_registry = _default_promote_sibling(
            args.resolved, "uniprot_memberships.jsonl"
        )
    if args.command == "promote" and args.sifts_registry is None:
        args.sifts_registry = _default_promote_sibling(
            args.resolved, "sifts_mappings.jsonl"
        )
    if args.command == "promote" and args.fetch_request_plan is None:
        args.fetch_request_plan = _default_optional_promote_sibling(
            args.resolved, "uniprot_fetch_plan.json"
        )
    if args.command == "promote" and args.fetch_receipt is None:
        args.fetch_receipt = _default_optional_promote_sibling(
            args.resolved, "uniprot_fetch_receipt.json"
        )
    try:
        if args.command == "promote" and args.apply:
            # One writer at a time per registry directory (#801); dry runs never lock.
            # Validate first, so the lock is never taken, or its file created, where the
            # promotion would then refuse to write.
            _validate_durable_paths(args, args.traits.resolve())
            with ExitStack() as locks:
                for directory in _promotion_lock_directories(args):
                    locks.enter_context(layout.registry_lock(directory))
                return args.func(args)
        return args.func(args)
    except (GroundingError, layout.RegistryLayoutError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
