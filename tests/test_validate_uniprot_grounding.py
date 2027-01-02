"""Semantic gates for release-pinned, record-specific UniProt examples."""

from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

import pytest
import yaml
from linkml.validator import Validator
from linkml.validator.plugins import JsonschemaValidationPlugin
from linkml.validator.report import Severity

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import validate_uniprot_grounding as V  # noqa: E402
import grounding_registry_layout as layout  # noqa: E402
import uniprot_membership_snapshot as M  # noqa: E402
from validate_strict import validate_one  # noqa: E402


SEQUENCE = "MSTACDEFGHIKLMNPQRSTVWY"
CHECKSUM = hashlib.sha256(SEQUENCE.encode("ascii")).hexdigest()
PROVIDER_ENTRY_CHECKSUM = V._value_digest([{"start": 2, "end": 4}])
EVIDENCE_REGISTRY: dict[str, dict] = {}


def reference(protein_id: str = "UniProtKB:P12345", **changes: object) -> dict:
    value = {
        "protein_id": protein_id,
        "protein_label": "Example protein",
        "taxon_id": "NCBITaxon:9606",
        "taxon_label": "Homo sapiens",
        "sequence": SEQUENCE,
        "sequence_length": len(SEQUENCE),
        "sequence_sha256": CHECKSUM,
        "reviewed": True,
        "uniprot_release": "2026_02",
    }
    if protein_id.endswith("-2"):
        value["isoform"] = 2
    value.update(changes)
    return value


def occurrence(
    *,
    provider_kind: str | None = None,
    provider_source: str = "data/raw/interpro/protein2ipr.json",
    provider_release: str | None = None,
    provider_entry_sha256: str = PROVIDER_ENTRY_CHECKSUM,
    **changes: object,
) -> dict:
    value = {
        "trait_id": "PROSITE:PS00001",
        "protein_id": "UniProtKB:P12345",
        "scope": "LOCALIZED",
        "coordinate_frame": "UNIPROT_CANONICAL",
        "intervals": [{"start": 2, "end": 4, "expected_sequence": "STA"}],
        "source_trait_id": "PROSITE:PS00001",
        "mapping_method": "INTERPRO_MATCH",
        "evidence_source": "InterPro",
        "source_release": "109.0",
        "sequence_sha256": CHECKSUM,
        "qualification_status": "QUALIFIED",
    }
    value.update(changes)
    method = str(value.get("mapping_method"))
    provider_kind = provider_kind or {
        "UNIPROT_FEATURE": "UNIPROT",
        "INTERPRO_MATCH": "INTERPRO",
        "SIFTS_RESIDUE_MAPPING": "SIFTS",
    }.get(method, "SOURCE_DATABASE")
    provider_release = provider_release or str(value.get("source_release"))
    evidence = V.build_grounding_evidence(
        value,
        provider_kind=provider_kind,
        provider_source=provider_source,
        provider_release=provider_release,
        provider_entry_sha256=provider_entry_sha256,
    )
    value["source_evidence_id"] = evidence["evidence_id"]
    EVIDENCE_REGISTRY[evidence["evidence_id"]] = evidence
    return value


def example(**changes: object) -> dict:
    value = {
        "protein_id": "UniProtKB:P12345",
        "protein_label": "Example protein",
        "taxon_id": "NCBITaxon:9606",
        "taxon_label": "Homo sapiens",
        "sequence_length": len(SEQUENCE),
        "sequence_sha256": CHECKSUM,
        "uniprot_release": "2026_02",
        "qualification_status": "QUALIFIED",
        "source": "UNIPROT_GROUNDING",
        "trait_occurrences": [occurrence()],
    }
    value.update(changes)
    return value


def record(**changes: object) -> dict:
    value = {
        "identifier": "PROSITE:PS00001",
        "label": "example motif",
        "trait_axis": "SEQUENCE",
        "trait_category": "SEQ_MOTIF",
        "residue_sequence": "STA",
        "canonical_examples": [example()],
    }
    value.update(changes)
    return value


def codes(findings: list[V.Finding]) -> set[str]:
    return {finding.code for finding in findings}


def membership_cli_fixture(
    tmp_path: Path,
    *,
    trait_id: str = "PANTHER:PTHR12345",
    method: str = "SOURCE_MEMBERSHIP",
    category: str = "FUNC_PROTEIN_FAMILY",
    entry: dict | None = None,
) -> dict[str, object]:
    """Write one complete, exact UniProt fact validation fixture (membership by default)."""

    membership_path = tmp_path / "uniprot_memberships.jsonl"
    membership = M.extract_entry_memberships(
        entry
        or {
            "uniProtKBCrossReferences": [
                {
                    "database": "PANTHER",
                    "id": "PTHR12345",
                    "properties": [{"key": "family", "value": "fixture"}],
                }
            ]
        },
        protein_id="UniProtKB:P12345",
        sequence_sha256=CHECKSUM,
        uniprot_release="2026_02",
    )[0]
    membership_path.write_text(M.dump_memberships([membership]), encoding="utf-8")
    whole_occurrence = occurrence(
        trait_id=trait_id,
        source_trait_id=trait_id,
        scope="WHOLE_PROTEIN",
        coordinate_frame=None,
        intervals=None,
        mapping_method=method,
        evidence_source="UniProtKB",
        source_release="2026_02",
        provider_kind="UNIPROT",
        provider_source=str(membership_path.resolve()),
        provider_release="2026_02",
        provider_entry_sha256=M.membership_entry_sha256(membership),
    )
    whole_occurrence.pop("coordinate_frame")
    whole_occurrence.pop("intervals")
    whole_record = record(
        identifier=trait_id,
        trait_axis="FUNCTION",
        trait_category=category,
        residue_sequence=None,
        canonical_examples=[example(trait_occurrences=[whole_occurrence])],
    )
    whole_record.pop("residue_sequence")
    trait_path = tmp_path / "trait.yaml"
    trait_path.write_text(yaml.safe_dump(whole_record, sort_keys=False), encoding="utf-8")
    registry_path = tmp_path / "protein_registry.jsonl"
    registry_path.write_text(json.dumps(reference()) + "\n", encoding="utf-8")
    evidence = EVIDENCE_REGISTRY[whole_occurrence["source_evidence_id"]]
    evidence_path = tmp_path / "occurrence_evidence.jsonl"
    evidence_path.write_text(json.dumps(evidence) + "\n", encoding="utf-8")
    return {
        "membership": membership,
        "membership_path": membership_path,
        "occurrence": whole_occurrence,
        "record": whole_record,
        "trait_path": trait_path,
        "registry_path": registry_path,
        "evidence": evidence,
        "evidence_path": evidence_path,
    }


def qualified_record_binding(
    evidence_id: str,
    record_path: str,
    record_text: str,
    **changes: object,
) -> dict:
    from ground_uniprot_examples import derive_candidate_id

    evidence = EVIDENCE_REGISTRY[evidence_id]
    candidate_id = derive_candidate_id({**evidence, "uniprot_release": reference()["uniprot_release"]})
    projection = {
        "schema_version": 1,
        "record_identifier": "PROSITE:PS00001",
        "candidate": {
            "candidate_id": candidate_id,
            "trait_id": "PROSITE:PS00001",
            "source_trait_id": "PROSITE:PS00001",
            "mapping_method": "INTERPRO_MATCH",
            "scope": "LOCALIZED",
            "sequence_length": len(SEQUENCE),
            "intervals": [{"start": 2, "end": 4}],
        },
        "findings": [],
    }
    value = {
        "schema_version": 1,
        "evidence_id": evidence_id,
        "candidate_id": projection["candidate"]["candidate_id"],
        "trait_id": "PROSITE:PS00001",
        "record_path": record_path,
        "record_sha256": hashlib.sha256(record_text.encode("utf-8")).hexdigest(),
        "content_gate_projection": projection,
        "content_gate_digest": V._value_digest(projection),
    }
    value.update(changes)
    return value


def qualified_binding_fixture(tmp_path: Path) -> dict[str, object]:
    repo = tmp_path / "repo"
    traits = repo / "data" / "traits"
    trait_path = traits / "fixture.yaml"
    grounded_record = record()
    record_text = yaml.safe_dump(grounded_record, sort_keys=False)
    trait_path.parent.mkdir(parents=True)
    trait_path.write_text(record_text, encoding="utf-8")
    occurrence = grounded_record["canonical_examples"][0]["trait_occurrences"][0]
    evidence_id = occurrence["source_evidence_id"]
    evidence = EVIDENCE_REGISTRY[evidence_id]
    binding = qualified_record_binding(
        evidence_id,
        "data/traits/fixture.yaml",
        record_text,
    )
    binding_path = repo / "data" / "grounding" / "qualified_record_bindings.jsonl"
    binding_path.parent.mkdir(parents=True)
    (binding_path.parent / "protein_registry.jsonl").write_text(json.dumps(reference()) + "\n")

    binding_path.write_text(json.dumps(binding) + "\n", encoding="utf-8")
    return {
        "repo": repo,
        "traits": traits,
        "trait_path": trait_path,
        "record": grounded_record,
        "record_text": record_text,
        "evidence_id": evidence_id,
        "evidence": evidence,
        "binding": binding,
        "binding_path": binding_path,
    }


def validate_record(
    value: object,
    registry: dict[str, dict],
    **kwargs: object,
) -> list[V.Finding]:
    kwargs.setdefault("evidence_registry", EVIDENCE_REGISTRY)
    return V.validate_record(value, registry, **kwargs)


def test_new_grounding_shape_passes_closed_linkml_validation(tmp_path):
    path = tmp_path / "qualified.yaml"
    path.write_text(yaml.safe_dump(record(), sort_keys=False), encoding="utf-8")
    assert validate_one(path) == []


def test_protein_reference_is_a_closed_standalone_linkml_root():
    validator = Validator(
        schema=str(ROOT / "src/proteintraitsmech/schema/proteintraitsmech.yaml"),
        validation_plugins=[JsonschemaValidationPlugin(closed=True)],
    )
    report = validator.validate(reference(), target_class="ProteinReference")
    assert [result for result in report.results if result.severity == Severity.ERROR] == []

    malformed = reference()
    malformed["unknown_registry_fact"] = "must fail closed"
    report = validator.validate(malformed, target_class="ProteinReference")
    assert any(result.severity == Severity.ERROR for result in report.results)


def test_grounding_evidence_is_a_closed_content_addressed_linkml_root():
    grounded_occurrence = occurrence()
    evidence = EVIDENCE_REGISTRY[grounded_occurrence["source_evidence_id"]]
    validator = Validator(
        schema=str(ROOT / "src/proteintraitsmech/schema/proteintraitsmech.yaml"),
        validation_plugins=[JsonschemaValidationPlugin(closed=True)],
    )
    report = validator.validate(evidence, target_class="GroundingEvidence")
    assert [result for result in report.results if result.severity == Severity.ERROR] == []

    malformed = dict(evidence, unknown_provider_claim="must fail closed")
    report = validator.validate(malformed, target_class="GroundingEvidence")
    assert any(result.severity == Severity.ERROR for result in report.results)


def test_qualified_localized_occurrence_passes_semantic_validation():
    registry = {"UniProtKB:P12345": reference()}
    assert validate_record(record(), registry) == []


def test_coordinate_status_in_closed_schema_and_grounding(tmp_path):
    path = tmp_path / "example.yaml"
    data = record()
    item = data["canonical_examples"][0]
    registry = {"UniProtKB:P12345": reference()}
    for label in ("WITH_COORDINATES", "WITHOUT_COORDINATES", "WHOLE_SEQUENCE"):
        item["coordinate_status"] = label
        path.write_text(yaml.safe_dump(data))
        assert bool(validate_one(path)) == (label == "WHOLE_SEQUENCE")
        findings = codes(validate_record(data, registry))
        assert findings == (set() if label == "WITH_COORDINATES" else {"coordinate_status_mismatch"})


def test_legacy_status_cannot_create_a_location_or_qualify(tmp_path):
    path = tmp_path / "legacy.yaml"
    legacy = {"protein_id": "UniProtKB:P12345", "protein_label": "test", "sequence": SEQUENCE,
              "coordinate_status": "WITHOUT_COORDINATES",
              "features": [{"start": 1, "end": len(SEQUENCE), "feature_type": "CHAIN"}]}
    data = record(canonical_examples=[legacy])
    assert validate_record(data, {}) == []
    assert "legacy_unverified_example" in codes(validate_record(data, {}, require_qualified=True))
    legacy["coordinate_status"] = "WITH_COORDINATES"
    path.write_text(yaml.safe_dump(data))
    assert "qualification_status" not in path.read_text()
    assert codes(V.validate_yaml_file(path, {})) == {"coordinate_status_mismatch"}


def test_coordinate_status_is_per_example_and_accepts_explicit_full_length():
    data = example()
    loc = data["trait_occurrences"][0]
    loc["intervals"] = [{"start": 1, "end": data["sequence_length"]}]
    other = dict(loc, scope="WHOLE_PROTEIN")
    other.pop("intervals")
    other.pop("coordinate_frame")
    data["trait_occurrences"] = [other, loc]
    assert V.coordinate_status(data, loc["trait_id"]) == "WITH_COORDINATES"
    loc.pop("intervals")
    loc["residue_positions"] = [2]
    assert V.coordinate_status(data, loc["trait_id"]) == "WITH_COORDINATES"
    data["trait_occurrences"] = [other]
    assert V.coordinate_status(data, loc["trait_id"]) == "WITHOUT_COORDINATES"


def test_inline_sequence_is_not_required_because_registry_owns_it():
    assert "sequence" not in example()
    assert validate_record(record(), {"UniProtKB:P12345": reference()}) == []


def test_sequence_version_is_verified_when_present_but_not_required():
    registry = {"UniProtKB:P12345": reference(sequence_version=7)}
    assert validate_record(record(), registry) == []
    bad = record(canonical_examples=[example(sequence_version=6)])
    assert "sequence_version_mismatch" in codes(validate_record(bad, registry))


def test_unmarked_existing_example_is_legacy_not_qualified():
    legacy = {
        "identifier": "Pfam:PF00001",
        "label": "legacy",
        "trait_axis": "SEQUENCE",
        "canonical_examples": [
            {
                "protein_id": "UniProtKB:P12345",
                "protein_label": "Old label",
            }
        ],
    }
    assert V.effective_qualification_status(legacy["canonical_examples"][0]) == (
        "LEGACY_UNVERIFIED"
    )
    assert validate_record(legacy, {}) == []
    strict_codes = codes(validate_record(legacy, {}, require_qualified=True))
    assert {"legacy_unverified_example", "no_qualified_example"} <= strict_codes


def test_intermediate_candidate_state_is_rejected_inside_canonical_examples():
    candidate = record(
        canonical_examples=[example(qualification_status="SEQUENCE_VERIFIED", trait_occurrences=[])]
    )
    assert "unqualified_canonical_example" in codes(validate_record(candidate, {}))


def test_example_and_occurrence_must_both_be_qualified():
    registry = {"UniProtKB:P12345": reference()}
    no_occurrence_status = occurrence()
    no_occurrence_status.pop("qualification_status")
    bad = record(canonical_examples=[example(trait_occurrences=[no_occurrence_status])])
    observed = codes(validate_record(bad, registry))
    assert "unqualified_occurrence_in_canonical_example" in observed
    assert "qualified_without_qualified_occurrence" in observed

    bad = record(canonical_examples=[example(qualification_status="LEGACY_UNVERIFIED")])
    assert "qualified_occurrence_on_unqualified_example" in codes(validate_record(bad, registry))


def test_qualified_example_must_resolve_exact_registry_accession():
    observed = codes(validate_record(record(), {}))
    assert "unresolved_protein_reference" in observed


def test_qualified_metadata_and_sequence_snapshot_must_match_registry():
    bad_example = example(
        protein_label="Wrong",
        taxon_id="NCBITaxon:10090",
        taxon_label="Mus musculus",
        sequence_length=999,
        sequence_sha256="0" * 64,
        uniprot_release="2025_01",
        reviewed=False,
        sequence="AAAA",
    )
    observed = codes(
        validate_record(record(canonical_examples=[bad_example]), {"UniProtKB:P12345": reference()})
    )
    assert {
        "protein_label_mismatch",
        "taxon_id_mismatch",
        "taxon_label_mismatch",
        "sequence_length_mismatch",
        "sequence_sha256_mismatch",
        "uniprot_release_mismatch",
        "reviewed_mismatch",
        "inline_sequence_mismatch",
    } <= observed


def test_registry_checks_length_checksum_required_fields_and_unknown_fields(tmp_path):
    bad = reference(
        sequence_length=2,
        sequence_sha256="0" * 64,
        reviewed="yes",
        mystery="value",
    )
    findings = V.validate_protein_reference(bad, path=tmp_path / "registry.jsonl", line=1)
    assert {
        "registry_length_mismatch",
        "registry_checksum_mismatch",
        "registry_invalid_reviewed",
        "registry_unknown_field",
    } <= codes(findings)


def test_fragment_status_is_admitted_only_on_fetch_staging_rows(tmp_path):
    """#1087: fragment status is a fetch-staging qualification input, never durable."""

    path = tmp_path / "registry.jsonl"
    for value in (True, False):
        row = reference(fragment=value)
        assert V.validate_protein_reference(row, path=path, line=1, fetch_staging=True) == []
        assert codes(V.validate_protein_reference(row, path=path, line=1)) == {
            "registry_fetch_staging_only_field"
        }
    assert "registry_invalid_fragment" in codes(
        V.validate_protein_reference(
            reference(fragment="no"), path=path, line=1, fetch_staging=True
        )
    )
    path.write_text(json.dumps(reference(fragment=False)) + "\n", encoding="utf-8")
    _registry, findings = V.load_registry(path)
    assert codes(findings) == {"registry_fetch_staging_only_field"}
    _registry, findings = V.load_registry(path, fetch_staging=True)
    assert findings == []


def test_registry_isoform_suffix_and_coordinate_frame_are_exact(tmp_path):
    canonical_with_isoform = reference(isoform=2)
    assert "canonical_has_isoform" in codes(
        V.validate_protein_reference(canonical_with_isoform, path=tmp_path / "r", line=1)
    )
    wrong_isoform = reference("UniProtKB:P12345-2", isoform=3)
    assert "isoform_mismatch" in codes(
        V.validate_protein_reference(wrong_isoform, path=tmp_path / "r", line=2)
    )

    iso_ref = reference("UniProtKB:P12345-2")
    iso_occurrence = occurrence(
        protein_id="UniProtKB:P12345-2", coordinate_frame="UNIPROT_CANONICAL"
    )
    iso_example = example(protein_id="UniProtKB:P12345-2", trait_occurrences=[iso_occurrence])
    observed = codes(
        validate_record(record(canonical_examples=[iso_example]), {"UniProtKB:P12345-2": iso_ref})
    )
    assert "coordinate_frame_mismatch" in observed


def test_registry_loader_rejects_bad_json_and_duplicate_keys(tmp_path):
    path = tmp_path / "registry.jsonl"
    path.write_text(
        json.dumps(reference()) + "\nnot json\n" + json.dumps(reference()) + "\n",
        encoding="utf-8",
    )
    registry, findings = V.load_registry(path)
    assert list(registry) == ["UniProtKB:P12345"]
    assert {"registry_json_error", "duplicate_registry_key"} <= codes(findings)


def test_evidence_id_is_stable_and_loader_rejects_bad_rows(tmp_path):
    grounded_occurrence = occurrence()
    good = EVIDENCE_REGISTRY[grounded_occurrence["source_evidence_id"]]
    with_explicit_nulls = dict(good, inheritance_path=None, structure_id=None)
    assert V.compute_evidence_id(with_explicit_nulls) == good["evidence_id"]

    unknown = dict(good, unsupported_claim="forged")
    missing = dict(good)
    missing.pop("provider_source")
    missing["evidence_id"] = V.compute_evidence_id(missing)
    bad_provider_digest = dict(good, provider_entry_sha256="not-a-digest")
    bad_provider_digest["evidence_id"] = V.compute_evidence_id(bad_provider_digest)
    bad_content_digest = dict(good, source_release="110.0")
    path = tmp_path / "evidence.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps(good),
                json.dumps(unknown),
                json.dumps(missing),
                json.dumps(bad_provider_digest),
                json.dumps(bad_content_digest),
                json.dumps(good),
                "not-json",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    loaded, findings = V.load_evidence_registry(path)
    assert list(loaded) == [good["evidence_id"]]
    assert {
        "evidence_unknown_field",
        "evidence_missing_field",
        "invalid_provider_entry_digest",
        "evidence_id_digest_mismatch",
        "duplicate_evidence_key",
        "evidence_json_error",
    } <= codes(findings)


def test_qualified_occurrence_evidence_must_resolve_and_match_exactly():
    registry = {"UniProtKB:P12345": reference()}
    grounded_occurrence = occurrence()
    grounded_record = record(canonical_examples=[example(trait_occurrences=[grounded_occurrence])])
    assert validate_record(grounded_record, registry) == []
    assert "evidence_registry_unavailable" in codes(V.validate_record(grounded_record, registry))

    unknown = dict(grounded_occurrence, source_evidence_id="ug-evidence:" + "0" * 64)
    assert "unknown_source_evidence" in codes(
        validate_record(record(canonical_examples=[example(trait_occurrences=[unknown])]), registry)
    )
    mismatched = dict(grounded_occurrence, source_release="forged-release")
    assert "occurrence_evidence_mismatch" in codes(
        validate_record(
            record(canonical_examples=[example(trait_occurrences=[mismatched])]), registry
        )
    )
    missing = dict(grounded_occurrence)
    missing.pop("source_evidence_id")
    assert "qualified_occurrence_without_evidence" in codes(
        validate_record(record(canonical_examples=[example(trait_occurrences=[missing])]), registry)
    )


def test_interpro_provider_and_source_cannot_be_forged():
    forged_provider = occurrence(
        trait_id="Pfam:PF00001",
        source_trait_id="Pfam:PF00001",
        provider_kind="SOURCE_DATABASE",
    )
    forged_record = record(
        identifier="Pfam:PF00001",
        trait_category="SEQ_DOMAIN",
        canonical_examples=[example(trait_occurrences=[forged_provider])],
    )
    assert "evidence_provider_method_mismatch" in codes(
        validate_record(forged_record, {"UniProtKB:P12345": reference()})
    )

    forged_source = occurrence(
        trait_id="Pfam:PF00001",
        source_trait_id="Pfam:PF00001",
        evidence_source="Pfam",
    )
    forged_record = record(
        identifier="Pfam:PF00001",
        trait_category="SEQ_DOMAIN",
        canonical_examples=[example(trait_occurrences=[forged_source])],
    )
    assert "interpro_source_mismatch" in codes(
        validate_record(forged_record, {"UniProtKB:P12345": reference()})
    )


def test_ecod_source_native_coordinates_cannot_bypass_sifts():
    forged = occurrence(
        trait_id="ECOD:123.1.1",
        source_trait_id="ECOD:123.1.1",
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ECOD",
        source_release="2026-01",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/ecod/domains.tsv",
        provider_release="2026-01",
    )
    ecod_record = record(
        identifier="ECOD:123.1.1",
        trait_axis="STRUCTURE",
        trait_category="STRUCT_DOMAIN",
        canonical_examples=[example(trait_occurrences=[forged])],
    )
    observed = codes(validate_record(ecod_record, {"UniProtKB:P12345": reference()}))
    assert {
        "structure_evidence_requires_sifts",
        "structure_native_coordinates_forbidden",
    } <= observed


def test_mcsa_source_native_coordinates_cannot_bypass_sifts():
    for namespace in ("MCSA", "M-CSA"):
        trait_id = f"{namespace}:123"
        forged = occurrence(
            trait_id=trait_id,
            source_trait_id=trait_id,
            mapping_method="SOURCE_NATIVE_COORDINATES",
            evidence_source="MCSA",
            source_release="2026-08",
            provider_kind="SOURCE_DATABASE",
            provider_source="data/raw/mcsa.entries.jsonl",
            provider_release="2026-08",
        )
        mcsa_record = record(
            identifier=trait_id,
            trait_axis="STRUCTURE",
            trait_category="STRUCT_ACTIVE_SITE",
            canonical_examples=[example(trait_occurrences=[forged])],
        )
        observed = codes(validate_record(mcsa_record, {"UniProtKB:P12345": reference()}))
        assert {
            "structure_evidence_requires_sifts",
            "structure_native_coordinates_forbidden",
        } <= observed


def test_non_structure_source_native_coordinates_do_not_require_sifts():
    trait_id = "ELM:ELME000001"
    source_native = occurrence(
        trait_id=trait_id,
        source_trait_id=trait_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ELM",
        source_release="1.4",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/elm/elm_instances.tsv",
        provider_release="1.4",
    )
    elm_record = record(
        identifier=trait_id,
        canonical_examples=[example(trait_occurrences=[source_native])],
    )

    observed = codes(validate_record(elm_record, {"UniProtKB:P12345": reference()}))
    assert observed == {"elm_provider_receipt_required"}
    assert "structure_evidence_requires_sifts" not in observed


def test_elm_regex_is_matched_at_exact_source_span_in_complete_protein():
    trait_id = "ELM:ELME000001"
    source_native = occurrence(
        trait_id=trait_id,
        source_trait_id=trait_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ELM",
        source_release="elm-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/elm/elm_instances.tsv",
        provider_release="elm-source-snapshot:fixture",
    )
    elm_record = record(
        identifier=trait_id,
        sequence_pattern="S.A",
        canonical_examples=[example(trait_occurrences=[source_native])],
    )
    assert codes(validate_record(elm_record, {"UniProtKB:P12345": reference()})) == {
        "elm_provider_receipt_required"
    }

    terminal_only = dict(elm_record)
    terminal_only["sequence_pattern"] = "STA$"
    observed = codes(validate_record(terminal_only, {"UniProtKB:P12345": reference()}))
    assert "record_sequence_pattern_mismatch" in observed

    greedy, error = V.compile_elm_sequence_pattern("P.{2,5}P")
    assert error is None and greedy is not None
    sequence = "MPAAPXXP"
    assert greedy.match(sequence, 1).end() == 8
    assert V.elm_pattern_matches_exact_span(greedy, sequence, 2, 5)
    terminal, error = V.compile_elm_sequence_pattern("P..P$")
    assert error is None and terminal is not None
    assert not V.elm_pattern_matches_exact_span(terminal, "MPAAPQQ", 2, 5)

    context_expanded = dict(elm_record)
    context_expanded["sequence_pattern"] = "ST"
    observed = codes(validate_record(context_expanded, {"UniProtKB:P12345": reference()}))
    assert "record_sequence_pattern_mismatch" in observed


def test_elm_exact_span_backtracks_across_alternatives_to_required_endpoint():
    alternative, error = V.compile_elm_sequence_pattern("A|AB")
    assert error is None and alternative is not None
    sequence = "MABQ"

    # Python's preferred first alternative consumes only A. The endpoint
    # constraint must make the engine retry AB for the two-residue source span.
    assert alternative.match(sequence, 1).end() == 2
    assert V.elm_pattern_matches_exact_span(alternative, sequence, 2, 3)


def test_elm_start_anchor_rejects_a_non_n_terminal_source_span():
    n_terminal, error = V.compile_elm_sequence_pattern("^AB")
    assert error is None and n_terminal is not None

    assert not V.elm_pattern_matches_exact_span(n_terminal, "MABQ", 2, 3)


def test_elm_provider_contract_is_source_native_and_release_exact():
    trait_id = "ELM:ELME000001"
    wrong = occurrence(
        trait_id=trait_id,
        source_trait_id=trait_id,
        mapping_method="PATTERN_MATCH",
        evidence_source="NotELM",
        source_release="elm-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/elm/elm_instances.tsv",
        provider_release="different-snapshot",
    )
    observed = codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[wrong["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=1,
        )
    )
    assert {
        "elm_source_method_mismatch",
        "elm_source_mismatch",
        "elm_release_mismatch",
        "elm_provider_receipt_required",
    } <= observed


def test_elm_evidence_source_cannot_hide_behind_non_elm_trait_ids():
    disguised = occurrence(
        trait_id="Pfam:PF00001",
        source_trait_id="Pfam:PF00001",
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ELM",
        source_release="elm-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/elm/elm_instances.tsv",
        provider_release="elm-source-snapshot:fixture",
    )
    observed = codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[disguised["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=1,
        )
    )
    assert observed == {
        "elm_provider_receipt_required",
        "elm_source_trait_namespace_mismatch",
    }


def test_disprot_idpo_provider_contract_is_exact_and_receipt_closed():
    trait_id = "IDPO:0000002"
    source_native = occurrence(
        trait_id=trait_id,
        source_trait_id=trait_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="DisProt",
        source_release="disprot-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/disprot.entries.json",
        provider_release="disprot-source-snapshot:fixture",
    )
    evidence = EVIDENCE_REGISTRY[source_native["source_evidence_id"]]

    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "disprot_provider_receipt_required"
    }


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"mapping_method": "PATTERN_MATCH"}, "disprot_source_method_mismatch"),
        ({"provider_kind": "UNIPROT"}, "disprot_provider_mismatch"),
        ({"evidence_source": "NotDisProt"}, "disprot_source_mismatch"),
        ({"provider_release": "different-snapshot"}, "disprot_release_mismatch"),
        ({"scope": "WHOLE_PROTEIN"}, "disprot_scope_mismatch"),
        ({"source_trait_id": "IDPO:0000003"}, "disprot_source_trait_mismatch"),
        ({"source_trait_id": "Pfam:PF00001"}, "disprot_source_trait_mismatch"),
    ],
)
def test_disprot_idpo_provider_contract_rejects_each_wrong_field(change, expected_code):
    values = {
        "trait_id": "IDPO:0000002",
        "source_trait_id": "IDPO:0000002",
        "mapping_method": "SOURCE_NATIVE_COORDINATES",
        "evidence_source": "DisProt",
        "source_release": "disprot-source-snapshot:fixture",
        "provider_kind": "SOURCE_DATABASE",
        "provider_source": "data/raw/disprot.entries.json",
        "provider_release": "disprot-source-snapshot:fixture",
    }
    values.update(change)
    source_native = occurrence(**values)
    evidence = EVIDENCE_REGISTRY[source_native["source_evidence_id"]]
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert expected_code in observed
    assert "disprot_provider_receipt_required" in observed


@pytest.mark.parametrize(
    ("trait_id", "source_trait_id", "evidence_source"),
    [
        ("IDPO:0000002", "IDPO:0000002", "NotDisProt"),
        ("Pfam:PF00001", "IDPO:0000002", "NotDisProt"),
        ("Pfam:PF00001", "Pfam:PF00001", "DisProt"),
    ],
)
def test_disprot_lock_triggers_from_either_idpo_namespace_or_reverse_source(
    trait_id, source_trait_id, evidence_source
):
    disguised = occurrence(
        trait_id=trait_id,
        source_trait_id=source_trait_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source=evidence_source,
        source_release="disprot-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/disprot.entries.json",
        provider_release="disprot-source-snapshot:fixture",
    )
    evidence = EVIDENCE_REGISTRY[disguised["source_evidence_id"]]
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert "disprot_provider_receipt_required" in observed
    if evidence_source != "DisProt":
        assert "disprot_source_mismatch" in observed
    if trait_id != source_trait_id or not trait_id.startswith("IDPO:"):
        assert "disprot_source_trait_mismatch" in observed


def test_disprot_lock_does_not_change_elm_or_non_disprot_provider_contracts():
    elm_id = "ELM:ELME000001"
    elm = occurrence(
        trait_id=elm_id,
        source_trait_id=elm_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ELM",
        source_release="elm-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/elm/elm_instances.tsv",
        provider_release="elm-source-snapshot:fixture",
    )
    elm_codes = codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[elm["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=1,
        )
    )
    assert elm_codes == {"elm_provider_receipt_required"}
    ordinary = occurrence()
    ordinary_codes = codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[ordinary["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=2,
        )
    )
    assert ordinary_codes == set()


def complexportal_evidence(**changes: object) -> dict:
    values = {
        "trait_id": "ComplexPortal:CPX-10",
        "source_trait_id": "ComplexPortal:CPX-10",
        "scope": "WHOLE_PROTEIN",
        "coordinate_frame": None,
        "intervals": None,
        "mapping_method": "SOURCE_MEMBERSHIP",
        "evidence_source": "ComplexPortal",
        "source_release": "complexportal-source-snapshot:fixture",
        "provider_kind": "SOURCE_DATABASE",
        "provider_source": "data/raw/complexportal/9606.tsv",
        "provider_release": "complexportal-source-snapshot:fixture",
    }
    values.update(changes)
    grounded = occurrence(**values)
    return EVIDENCE_REGISTRY[grounded["source_evidence_id"]]


def test_complexportal_provider_contract_is_exact_and_receipt_closed():
    evidence = complexportal_evidence()

    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "complexportal_provider_receipt_required"
    }


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"mapping_method": "SOURCE_ANNOTATION"}, "complexportal_source_method_mismatch"),
        # UNIPROT is the exact-accession lane (#652); any other kind is still wrong.
        ({"provider_kind": "INTERPRO"}, "complexportal_provider_mismatch"),
        ({"evidence_source": "NotComplexPortal"}, "complexportal_source_mismatch"),
        ({"provider_release": "different-snapshot"}, "complexportal_release_mismatch"),
        ({"scope": "LOCALIZED"}, "complexportal_scope_mismatch"),
        (
            {"source_trait_id": "ComplexPortal:CPX-11"},
            "complexportal_source_trait_mismatch",
        ),
        ({"trait_id": "Pfam:PF00001"}, "complexportal_source_trait_mismatch"),
        (
            {
                "trait_id": "ComplexPortal:CPX-0",
                "source_trait_id": "ComplexPortal:CPX-0",
            },
            "complexportal_source_trait_mismatch",
        ),
        (
            {
                "trait_id": "ComplexPortal:CPX-01",
                "source_trait_id": "ComplexPortal:CPX-01",
            },
            "complexportal_source_trait_mismatch",
        ),
    ],
)
def test_complexportal_provider_contract_rejects_each_wrong_field(change, expected_code):
    evidence = complexportal_evidence(**change)
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert expected_code in observed
    assert "complexportal_provider_receipt_required" in observed


@pytest.mark.parametrize(
    ("trait_id", "source_trait_id", "evidence_source"),
    [
        ("ComplexPortal:CPX-10", "Pfam:PF00001", "NotComplexPortal"),
        ("Pfam:PF00001", "ComplexPortal:CPX-10", "NotComplexPortal"),
        ("Pfam:PF00001", "Pfam:PF00001", "ComplexPortal"),
    ],
)
def test_complexportal_lock_triggers_from_either_namespace_or_reverse_source(
    trait_id, source_trait_id, evidence_source
):
    evidence = complexportal_evidence(
        trait_id=trait_id,
        source_trait_id=source_trait_id,
        evidence_source=evidence_source,
    )
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert "complexportal_provider_receipt_required" in observed
    if evidence_source != "ComplexPortal":
        assert "complexportal_source_mismatch" in observed
    assert "complexportal_source_trait_mismatch" in observed


def test_complexportal_lock_does_not_change_elm_disprot_or_ordinary_contracts():
    elm_id = "ELM:ELME000001"
    elm = occurrence(
        trait_id=elm_id,
        source_trait_id=elm_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ELM",
        source_release="elm-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/elm/elm_instances.tsv",
        provider_release="elm-source-snapshot:fixture",
    )
    disprot_id = "IDPO:0000002"
    disprot = occurrence(
        trait_id=disprot_id,
        source_trait_id=disprot_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="DisProt",
        source_release="disprot-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/disprot.entries.json",
        provider_release="disprot-source-snapshot:fixture",
    )
    ordinary = occurrence()

    assert codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[elm["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=1,
        )
    ) == {"elm_provider_receipt_required"}
    assert codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[disprot["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=2,
        )
    ) == {"disprot_provider_receipt_required"}
    assert (
        codes(
            V.validate_grounding_evidence(
                EVIDENCE_REGISTRY[ordinary["source_evidence_id"]],
                path=Path("evidence.jsonl"),
                line=3,
            )
        )
        == set()
    )


def rhea_evidence(**changes: object) -> dict:
    values = {
        "trait_id": "RHEA:10000",
        "source_trait_id": "RHEA:10000",
        "scope": "WHOLE_PROTEIN",
        "coordinate_frame": None,
        "intervals": None,
        "mapping_method": "SOURCE_MEMBERSHIP",
        "evidence_source": "Rhea",
        "source_release": "141",
        "provider_kind": "SOURCE_DATABASE",
        "provider_source": "data/raw/rhea/rhea2uniprot_sprot.tsv",
        "provider_release": "141",
    }
    values.update(changes)
    grounded = occurrence(**values)
    return EVIDENCE_REGISTRY[grounded["source_evidence_id"]]


def test_rhea_provider_contract_is_exact_but_receipt_verifier_closed():
    evidence = rhea_evidence()

    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "rhea_provider_receipt_required"
    }


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"mapping_method": "SOURCE_ANNOTATION"}, "rhea_source_method_mismatch"),
        # UNIPROT is the exact-accession lane (#652); any other kind is still wrong.
        ({"provider_kind": "INTERPRO"}, "rhea_provider_mismatch"),
        ({"evidence_source": "NotRhea"}, "rhea_source_mismatch"),
        ({"source_release": "142"}, "rhea_release_mismatch"),
        ({"provider_release": "142"}, "rhea_release_mismatch"),
        ({"scope": "LOCALIZED"}, "rhea_scope_mismatch"),
        ({"source_trait_id": "RHEA:10001"}, "rhea_source_trait_mismatch"),
        (
            {"trait_id": "RHEA:0", "source_trait_id": "RHEA:0"},
            "rhea_source_trait_mismatch",
        ),
        (
            {"trait_id": "RHEA:010000", "source_trait_id": "RHEA:010000"},
            "rhea_source_trait_mismatch",
        ),
        ({"provider_source": "data/raw/rhea/fixture.tsv"}, "rhea_provider_source_mismatch"),
        (
            {"inheritance_path": ["RHEA:10001", "RHEA:10000"]},
            "rhea_inheritance_mismatch",
        ),
        ({"structure_id": "PDB:1ABC"}, "rhea_structural_provenance_mismatch"),
        ({"chain_id": "A"}, "rhea_structural_provenance_mismatch"),
        ({"mapping_completeness": "NOT_APPLICABLE"}, "rhea_structural_provenance_mismatch"),
        ({"source_residue_count": 1}, "rhea_structural_provenance_mismatch"),
        ({"mapped_residue_count": 1}, "rhea_structural_provenance_mismatch"),
    ],
)
def test_rhea_provider_contract_rejects_each_wrong_field(change, expected_code):
    evidence = rhea_evidence(**change)
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert expected_code in observed
    assert "rhea_provider_receipt_required" in observed
    assert "source_database_contract_required" not in observed


@pytest.mark.parametrize(
    ("trait_id", "source_trait_id", "evidence_source"),
    [
        ("RHEA:10000", "Pfam:PF00001", "NotRhea"),
        ("Pfam:PF00001", "RHEA:10000", "NotRhea"),
        ("Pfam:PF00001", "Pfam:PF00001", "Rhea"),
    ],
)
def test_rhea_lock_triggers_from_either_namespace_or_reverse_source(
    trait_id, source_trait_id, evidence_source
):
    evidence = rhea_evidence(
        trait_id=trait_id,
        source_trait_id=source_trait_id,
        evidence_source=evidence_source,
    )
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert "rhea_provider_receipt_required" in observed
    assert "rhea_source_trait_mismatch" in observed
    if evidence_source != "Rhea":
        assert "rhea_source_mismatch" in observed


def uniprot_fact_evidence(trait_id: str, method: str, **changes: object) -> dict:
    """An exact UniProt exact-accession fact as the promoter would emit it (#652)."""

    values = {
        "trait_id": trait_id,
        "source_trait_id": trait_id,
        "scope": "WHOLE_PROTEIN",
        "coordinate_frame": None,
        "intervals": None,
        "mapping_method": method,
        "evidence_source": "UniProtKB",
        "source_release": "2026_03",
        "provider_kind": "UNIPROT",
        "provider_source": "data/grounding/uniprot_memberships.jsonl",
        "provider_release": "2026_03",
    }
    values.update(changes)
    grounded = occurrence(**values)
    return EVIDENCE_REGISTRY[grounded["source_evidence_id"]]


@pytest.mark.parametrize(
    ("trait_id", "method"),
    [
        ("ComplexPortal:CPX-320", "SOURCE_MEMBERSHIP"),
        ("RHEA:37871", "SOURCE_MEMBERSHIP"),
        ("GO:0009390", "SOURCE_ANNOTATION"),
    ],
)
def test_uniprot_fact_lane_is_open_for_exact_functional_facts(trait_id, method):
    """No receipt lock: replay against the membership snapshot is the lane's gate."""

    evidence = uniprot_fact_evidence(trait_id, method)
    assert codes(V.validate_grounding_evidence(evidence, path=Path("e.jsonl"), line=1)) == set()


@pytest.mark.parametrize(
    ("trait_id", "method", "changes", "expected"),
    [
        # A GO annotation is never a membership, and a membership never an annotation.
        ("GO:0009390", "SOURCE_MEMBERSHIP", {}, {"uniprot_fact_method_mismatch"}),
        ("Pfam:PF00001", "SOURCE_ANNOTATION", {}, {"uniprot_fact_method_mismatch"}),
        (
            "ComplexPortal:CPX-320",
            "SOURCE_ANNOTATION",
            {},
            {"uniprot_fact_method_mismatch", "complexportal_source_method_mismatch"},
        ),
        (
            "RHEA:37871",
            "SOURCE_ANNOTATION",
            {},
            {"uniprot_fact_method_mismatch", "rhea_source_method_mismatch"},
        ),
        # The UniProt lane names UniProtKB, never the source database it mirrors.
        (
            "ComplexPortal:CPX-320",
            "SOURCE_MEMBERSHIP",
            {"evidence_source": "ComplexPortal"},
            {"complexportal_uniprot_source_mismatch", "uniprot_membership_source_mismatch"},
        ),
        (
            "RHEA:37871",
            "SOURCE_MEMBERSHIP",
            {"evidence_source": "Rhea"},
            {"rhea_uniprot_source_mismatch", "uniprot_membership_source_mismatch"},
        ),
        # Direct Rhea membership never climbs a hierarchy, on either lane.
        (
            "RHEA:37871",
            "SOURCE_MEMBERSHIP",
            {"scope": "LOCALIZED"},
            {"rhea_scope_mismatch", "uniprot_membership_scope_mismatch"},
        ),
    ],
)
def test_uniprot_fact_lane_rejects_misuse(trait_id, method, changes, expected):
    evidence = uniprot_fact_evidence(trait_id, method, **changes)
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("e.jsonl"), line=1))
    assert expected <= observed
    # Opening the UniProt lane never lifts the source-native receipt locks.
    assert not observed & {"complexportal_provider_receipt_required", "rhea_provider_receipt_required"}


def test_source_native_lanes_stay_receipt_locked():
    assert "rhea_provider_receipt_required" in codes(
        V.validate_grounding_evidence(rhea_evidence(), path=Path("e.jsonl"), line=1)
    )
    assert "complexportal_provider_receipt_required" in codes(
        V.validate_grounding_evidence(complexportal_evidence(), path=Path("e.jsonl"), line=1)
    )


@pytest.mark.parametrize(
    ("trait_id", "evidence_source"),
    [
        ("Rhea:10000", "rhea"),
        ("RHEA2:10000", "Rhea2"),
        ("RHEA-legacy:10000", "Rhea release 141"),
    ],
)
def test_rhea_contract_trigger_is_exact_and_near_misses_remain_generic(trait_id, evidence_source):
    evidence = rhea_evidence(
        trait_id=trait_id,
        source_trait_id=trait_id,
        evidence_source=evidence_source,
    )

    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))
    assert observed == {"source_database_contract_required"}


def scope_occurrence(**changes: object) -> dict:
    values = {
        "trait_id": "SCOP:100",
        "source_trait_id": "SCOP:100",
        "mapping_method": "SIFTS_RESIDUE_MAPPING",
        "evidence_source": "SCOPe",
        "source_release": "2.08",
        "provider_kind": "SIFTS",
        "provider_source": "data/raw/sifts/scop_residue_mapping.jsonl",
        # The SIFTS provider release is intentionally independent of SCOPe 2.08.
        "provider_release": "2026-08-25",
        "structure_id": "PDB:1ABC",
        "chain_id": "A",
        "mapping_completeness": "COMPLETE",
        "source_residue_count": 3,
        "mapped_residue_count": 3,
    }
    values.update(changes)
    return occurrence(**values)


def scope_evidence(**changes: object) -> dict:
    grounded = scope_occurrence(**changes)
    return EVIDENCE_REGISTRY[grounded["source_evidence_id"]]


def test_scope_complete_sifts_contract_is_closed_only_on_provider_receipt():
    evidence = scope_evidence()

    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "scope_provider_receipt_required"
    }
    assert evidence["provider_release"] != evidence["source_release"]


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"mapping_method": "SOURCE_NATIVE_COORDINATES"}, "scope_source_method_mismatch"),
        ({"evidence_source": "SCOPe dir.com"}, "scope_source_mismatch"),
        ({"trait_id": "SCOP:0"}, "scope_trait_id_mismatch"),
        ({"trait_id": "SCOP:01"}, "scope_trait_id_mismatch"),
        ({"source_trait_id": "SCOP:0"}, "scope_trait_id_mismatch"),
        ({"source_trait_id": "SCOP:01"}, "scope_trait_id_mismatch"),
        ({"provider_kind": "SOURCE_DATABASE"}, "scope_provider_mismatch"),
        ({"scope": "WHOLE_PROTEIN"}, "scope_scope_mismatch"),
        ({"coordinate_frame": "UNIPROT_ISOFORM"}, "scope_coordinate_frame_mismatch"),
        ({"source_release": "2.08-stable"}, "scope_release_mismatch"),
    ],
)
def test_scope_provider_contract_rejects_each_wrong_field(change, expected_code):
    evidence = scope_evidence(**change)
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert expected_code in observed
    assert "scope_provider_receipt_required" in observed


@pytest.mark.parametrize(
    ("trait_id", "source_trait_id", "evidence_source", "source_mismatch"),
    [
        ("SCOP:100", "Pfam:PF00001", "NotSCOPe", True),
        ("Pfam:PF00001", "SCOP:100", "NotSCOPe", True),
        ("SCOPe:100", "Pfam:PF00001", "NotSCOPe", True),
        ("Pfam:PF00001", "Pfam:PF00001", "SCOPe", False),
    ],
)
def test_scope_lock_triggers_from_either_namespace_or_reverse_source(
    trait_id, source_trait_id, evidence_source, source_mismatch
):
    inheritance_path = [source_trait_id, trait_id] if source_trait_id != trait_id else None
    evidence = scope_evidence(
        trait_id=trait_id,
        source_trait_id=source_trait_id,
        evidence_source=evidence_source,
        inheritance_path=inheritance_path,
    )
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert "scope_provider_receipt_required" in observed
    assert "scope_trait_id_mismatch" in observed
    assert ("scope_source_mismatch" in observed) is source_mismatch


def test_scope_source_native_coordinates_cannot_bypass_sifts():
    evidence = scope_evidence(
        mapping_method="SOURCE_NATIVE_COORDINATES",
        provider_kind="SOURCE_DATABASE",
    )
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert {
        "scope_source_method_mismatch",
        "scope_provider_mismatch",
        "scope_provider_receipt_required",
        "structure_evidence_requires_sifts",
        "structure_native_coordinates_forbidden",
        "sifts_provider_required",
    } <= observed


def test_scope_distinct_canonical_ids_use_an_explicit_inheritance_path():
    grounded = scope_occurrence(
        trait_id="SCOP:100",
        source_trait_id="SCOP:101",
        inheritance_path=["SCOP:101", "SCOP:100"],
    )
    evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]
    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "scope_provider_receipt_required"
    }

    scope_record = record(
        identifier="SCOP:100",
        trait_axis="STRUCTURE",
        trait_category="STRUCT_DOMAIN",
        canonical_examples=[example(trait_occurrences=[grounded])],
    )
    observed = codes(
        validate_record(
            scope_record,
            {"UniProtKB:P12345": reference()},
            hierarchy_index={"SCOP:101": {"SCOP:100"}},
        )
    )
    assert observed == {"scope_provider_receipt_required"}


@pytest.mark.parametrize(
    "near_miss",
    ["SCOPe dir.com", "SCOPe2", "scope", "SCOP", " SCOPe"],
)
def test_scope_evidence_source_trigger_is_exact_and_does_not_match_near_misses(near_miss):
    ordinary = occurrence(
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source=near_miss,
        source_release="2.08",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/provider/ordinary.tsv",
        provider_release="independent-provider-release",
    )
    evidence = EVIDENCE_REGISTRY[ordinary["source_evidence_id"]]
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert not {code for code in observed if code.startswith("scope_")}


def test_scope_lock_does_not_change_complexportal_or_ordinary_contracts():
    portal_codes = codes(
        V.validate_grounding_evidence(complexportal_evidence(), path=Path("evidence.jsonl"), line=1)
    )
    ordinary = occurrence()
    ordinary_codes = codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[ordinary["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=2,
        )
    )

    assert portal_codes == {"complexportal_provider_receipt_required"}
    assert ordinary_codes == set()


def cath_interpro_occurrence(**changes: object) -> dict:
    values = {
        "trait_id": "CATH:3.40.50.300",
        "source_trait_id": "CATH:3.40.50.300",
        "mapping_method": "INTERPRO_MATCH",
        "evidence_source": "InterPro",
        "source_release": "109.0",
        "provider_kind": "INTERPRO",
        "provider_source": "data/raw/interpro/protein2ipr.json",
        "provider_release": "109.0",
    }
    values.update(changes)
    return occurrence(**values)


def cath_native_occurrence(**changes: object) -> dict:
    values = {
        "trait_id": "CATH:3.40.50.300",
        "source_trait_id": "CATH:3.40.50.300",
        "mapping_method": "SIFTS_RESIDUE_MAPPING",
        "evidence_source": "CATH",
        "source_release": "v4.4.0",
        "provider_kind": "SIFTS",
        "provider_source": "data/raw/sifts/cath_residue_mapping.jsonl",
        # The SIFTS release is intentionally independent of CATH v4.4.0.
        "provider_release": "2026-08-25",
        "structure_id": "PDB:1ABC",
        "chain_id": "A",
        "mapping_completeness": "COMPLETE",
        "source_residue_count": 3,
        "mapped_residue_count": 3,
    }
    values.update(changes)
    return occurrence(**values)


def cath_interpro_evidence(**changes: object) -> dict:
    grounded = cath_interpro_occurrence(**changes)
    return EVIDENCE_REGISTRY[grounded["source_evidence_id"]]


def cath_native_evidence(**changes: object) -> dict:
    grounded = cath_native_occurrence(**changes)
    return EVIDENCE_REGISTRY[grounded["source_evidence_id"]]


def test_cath_interpro_contract_is_closed_only_on_provider_receipt():
    evidence = cath_interpro_evidence()

    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "cath_provider_receipt_required"
    }
    assert evidence["source_release"] == evidence["provider_release"] == "109.0"


def test_cath_native_sifts_contract_is_closed_only_on_provider_receipt():
    evidence = cath_native_evidence()

    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "cath_provider_receipt_required"
    }
    assert evidence["source_release"] == "v4.4.0"
    assert evidence["provider_release"] == "2026-08-25"
    assert evidence["provider_release"] != evidence["source_release"]


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"mapping_method": "SOURCE_NATIVE_COORDINATES"}, "cath_source_method_mismatch"),
        ({"evidence_source": "CATH"}, "cath_source_mismatch"),
        ({"provider_kind": "SOURCE_DATABASE"}, "cath_provider_mismatch"),
        ({"scope": "WHOLE_PROTEIN"}, "cath_scope_mismatch"),
        ({"coordinate_frame": "UNIPROT_ISOFORM"}, "cath_coordinate_frame_mismatch"),
        ({"source_release": "109.0-stable"}, "cath_release_mismatch"),
        ({"provider_release": "109.1"}, "cath_release_mismatch"),
    ],
)
def test_cath_interpro_contract_rejects_each_wrong_field(change, expected_code):
    evidence = cath_interpro_evidence(**change)
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert expected_code in observed
    assert "cath_provider_receipt_required" in observed


@pytest.mark.parametrize(
    "ancestor_id",
    ["CATH:3", "CATH:3.40", "CATH:3.40.50"],
)
def test_cath_interpro_source_must_be_an_exact_four_level_descendant(ancestor_id):
    evidence = cath_interpro_evidence(
        trait_id=ancestor_id,
        source_trait_id=ancestor_id,
    )
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert observed == {
        "cath_interpro_source_trait_mismatch",
        "cath_provider_receipt_required",
    }


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"mapping_method": "SOURCE_NATIVE_COORDINATES"}, "cath_source_method_mismatch"),
        ({"evidence_source": "InterPro"}, "cath_source_mismatch"),
        ({"provider_kind": "INTERPRO"}, "cath_provider_mismatch"),
        ({"scope": "WHOLE_PROTEIN"}, "cath_scope_mismatch"),
        ({"coordinate_frame": "UNIPROT_ISOFORM"}, "cath_coordinate_frame_mismatch"),
        ({"source_release": "4.4.0"}, "cath_release_mismatch"),
    ],
)
def test_cath_native_contract_rejects_each_wrong_field(change, expected_code):
    evidence = cath_native_evidence(**change)
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert expected_code in observed
    assert "cath_provider_receipt_required" in observed


@pytest.mark.parametrize(
    "invalid_id",
    ["CATH:0", "CATH:01", "CATH:1.0", "CATH:1.02", "CATH:1.2.3.4.5"],
)
@pytest.mark.parametrize("field", ["trait_id", "source_trait_id"])
def test_cath_both_ids_are_independently_canonical(field, invalid_id):
    evidence = cath_interpro_evidence(**{field: invalid_id})
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert "cath_trait_id_mismatch" in observed
    assert "cath_provider_receipt_required" in observed


@pytest.mark.parametrize(
    ("trait_id", "source_trait_id", "evidence_source", "source_mismatch"),
    [
        ("CATH:3.40.50", "Pfam:PF00001", "NotCATH", True),
        ("Pfam:PF00001", "CATH:3.40.50", "NotCATH", True),
        ("Pfam:PF00001", "Pfam:PF00001", "CATH", False),
    ],
)
def test_cath_lock_triggers_from_either_namespace_or_reverse_source(
    trait_id, source_trait_id, evidence_source, source_mismatch
):
    inheritance_path = [source_trait_id, trait_id] if source_trait_id != trait_id else None
    evidence = cath_native_evidence(
        trait_id=trait_id,
        source_trait_id=source_trait_id,
        evidence_source=evidence_source,
        inheritance_path=inheritance_path,
    )
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert "cath_provider_receipt_required" in observed
    assert "cath_trait_id_mismatch" in observed
    assert ("cath_source_mismatch" in observed) is source_mismatch


@pytest.mark.parametrize(
    "near_miss",
    ["CATH v4.4.0", "CATH2", "cath", "Cath", " CATH", "CATH "],
)
def test_cath_evidence_source_trigger_is_exact_and_does_not_match_near_misses(near_miss):
    ordinary = occurrence(
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source=near_miss,
        source_release="v4.4.0",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/provider/ordinary.tsv",
        provider_release="independent-provider-release",
    )
    evidence = EVIDENCE_REGISTRY[ordinary["source_evidence_id"]]
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert observed == {"source_database_contract_required"}


@pytest.mark.parametrize(
    ("change", "expected_code"),
    [
        ({"structure_id": None}, "incomplete_sifts_provenance"),
        ({"chain_id": None}, "incomplete_sifts_provenance"),
        ({"mapping_completeness": "PARTIAL"}, "incomplete_sifts_mapping"),
        ({"mapped_residue_count": 2}, "incomplete_sifts_mapping"),
    ],
)
def test_cath_native_lane_retains_generic_sifts_checks(change, expected_code):
    evidence = cath_native_evidence(**change)
    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert expected_code in observed
    assert "cath_provider_receipt_required" in observed


@pytest.mark.parametrize(
    "builder",
    [cath_interpro_occurrence, cath_native_occurrence],
)
def test_cath_distinct_canonical_ids_use_an_explicit_inheritance_path(builder):
    grounded = builder(
        trait_id="CATH:3.40.50",
        source_trait_id="CATH:3.40.50.300",
        inheritance_path=["CATH:3.40.50.300", "CATH:3.40.50"],
    )
    evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]
    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "cath_provider_receipt_required"
    }

    cath_record = record(
        identifier="CATH:3.40.50",
        trait_axis="STRUCTURE",
        trait_category="STRUCT_TOPOLOGY",
        canonical_examples=[example(trait_occurrences=[grounded])],
    )
    observed = codes(
        validate_record(
            cath_record,
            {"UniProtKB:P12345": reference()},
            hierarchy_index={"CATH:3.40.50.300": {"CATH:3.40.50"}},
        )
    )
    assert observed == {"cath_provider_receipt_required"}


def test_cath_lock_does_not_change_scope_or_ordinary_interpro_contracts():
    scope_codes = codes(
        V.validate_grounding_evidence(scope_evidence(), path=Path("evidence.jsonl"), line=1)
    )
    ordinary = occurrence()
    ordinary_codes = codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[ordinary["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=2,
        )
    )

    assert scope_codes == {"scope_provider_receipt_required"}
    assert ordinary_codes == set()


def pending_sifts_evidence(
    *, trait_id: str, evidence_source: str, source_trait_id: str | None = None, **changes: object
) -> dict:
    values = {
        "trait_id": trait_id,
        "source_trait_id": source_trait_id or trait_id,
        "mapping_method": "SIFTS_RESIDUE_MAPPING",
        "evidence_source": evidence_source,
        "source_release": "source-release-fixture",
        "provider_kind": "SIFTS",
        "provider_source": "data/raw/sifts/provider-fixture.jsonl",
        "provider_release": "sifts-release-fixture",
        "structure_id": "PDB:1ABC",
        "chain_id": "A",
        "mapping_completeness": "COMPLETE",
        "source_residue_count": 3,
        "mapped_residue_count": 3,
    }
    values.update(changes)
    grounded = occurrence(**values)
    return EVIDENCE_REGISTRY[grounded["source_evidence_id"]]


@pytest.mark.parametrize(
    ("trait_id", "evidence_source", "expected_code", "interpro_lane"),
    [
        ("PRINTS:PR00001", "InterPro", "prints_provider_receipt_required", True),
        ("SFLD:SFLDF00001", "InterPro", "sfld_provider_receipt_required", True),
        ("ECOD:F.1.2.3.4", "ECOD via PDBe SIFTS", "ecod_provider_receipt_required", False),
        (
            "proteintraitsmech:INTERFACE_PF00001_PF00002",
            "3did",
            "threedid_provider_receipt_required",
            False,
        ),
        (
            "proteintraitsmech:BIOLIP_ATP",
            "BioLiP",
            "biolip_provider_receipt_required",
            False,
        ),
        ("MCSA:123", "MCSA", "mcsa_provider_receipt_required", False),
        (
            "proteintraitsmech:METALPDB_ZN_MONONUCLEAR",
            "MetalPDB",
            "metalpdb_provider_receipt_required",
            False,
        ),
        ("RepeatsDB:1.2", "RepeatsDB", "repeatsdb_provider_receipt_required", False),
    ],
)
def test_pending_provider_identity_is_closed_only_on_its_specific_receipt(
    trait_id, evidence_source, expected_code, interpro_lane
):
    if interpro_lane:
        grounded = occurrence(
            trait_id=trait_id,
            source_trait_id=trait_id,
            mapping_method="INTERPRO_MATCH",
            evidence_source=evidence_source,
            source_release="109.0",
            provider_kind="INTERPRO",
            provider_source="data/raw/interpro/protein2ipr.json",
            provider_release="109.0",
        )
        evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]
    else:
        evidence = pending_sifts_evidence(
            trait_id=trait_id,
            evidence_source=evidence_source,
        )

    observed = [
        finding.code
        for finding in V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)
    ]
    assert observed.count(expected_code) == 1
    assert set(observed) == {expected_code}


@pytest.mark.parametrize(
    ("trait_id", "evidence_source", "expected_code"),
    [
        ("ThreeDID:PF00001_PF00002", "ThreeDID", "threedid_provider_receipt_required"),
        ("MCSA:123", "M-CSA", "mcsa_provider_receipt_required"),
        ("M-CSA:123", "MCSA", "mcsa_provider_receipt_required"),
    ],
)
def test_pending_provider_aliases_share_one_specific_receipt_lock(
    trait_id, evidence_source, expected_code
):
    evidence = pending_sifts_evidence(trait_id=trait_id, evidence_source=evidence_source)

    observed = [
        finding.code
        for finding in V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)
    ]
    assert observed.count(expected_code) == 1
    assert set(observed) == {expected_code}


@pytest.mark.parametrize(
    ("evidence_source", "expected_code"),
    [
        ("PRINTS", "prints_provider_receipt_required"),
        ("SFLD", "sfld_provider_receipt_required"),
        ("ECOD", "ecod_provider_receipt_required"),
        ("ECOD via PDBe SIFTS", "ecod_provider_receipt_required"),
        ("3did", "threedid_provider_receipt_required"),
        ("ThreeDID", "threedid_provider_receipt_required"),
        ("BioLiP", "biolip_provider_receipt_required"),
        ("MCSA", "mcsa_provider_receipt_required"),
        ("M-CSA", "mcsa_provider_receipt_required"),
        ("MetalPDB", "metalpdb_provider_receipt_required"),
        ("RepeatsDB", "repeatsdb_provider_receipt_required"),
    ],
)
def test_pending_provider_lock_triggers_from_exact_reverse_source(evidence_source, expected_code):
    evidence = pending_sifts_evidence(
        trait_id="PROSITE:PS00001",
        evidence_source=evidence_source,
    )

    observed = [
        finding.code
        for finding in V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)
    ]
    assert observed.count(expected_code) == 1
    assert set(observed) == {expected_code}


@pytest.mark.parametrize(
    ("near_miss", "specific_code"),
    [
        ("PRINTS2", "prints_provider_receipt_required"),
        ("SFLD4", "sfld_provider_receipt_required"),
        ("ECODish", "ecod_provider_receipt_required"),
        ("ThreeDIDb", "threedid_provider_receipt_required"),
        ("BioLiP2", "biolip_provider_receipt_required"),
        ("MCSAx", "mcsa_provider_receipt_required"),
        ("MetalPDB2", "metalpdb_provider_receipt_required"),
        ("RepeatsDB2", "repeatsdb_provider_receipt_required"),
    ],
)
def test_pending_provider_reverse_source_matching_is_exact(near_miss, specific_code):
    evidence = pending_sifts_evidence(
        trait_id="PROSITE:PS00001",
        evidence_source=near_miss,
    )

    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))
    assert specific_code not in observed
    assert observed == {"sifts_provider_receipt_required"}


def test_malformed_provider_source_is_reported_without_receipt_matcher_crash():
    grounded = occurrence(evidence_source=["PRINTS"])
    evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]

    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))
    assert "invalid_evidence_field" in observed
    assert "interpro_source_mismatch" in observed
    assert "prints_provider_receipt_required" not in observed


@pytest.mark.parametrize(
    ("near_miss_id", "specific_code"),
    [
        ("PRINTS2:PR00001", "prints_provider_receipt_required"),
        ("SFLD2:SFLDF00001", "sfld_provider_receipt_required"),
        ("ECODish:F.1.2.3.4", "ecod_provider_receipt_required"),
        (
            "proteintraitsmech:INTERFACEX_PF00001_PF00002",
            "threedid_provider_receipt_required",
        ),
        ("proteintraitsmech:BIOLIPX_ATP", "biolip_provider_receipt_required"),
        ("MCSAX:123", "mcsa_provider_receipt_required"),
        (
            "proteintraitsmech:METALPDBX_ZN_MONONUCLEAR",
            "metalpdb_provider_receipt_required",
        ),
        ("RepeatsDB2:1.2", "repeatsdb_provider_receipt_required"),
    ],
)
def test_pending_provider_identifier_matching_is_exact(near_miss_id, specific_code):
    evidence = pending_sifts_evidence(
        trait_id=near_miss_id,
        evidence_source="ordinary source",
    )

    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))
    assert specific_code not in observed
    assert observed == {"sifts_provider_receipt_required"}


def test_pending_provider_table_keys_and_findings_are_unique():
    assert len({lock.key for lock in V.PENDING_PROVIDER_LOCKS}) == len(V.PENDING_PROVIDER_LOCKS)
    assert len({lock.code for lock in V.PENDING_PROVIDER_LOCKS}) == len(V.PENDING_PROVIDER_LOCKS)


def test_unmatched_sifts_method_or_kind_has_one_generic_receipt_lock():
    by_method = pending_sifts_evidence(
        trait_id="PROSITE:PS00001",
        evidence_source="ordinary structural source",
        provider_kind="SOURCE_DATABASE",
    )
    by_kind = occurrence(
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ordinary structural source",
        source_release="source-release-fixture",
        provider_kind="SIFTS",
        provider_source="data/raw/sifts/provider-fixture.jsonl",
        provider_release="sifts-release-fixture",
    )

    method_codes = codes(
        V.validate_grounding_evidence(by_method, path=Path("evidence.jsonl"), line=1)
    )
    kind_evidence = EVIDENCE_REGISTRY[by_kind["source_evidence_id"]]
    kind_codes = codes(
        V.validate_grounding_evidence(kind_evidence, path=Path("evidence.jsonl"), line=2)
    )
    assert "sifts_provider_receipt_required" in method_codes
    assert "source_database_contract_required" not in method_codes
    assert "sifts_provider_receipt_required" in kind_codes


def test_unmatched_source_database_contract_is_closed():
    grounded = occurrence(
        trait_id="ExampleDB:12345",
        source_trait_id="ExampleDB:12345",
        scope="WHOLE_PROTEIN",
        coordinate_frame=None,
        intervals=None,
        mapping_method="SOURCE_MEMBERSHIP",
        evidence_source="ExampleDB",
        source_release="fixture-release",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/exampledb/fixture.tsv",
        provider_release="fixture-release",
    )
    evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]

    assert codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1)) == {
        "source_database_contract_required"
    }


@pytest.mark.parametrize(
    "trait_id",
    ["PROSITE:PS00001", "Pfam:PF00001", "HAMAP:MF_00001", "Gene3D:G3DSA_1.10.10.10"],
)
def test_pending_provider_locks_do_not_change_ordinary_interpro_contracts(trait_id):
    grounded = occurrence(trait_id=trait_id, source_trait_id=trait_id)
    evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]

    assert V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1) == []


def test_pending_provider_locks_do_not_change_uniprot_feature_or_membership_contracts():
    feature = occurrence(
        mapping_method="UNIPROT_FEATURE",
        evidence_source="UniProtKB",
        source_release="2026_02",
        provider_kind="UNIPROT",
        provider_source="data/raw/uniprot/features.jsonl",
        provider_release="2026_02",
    )
    membership = occurrence(
        trait_id="PANTHER:PTHR12345",
        source_trait_id="PANTHER:PTHR12345",
        scope="WHOLE_PROTEIN",
        coordinate_frame=None,
        intervals=None,
        mapping_method="SOURCE_MEMBERSHIP",
        evidence_source="UniProtKB",
        source_release="2026_02",
        provider_kind="UNIPROT",
        provider_source="data/raw/uniprot/memberships.jsonl",
        provider_release="2026_02",
    )

    for grounded in (feature, membership):
        evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]
        assert V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1) == []


def test_current_durable_interpro_evidence_remains_clean():
    # Read-only production check. It fails rather than skips: a missing or unmigrated
    # durable registry is exactly what it exists to catch (#801). No row count is
    # pinned, because every promotion would have to edit it.
    registry, findings = V.load_evidence_registry(V.DEFAULT_EVIDENCE_REGISTRY)
    assert findings == []
    assert any(row["provider_kind"] == "INTERPRO" for row in registry.values())


def test_interpro_location_id_must_be_canonical_when_present():
    grounded = occurrence(interpro_location_id="bad-location-id")
    evidence = EVIDENCE_REGISTRY[grounded["source_evidence_id"]]

    observed = codes(V.validate_grounding_evidence(evidence, path=Path("evidence.jsonl"), line=1))

    assert "invalid_interpro_location_id" in observed


def test_uniprot_feature_provider_release_must_equal_source_release():
    feature = occurrence(
        mapping_method="UNIPROT_FEATURE",
        evidence_source="UniProtKB",
        source_release="2026_02",
        provider_kind="UNIPROT",
        provider_source="data/raw/uniprot/features.jsonl",
        provider_release="2025_04",
    )
    observed = codes(
        V.validate_grounding_evidence(
            EVIDENCE_REGISTRY[feature["source_evidence_id"]],
            path=Path("evidence.jsonl"),
            line=1,
        )
    )
    assert "uniprot_release_mismatch" in observed


def test_hierarchy_index_is_built_from_exact_parent_edges(tmp_path, monkeypatch):
    import trait_yaml

    loads = []
    load = yaml.load

    def observe(text, Loader):
        loads.append(Loader)
        return load(text, Loader=Loader)

    monkeypatch.setattr(yaml, "load", observe)
    child = tmp_path / "child.yaml"
    child.write_text(
        yaml.safe_dump(
            {
                "identifier": "PROSITE:PS_CHILD",
                "parent_traits": ["PROSITE:PS00001"],
            }
        ),
        encoding="utf-8",
    )
    parent = tmp_path / "parent.yaml"
    parent.write_text(
        yaml.safe_dump(
            {
                "identifier": "PROSITE:PS00001",
                "parent_traits": [],
            }
        ),
        encoding="utf-8",
    )
    value, error = V._load_yaml_value(child)
    assert error is None and value["identifier"] == "PROSITE:PS_CHILD"
    hierarchy, findings = V.build_hierarchy_index([tmp_path])
    assert loads == [trait_yaml.YAML_LOADER] * 3
    assert findings == []
    assert hierarchy["PROSITE:PS_CHILD"] == frozenset({"PROSITE:PS00001"})


def test_interval_order_bounds_and_expected_sequence_are_checked():
    bad_occurrence = occurrence(
        intervals=[
            {"start": 5, "end": 4},
            {"start": 2, "end": 99},
            {"start": 2, "end": 4, "expected_sequence": "AAA"},
            {"start": 3, "end": 5},
        ]
    )
    observed = codes(
        validate_record(
            record(canonical_examples=[example(trait_occurrences=[bad_occurrence])]),
            {"UniProtKB:P12345": reference()},
        )
    )
    assert {
        "reversed_interval",
        "coordinate_out_of_bounds",
        "interval_sequence_mismatch",
        "overlapping_or_unsorted_intervals",
    } <= observed


def test_discontinuous_residue_positions_preserve_order_and_match_residues():
    good_occurrence = occurrence(
        intervals=None,
        residue_positions=[2, 4, 6],
        expected_residues="SAD",
    )
    good_occurrence.pop("intervals")
    good_record = record(
        residue_sequence="SAD",
        canonical_examples=[example(trait_occurrences=[good_occurrence])],
    )
    registry = {"UniProtKB:P12345": reference()}
    assert validate_record(good_record, registry) == []

    bad_occurrence = dict(good_occurrence, residue_positions=[4, 2, 2], expected_residues="AAA")
    observed = codes(
        validate_record(
            record(canonical_examples=[example(trait_occurrences=[bad_occurrence])]), registry
        )
    )
    assert "unsorted_or_duplicate_positions" in observed
    assert "expected_residue_mismatch" in observed


def test_exact_trait_identity_or_explicit_inheritance_path_is_required():
    inherited = occurrence(
        source_trait_id="PROSITE:PS_CHILD",
        inheritance_path=["PROSITE:PS_CHILD", "PROSITE:PS00001"],
    )
    registry = {"UniProtKB:P12345": reference()}
    inherited_record = record(canonical_examples=[example(trait_occurrences=[inherited])])
    assert "inheritance_hierarchy_unavailable" in codes(validate_record(inherited_record, registry))
    hierarchy = {"PROSITE:PS_CHILD": {"PROSITE:PS00001"}}
    assert validate_record(inherited_record, registry, hierarchy_index=hierarchy) == []
    assert "unproven_trait_inheritance_edge" in codes(
        validate_record(
            inherited_record,
            registry,
            hierarchy_index={"PROSITE:PS_CHILD": {"PROSITE:PS_OTHER"}},
        )
    )

    undocumented = occurrence(source_trait_id="PROSITE:PS_CHILD")
    assert "undocumented_trait_inheritance" in codes(
        validate_record(
            record(canonical_examples=[example(trait_occurrences=[undocumented])]), registry
        )
    )


def test_prosite_and_literal_patterns_are_checked_against_occurrence_sequence():
    compiled, error = V.compile_sequence_pattern("[ST]-x-A.")
    assert error is None and compiled is not None and compiled.fullmatch("STA")
    compiled, error = V.compile_sequence_pattern("S-T-{P}.")
    assert error is None and compiled is not None and compiled.fullmatch("STA")
    compiled, error = V.compile_sequence_pattern("F-[IVFY]-G-[LM]-M-[G>].")
    assert error is None and compiled is not None
    assert compiled.fullmatch("FFGLMG")
    assert compiled.fullmatch("FFGLM")
    assert not compiled.fullmatch("FFGLMA")
    compiled, error = V.compile_sequence_pattern("[SAG](2).")
    assert error is None and compiled is not None and compiled.fullmatch("AS")
    compiled, error = V.compile_sequence_pattern("STA")
    assert error is None and compiled is not None and compiled.fullmatch("STA")

    patterned = record(sequence_pattern="[ST]-x-A.")
    assert validate_record(patterned, {"UniProtKB:P12345": reference()}) == []
    mismatch = record(sequence_pattern="C-C-C.")
    assert "record_sequence_pattern_mismatch" in codes(
        validate_record(mismatch, {"UniProtKB:P12345": reference()})
    )


def test_function_whole_protein_shape_still_requires_a_source_contract_without_fake_extent():
    whole_occurrence = occurrence(
        trait_id="GO:0000001",
        source_trait_id="GO:0000001",
        scope="WHOLE_PROTEIN",
        coordinate_frame=None,
        intervals=None,
        mapping_method="SOURCE_ANNOTATION",
    )
    whole_occurrence.pop("coordinate_frame")
    whole_occurrence.pop("intervals")
    whole_example = example(trait_occurrences=[whole_occurrence])
    whole_record = record(
        identifier="GO:0000001",
        trait_axis="FUNCTION",
        trait_category="FUNC_MOLECULAR_FUNCTION",
        residue_sequence=None,
        canonical_examples=[whole_example],
    )
    whole_record.pop("residue_sequence")
    assert codes(validate_record(whole_record, {"UniProtKB:P12345": reference()})) == {
        "source_database_contract_required"
    }


def test_cli_replays_exact_uniprot_membership_provider_fact(tmp_path):
    fixture = membership_cli_fixture(tmp_path)
    output = tmp_path / "validation.tsv"

    assert (
        V.main(
            [
                str(fixture["trait_path"]),
                "--registry",
                str(fixture["registry_path"]),
                "--evidence-registry",
                str(fixture["evidence_path"]),
                "--membership-registry",
                str(fixture["membership_path"]),
                "--out",
                str(output),
                "--quiet",
            ]
        )
        == 0
    )
    assert output.read_text(encoding="utf-8").count("\n") == 1


def test_qualified_record_bindings_validate_current_record_preimage(tmp_path):
    fixture = qualified_binding_fixture(tmp_path)

    loaded, findings = V.load_qualified_record_bindings(
        fixture["binding_path"],
        {fixture["evidence_id"]: fixture["evidence"]},
        repo_root=fixture["repo"],
        traits_root=fixture["traits"],
    )

    assert findings == []
    assert set(loaded) == {fixture["evidence_id"]}

    fixture["trait_path"].write_text(
        str(fixture["record_text"]) + "# curator edit\n",
        encoding="utf-8",
    )
    _loaded, findings = V.load_qualified_record_bindings(
        fixture["binding_path"],
        {fixture["evidence_id"]: fixture["evidence"]},
        repo_root=fixture["repo"],
        traits_root=fixture["traits"],
    )

    assert "binding_record_sha256_mismatch" in codes(findings)


def test_qualified_record_bindings_must_cover_durable_evidence_exactly(tmp_path):
    fixture = qualified_binding_fixture(tmp_path)
    binding_path = fixture["binding_path"]
    assert isinstance(binding_path, Path)

    _loaded, findings = V.load_qualified_record_bindings(
        binding_path,
        {},
        repo_root=fixture["repo"],
        traits_root=fixture["traits"],
    )
    assert {"binding_unknown_evidence_id", "binding_extra_evidence"} <= codes(findings)

    binding_path.write_text("", encoding="utf-8")
    _loaded, findings = V.load_qualified_record_bindings(
        binding_path,
        {fixture["evidence_id"]: fixture["evidence"]},
        repo_root=fixture["repo"],
        traits_root=fixture["traits"],
    )
    assert "binding_missing_evidence" in codes(findings)


def test_cli_membership_replay_rejects_missing_tampered_or_wrong_exact_fact(tmp_path):
    fixture = membership_cli_fixture(tmp_path)
    membership_path = fixture["membership_path"]
    assert isinstance(membership_path, Path)

    def run(suffix: str) -> str:
        output = tmp_path / f"validation-{suffix}.tsv"
        assert (
            V.main(
                [
                    str(fixture["trait_path"]),
                    "--registry",
                    str(fixture["registry_path"]),
                    "--evidence-registry",
                    str(fixture["evidence_path"]),
                    "--membership-registry",
                    str(membership_path),
                    "--out",
                    str(output),
                    "--quiet",
                ]
            )
            == 1
        )
        return output.read_text(encoding="utf-8")

    membership_path.unlink()
    assert "membership_registry_not_found" in run("missing")

    membership = fixture["membership"]
    assert isinstance(membership, dict)
    tampered = json.loads(M.dump_memberships([membership]))
    tampered["database_cross_reference"]["properties"][0]["value"] = "forged"
    membership_path.write_text(json.dumps(tampered) + "\n", encoding="utf-8")
    assert "membership_registry_invalid" in run("tampered")

    wrong = M.extract_entry_memberships(
        {"uniProtKBCrossReferences": [{"database": "PANTHER", "id": "PTHR99999"}]},
        protein_id="UniProtKB:P12345",
        sequence_sha256=CHECKSUM,
        uniprot_release="2026_02",
    )[0]
    membership_path.write_text(M.dump_memberships([wrong]), encoding="utf-8")
    assert "exact_uniprot_membership_not_found" in run("wrong-trait")


def test_cli_replays_a_go_source_annotation_against_the_exact_uniprot_fact(tmp_path):
    """#652: a UniProt SOURCE_ANNOTATION is dereferenced exactly like a membership."""

    go_xref = {
        "database": "GO",
        "id": "GO:0009390",
        "properties": [
            {"key": "GoTerm", "value": "C:dimethyl sulfoxide reductase complex"},
            {"key": "GoEvidenceType", "value": "IDA:EcoCyc"},
        ],
    }
    fixture = membership_cli_fixture(
        tmp_path,
        trait_id="GO:0009390",
        method="SOURCE_ANNOTATION",
        category="FUNC_LOCALIZATION",
        entry={"uniProtKBCrossReferences": [go_xref]},
    )
    membership_path = fixture["membership_path"]
    assert isinstance(membership_path, Path)

    def run(suffix: str) -> tuple[int, str]:
        output = tmp_path / f"validation-{suffix}.tsv"
        status = V.main(
            [
                str(fixture["trait_path"]),
                "--registry",
                str(fixture["registry_path"]),
                "--evidence-registry",
                str(fixture["evidence_path"]),
                "--membership-registry",
                str(membership_path),
                "--out",
                str(output),
                "--quiet",
            ]
        )
        return status, output.read_text(encoding="utf-8")

    status, report = run("exact")
    assert status == 0, report
    other = M.extract_entry_memberships(
        {"uniProtKBCrossReferences": [{**go_xref, "id": "GO:0005886"}]},
        protein_id="UniProtKB:P12345",
        sequence_sha256=CHECKSUM,
        uniprot_release="2026_02",
    )
    membership_path.write_text(M.dump_memberships(other), encoding="utf-8")
    status, report = run("wrong-term")
    assert status == 1
    assert "exact_uniprot_membership_not_found" in report


def test_cli_replay_refuses_an_installed_fact_with_non_qualifying_evidence(tmp_path):
    """#974: the validator applies the resolver's evidence policy to durable facts."""

    electronic = {
        "database": "GO",
        "id": "GO:0009390",
        "properties": [
            {"key": "GoTerm", "value": "C:dimethyl sulfoxide reductase complex"},
            {"key": "GoEvidenceType", "value": "IEA:InterPro"},
        ],
    }
    fixture = membership_cli_fixture(
        tmp_path,
        trait_id="GO:0009390",
        method="SOURCE_ANNOTATION",
        category="FUNC_LOCALIZATION",
        entry={"uniProtKBCrossReferences": [electronic]},
    )
    output = tmp_path / "validation.tsv"
    status = V.main(
        [
            str(fixture["trait_path"]),
            "--registry",
            str(fixture["registry_path"]),
            "--evidence-registry",
            str(fixture["evidence_path"]),
            "--membership-registry",
            str(fixture["membership_path"]),
            "--out",
            str(output),
            "--quiet",
        ]
    )
    assert status == 1
    assert "uniprot_fact_evidence_not_qualifying" in output.read_text(encoding="utf-8")


def test_cli_membership_replay_rejects_forged_provider_digest(tmp_path):
    fixture = membership_cli_fixture(tmp_path)
    evidence = dict(fixture["evidence"])
    evidence["provider_entry_sha256"] = "0" * 64
    evidence["evidence_id"] = V.compute_evidence_id(evidence)
    evidence_path = fixture["evidence_path"]
    assert isinstance(evidence_path, Path)
    evidence_path.write_text(json.dumps(evidence) + "\n", encoding="utf-8")
    whole_record = fixture["record"]
    assert isinstance(whole_record, dict)
    whole_record["canonical_examples"][0]["trait_occurrences"][0]["source_evidence_id"] = evidence[
        "evidence_id"
    ]
    trait_path = fixture["trait_path"]
    assert isinstance(trait_path, Path)
    trait_path.write_text(yaml.safe_dump(whole_record, sort_keys=False), encoding="utf-8")
    output = tmp_path / "validation-forged-digest.tsv"

    assert (
        V.main(
            [
                str(trait_path),
                "--registry",
                str(fixture["registry_path"]),
                "--evidence-registry",
                str(evidence_path),
                "--membership-registry",
                str(fixture["membership_path"]),
                "--out",
                str(output),
                "--quiet",
            ]
        )
        == 1
    )
    assert "membership_provider_entry_mismatch" in output.read_text(encoding="utf-8")


def test_whole_protein_scope_is_category_limited_and_rejects_fake_coordinates():
    whole = occurrence(
        scope="WHOLE_PROTEIN",
        coordinate_frame="UNIPROT_CANONICAL",
        mapping_method="SOURCE_MEMBERSHIP",
    )
    observed = codes(
        validate_record(
            record(canonical_examples=[example(trait_occurrences=[whole])]),
            {"UniProtKB:P12345": reference()},
        )
    )
    assert {"whole_protein_not_permitted", "whole_protein_has_coordinates"} <= observed


def test_function_axis_cannot_be_localized():
    functional = record(
        trait_axis="FUNCTION",
        trait_category="FUNC_MOLECULAR_FUNCTION",
    )
    assert "localized_scope_not_permitted" in codes(
        validate_record(functional, {"UniProtKB:P12345": reference()})
    )


def test_complete_sifts_mapping_passes_and_partial_or_wrong_counts_fail():
    sifts = occurrence(
        mapping_method="SIFTS_RESIDUE_MAPPING",
        structure_id="PDB:1ABC",
        chain_id="A",
        mapping_completeness="COMPLETE",
        source_residue_count=3,
        mapped_residue_count=3,
    )
    registry = {"UniProtKB:P12345": reference()}
    assert codes(
        validate_record(record(canonical_examples=[example(trait_occurrences=[sifts])]), registry)
    ) == {"sifts_provider_receipt_required"}

    partial = dict(
        sifts,
        mapping_completeness="PARTIAL",
        source_residue_count=4,
        mapped_residue_count=3,
    )
    observed = codes(
        validate_record(record(canonical_examples=[example(trait_occurrences=[partial])]), registry)
    )
    assert {"partial_mapping_cannot_qualify", "incomplete_sifts_mapping"} <= observed


def test_pdb_derived_occurrence_cannot_bypass_sifts():
    bypass = occurrence(structure_id="PDB:1ABC", mapping_method="SOURCE_NATIVE_COORDINATES")
    assert "pdb_mapping_without_sifts" in codes(
        validate_record(
            record(canonical_examples=[example(trait_occurrences=[bypass])]),
            {"UniProtKB:P12345": reference()},
        )
    )


@pytest.mark.parametrize("bad_id", [["not-a-string"], {"id": "not-a-string"}])
def test_elife_bad_evidence_id_reports_findings_and_continues(tmp_path, bad_id):
    bad = record(identifier="proteintraitsmech:ELIFE109154_TEST")
    hit = bad["canonical_examples"][0]["trait_occurrences"][0]
    evidence = EVIDENCE_REGISTRY[hit["source_evidence_id"]]
    hit["source_evidence_id"] = bad_id
    ref = reference()
    findings = V.validate_record(bad, {ref["protein_id"]: ref}, evidence_registry={})
    assert "qualified_occurrence_without_evidence" in codes(findings)

    registry = tmp_path / "registry.jsonl"
    registry.write_text(json.dumps(ref) + "\n")
    registry_evidence = tmp_path / "evidence.jsonl"
    registry_evidence.write_text(json.dumps(evidence) + "\n")
    (tmp_path / "a.yaml").write_text(yaml.safe_dump(bad))
    other = record(canonical_examples=[example(taxon_label="Wrong organism")])
    (tmp_path / "b.yaml").write_text(yaml.safe_dump(other))
    report = tmp_path / "validation.tsv"
    assert V.main([str(tmp_path), "--registry", str(registry),
                   "--evidence-registry", str(registry_evidence), "--out", str(report),
                   "--quiet"]) == 1
    rows = report.read_text().splitlines()
    assert any("a.yaml" in row and "qualified_occurrence_without_evidence" in row for row in rows)
    assert any("b.yaml" in row and "taxon_label_mismatch" in row for row in rows)


@pytest.mark.parametrize("bad_id", [["bad"], {"id": "bad"}])
@pytest.mark.parametrize("trait_id", ["Pfam:PF00001", "MCSA:1", "IEDB:1", "proteintraitsmech:ELIFE109154_1"])
def test_malformed_occurrence_id_is_a_finding(bad_id, trait_id):
    claim = occurrence(trait_id=trait_id, source_trait_id=trait_id)
    if trait_id == "MCSA:1":
        claim["mapping_method"] = "SOURCE_NATIVE_COORDINATES"
    claim["source_evidence_id"] = bad_id
    doc = record(identifier=trait_id, canonical_examples=[example(trait_occurrences=[claim])])
    findings = V.validate_record(doc, {"UniProtKB:P12345": reference()}, evidence_registry={})
    assert "qualified_occurrence_without_evidence" in codes(findings)


def test_non_mapping_evidence_is_reported_as_unknown():
    doc = record()
    key = doc["canonical_examples"][0]["trait_occurrences"][0]["source_evidence_id"]
    findings = V.validate_record(doc, {"UniProtKB:P12345": reference()}, evidence_registry={key: []})
    assert "unknown_source_evidence" in codes(findings)


@pytest.mark.parametrize("bad_id", [["bad"], {"id": "bad"}])
def test_cli_keeps_later_findings_after_malformed_occurrence_id(tmp_path, bad_id):
    claim = occurrence(trait_id="Pfam:PF00001", source_trait_id="Pfam:PF00001")
    claim["source_evidence_id"] = bad_id
    first = record(
        identifier="Pfam:PF00001", trait_category="SEQ_DOMAIN",
        canonical_examples=[example(trait_occurrences=[claim])],
    )
    second = record(canonical_examples=[example(taxon_label="Wrong organism")])
    key = second["canonical_examples"][0]["trait_occurrences"][0]["source_evidence_id"]
    registry = tmp_path / "proteins.jsonl"
    evidence = tmp_path / "evidence.jsonl"
    registry.write_text(json.dumps(reference()) + "\n", encoding="utf-8")
    evidence.write_text(json.dumps(EVIDENCE_REGISTRY[key]) + "\n", encoding="utf-8")
    for name, doc in (("a.yaml", first), ("b.yaml", second)):
        (tmp_path / name).write_text(yaml.safe_dump(doc), encoding="utf-8")
    report = tmp_path / "findings.tsv"
    status = V.main([
        str(tmp_path), "--registry", str(registry), "--evidence-registry", str(evidence),
        "--out", str(report), "--quiet",
    ])
    assert status == 1
    with report.open(encoding="utf-8", newline="") as stream:
        findings = {(Path(row["file"]).name, row["code"]) for row in csv.DictReader(stream, delimiter="\t")}
    assert ("a.yaml", "qualified_occurrence_without_evidence") in findings
    assert ("b.yaml", "taxon_label_mismatch") in findings


def test_cli_writes_deterministic_tsv_and_fails_false_qualified_claim(tmp_path):
    registry_path = tmp_path / "registry.jsonl"
    registry_path.write_text(json.dumps(reference()) + "\n", encoding="utf-8")
    bad_record = record(canonical_examples=[example(taxon_label="Wrong organism")])
    evidence_id = bad_record["canonical_examples"][0]["trait_occurrences"][0]["source_evidence_id"]
    evidence_path = tmp_path / "evidence.jsonl"
    evidence_path.write_text(json.dumps(EVIDENCE_REGISTRY[evidence_id]) + "\n", encoding="utf-8")
    trait_path = tmp_path / "trait.yaml"
    trait_path.write_text(yaml.safe_dump(bad_record, sort_keys=False), encoding="utf-8")
    output = tmp_path / "validation.tsv"
    assert (
        V.main(
            [
                str(trait_path),
                "--registry",
                str(registry_path),
                "--evidence-registry",
                str(evidence_path),
                "--out",
                str(output),
                "--quiet",
            ]
        )
        == 1
    )
    rows = output.read_text(encoding="utf-8").splitlines()
    assert rows[0].endswith("\tcode\tmessage")
    assert any("taxon_label_mismatch" in row for row in rows[1:])


def test_cli_missing_default_registries_is_legacy_safe_but_qualified_fails(tmp_path, monkeypatch):
    missing_proteins = tmp_path / "missing-proteins.jsonl"
    missing_evidence = tmp_path / "missing-evidence.jsonl"
    missing_bindings = tmp_path / "missing-bindings.jsonl.d"
    monkeypatch.setattr(V, "DEFAULT_REGISTRY", missing_proteins)
    monkeypatch.setattr(V, "DEFAULT_EVIDENCE_REGISTRY", missing_evidence)
    monkeypatch.setattr(V, "DEFAULT_QUALIFIED_RECORD_BINDINGS", missing_bindings)

    legacy_path = tmp_path / "legacy.yaml"
    legacy_path.write_text(
        yaml.safe_dump(
            {
                "identifier": "Pfam:PF00001",
                "canonical_examples": [
                    {
                        "protein_id": "UniProtKB:P12345",
                        "protein_label": "legacy",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "legacy.tsv"
    assert V.main([str(legacy_path), "--out", str(output), "--quiet"]) == 0

    qualified_path = tmp_path / "qualified.yaml"
    qualified_path.write_text(yaml.safe_dump(record()), encoding="utf-8")
    output = tmp_path / "qualified.tsv"
    assert V.main([str(qualified_path), "--out", str(output), "--quiet"]) == 1
    observed = output.read_text(encoding="utf-8")
    assert "registry_not_found" in observed
    assert "evidence_registry_not_found" in observed
    assert "binding_registry_not_found" in observed


def test_quoted_and_escaped_qualification_keys_cannot_skip_elm_validation(tmp_path, monkeypatch):
    trait_id = "ELM:ELME000001"
    source_native = occurrence(
        trait_id=trait_id,
        source_trait_id=trait_id,
        mapping_method="SOURCE_NATIVE_COORDINATES",
        evidence_source="ELM",
        source_release="elm-source-snapshot:fixture",
        provider_kind="SOURCE_DATABASE",
        provider_source="data/raw/elm/elm_instances.tsv",
        provider_release="elm-source-snapshot:fixture",
    )
    elm_record = record(
        identifier=trait_id,
        sequence_pattern="S.A",
        canonical_examples=[example(trait_occurrences=[source_native])],
    )
    evidence = EVIDENCE_REGISTRY[source_native["source_evidence_id"]]
    encoded = json.dumps(elm_record)
    escaped = encoded.replace('"qualification_status"', '"qualification\\u005fstatus"')
    for name, text in (("quoted.yaml", encoded), ("escaped.yml", escaped)):
        trait_path = tmp_path / name
        trait_path.write_text(text, encoding="utf-8")
        assert "elm_provider_receipt_required" in codes(
            V.validate_yaml_file(
                trait_path,
                {"UniProtKB:P12345": reference()},
                evidence_registry={evidence["evidence_id"]: evidence},
            )
        )

    assert {path.name for path in V.iter_yaml_files([tmp_path])} == {
        "escaped.yml",
        "quoted.yaml",
    }

    missing_proteins = tmp_path / "missing-proteins.jsonl"
    missing_evidence = tmp_path / "missing-evidence.jsonl"
    missing_bindings = tmp_path / "missing-bindings.jsonl.d"
    monkeypatch.setattr(V, "DEFAULT_REGISTRY", missing_proteins)
    monkeypatch.setattr(V, "DEFAULT_EVIDENCE_REGISTRY", missing_evidence)
    monkeypatch.setattr(V, "DEFAULT_QUALIFIED_RECORD_BINDINGS", missing_bindings)
    output = tmp_path / "quoted-validation.tsv"
    assert V.main([str(tmp_path / "quoted.yaml"), "--out", str(output), "--quiet"]) == 1
    observed = output.read_text(encoding="utf-8")
    assert "registry_not_found" in observed
    assert "evidence_registry_not_found" in observed
    assert "binding_registry_not_found" in observed


def test_iter_yaml_files_recursively_discovers_uppercase_yml_suffix(tmp_path):
    nested = tmp_path / "nested"
    nested.mkdir()
    uppercase = nested / "trait.YML"
    uppercase.write_text("identifier: TEST:uppercase\n", encoding="utf-8")
    (nested / "ignored.txt").write_text("not a trait\n", encoding="utf-8")

    assert V.iter_yaml_files([tmp_path]) == [uppercase]


def test_cli_missing_default_membership_registry_is_safe_when_not_used(tmp_path, monkeypatch):
    missing_memberships = tmp_path / "missing-memberships.jsonl"
    monkeypatch.setattr(V, "DEFAULT_MEMBERSHIP_REGISTRY", missing_memberships)
    grounded_record = record()
    evidence_id = grounded_record["canonical_examples"][0]["trait_occurrences"][0][
        "source_evidence_id"
    ]
    trait_path = tmp_path / "localized.yaml"
    trait_path.write_text(yaml.safe_dump(grounded_record, sort_keys=False), encoding="utf-8")
    registry_path = tmp_path / "registry.jsonl"
    registry_path.write_text(json.dumps(reference()) + "\n", encoding="utf-8")
    evidence_path = tmp_path / "evidence.jsonl"
    evidence_path.write_text(json.dumps(EVIDENCE_REGISTRY[evidence_id]) + "\n", encoding="utf-8")
    output = tmp_path / "validation.tsv"

    assert (
        V.main(
            [
                str(trait_path),
                "--registry",
                str(registry_path),
                "--evidence-registry",
                str(evidence_path),
                "--out",
                str(output),
                "--quiet",
            ]
        )
        == 0
    )
    assert "membership_registry_not_found" not in output.read_text(encoding="utf-8")


def test_cli_builds_authoritative_hierarchy_from_trait_inputs(tmp_path):
    registry_path = tmp_path / "registry.jsonl"
    registry_path.write_text(json.dumps(reference()) + "\n", encoding="utf-8")
    inherited = occurrence(
        source_trait_id="PROSITE:PS_CHILD",
        inheritance_path=["PROSITE:PS_CHILD", "PROSITE:PS00001"],
    )
    inherited_record = record(canonical_examples=[example(trait_occurrences=[inherited])])
    evidence_path = tmp_path / "evidence.jsonl"
    evidence_path.write_text(
        json.dumps(EVIDENCE_REGISTRY[inherited["source_evidence_id"]]) + "\n",
        encoding="utf-8",
    )
    (tmp_path / "parent.yaml").write_text(
        yaml.safe_dump(inherited_record, sort_keys=False), encoding="utf-8"
    )
    (tmp_path / "child.yaml").write_text(
        yaml.safe_dump(
            {
                "identifier": "PROSITE:PS_CHILD",
                "label": "child",
                "trait_axis": "SEQUENCE",
                "parent_traits": ["PROSITE:PS00001"],
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "validation.tsv"
    assert (
        V.main(
            [
                str(tmp_path),
                "--registry",
                str(registry_path),
                "--evidence-registry",
                str(evidence_path),
                "--out",
                str(output),
                "--quiet",
            ]
        )
        == 0
    )
    assert output.read_text(encoding="utf-8").count("\n") == 1


def test_a_deletion_only_file_list_is_not_a_failure(tmp_path, capsys):
    """CI's changed-file list can name only deleted records (#616).

    validate_strict.py grew `--allow-missing` for exactly this (#540). Once the
    grounding validator runs beside it on the same list, the two have to agree
    about what a deletion-only diff means, or a PR that only removes records goes
    red on the half that lacks the flag.
    """
    missing = tmp_path / "gone.yaml"
    assert V.main(["--allow-missing", str(missing)]) == 0
    assert "nothing to validate" in capsys.readouterr().err


def test_a_mistyped_path_still_fails_without_the_flag(tmp_path):
    """Opt in, do not assume: a human typing a wrong path must not see success.

    Returning 0 for a path that was never read would report "validated" about a
    file that does not exist -- the weakening #540 explicitly refused.
    """
    assert V.main([str(tmp_path / "gone.yaml")]) == 2


def test_the_flag_does_not_mask_an_empty_corpus(tmp_path, monkeypatch):
    """`--allow-missing` covers supplied paths, never a default scan.

    With no paths the validator scans the corpus root; if that finds nothing the
    checkout is broken, and exiting 0 there would be the fail-open shape of #573
    -- green because it looked at nothing.
    """
    monkeypatch.setattr(V, "DEFAULT_TRAITS", tmp_path / "empty-traits")
    assert V.main(["--allow-missing"]) == 2


# --- sharded durable registries (#801) --------------------------------------
# Every CLI test below points all four default registries into tmp_path and runs from
# there, so none of them reads the production data/grounding registries.


def _write_sharded_registry(path: Path, rows: list[dict]) -> None:
    text = "".join(
        layout.canonical_line(row) for row in sorted(rows, key=lambda row: row["evidence_id"])
    )
    shards = layout.split_registry_text(text)
    path.mkdir(parents=True)
    for name, data in shards.items():
        (path / name).write_bytes(data)
    (path / layout.MANIFEST_NAME).write_text(layout.build_manifest_text(shards), encoding="utf-8")


def _durable_evidence_rows() -> list[dict]:
    """Two valid evidence rows (their shards follow from their content digests)."""

    rows = [
        EVIDENCE_REGISTRY[occurrence()["source_evidence_id"]],
        EVIDENCE_REGISTRY[
            occurrence(intervals=[{"start": 3, "end": 5, "expected_sequence": "TAC"}])[
                "source_evidence_id"
            ]
        ],
    ]
    assert len({row["evidence_id"] for row in rows}) == 2
    return rows


def _sharded_cli_defaults(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path]:
    """Point every default registry at tmp_path/data/grounding; return a legacy input."""

    grounding = tmp_path / "data" / "grounding"
    grounding.mkdir(parents=True)
    monkeypatch.setattr(V, "DEFAULT_REGISTRY", grounding / "protein_registry.jsonl")
    monkeypatch.setattr(V, "DEFAULT_EVIDENCE_REGISTRY", grounding / "occurrence_evidence.jsonl.d")
    monkeypatch.setattr(
        V, "DEFAULT_MEMBERSHIP_REGISTRY", grounding / "uniprot_memberships.jsonl"
    )
    monkeypatch.setattr(
        V,
        "DEFAULT_QUALIFIED_RECORD_BINDINGS",
        grounding / "qualified_record_bindings.jsonl.d",
    )
    monkeypatch.chdir(tmp_path)
    legacy = tmp_path / "legacy.yaml"
    legacy.write_text(
        yaml.safe_dump(
            {
                "identifier": "Pfam:PF00001",
                "canonical_examples": [
                    {"protein_id": "UniProtKB:P12345", "protein_label": "legacy"}
                ],
            }
        ),
        encoding="utf-8",
    )
    return (
        grounding / "occurrence_evidence.jsonl.d",
        grounding / "qualified_record_bindings.jsonl.d",
        legacy,
    )


@pytest.mark.parametrize("external", [False, True])
def test_validation_summary_is_portable_across_checkouts(
    tmp_path, monkeypatch, capsys, external
):
    relative = Path("reports/uniprot-grounding/validation.tsv")
    captures = []
    for root in (tmp_path / "first", tmp_path / "second"):
        evidence, bindings, legacy = _sharded_cli_defaults(root, monkeypatch)
        _write_sharded_registry(evidence, [])
        _write_sharded_registry(bindings, [])
        monkeypatch.setattr(V, "ROOT", root)
        monkeypatch.setattr(V, "DEFAULT_REPORT", root / relative)
        output = tmp_path / f"{root.name}-output" / "custom.tsv" if external else root / relative
        args = ["--out", str(output)] if external else []
        assert V.main([str(legacy), *args]) == 0
        captures.append((capsys.readouterr().err, output.read_bytes()))

    assert captures[0] == captures[1]
    expected = "custom.tsv (external output)" if external else relative
    assert f"TSV: {expected}\n" in captures[0][0]
    assert "semantic findings: 0\n" in captures[0][0]


def _finding_codes(output: Path) -> set[str]:
    rows = output.read_text(encoding="utf-8").splitlines()[1:]
    return {row.split("\t")[5] for row in rows}


def test_cli_sharded_evidence_and_bindings_validate_together(tmp_path, monkeypatch, capsys):
    evidence, bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    _write_sharded_registry(evidence, [])
    _write_sharded_registry(bindings, [])
    output = tmp_path / "validation.tsv"

    assert V.main([str(legacy), "--out", str(output), "--quiet"]) == 0
    assert _finding_codes(output) == set()
    assert "NOT CHECKED" not in capsys.readouterr().err


def test_cli_sharded_evidence_without_bindings_fails_even_for_legacy_input(
    tmp_path, monkeypatch
):
    evidence, _bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    _write_sharded_registry(evidence, _durable_evidence_rows())
    output = tmp_path / "validation.tsv"

    assert V.main([str(legacy), "--out", str(output), "--quiet"]) == 1
    assert _finding_codes(output) == {"binding_registry_not_found"}


@pytest.mark.parametrize("flag", ["--evidence-registry", "--qualified-record-bindings"])
def test_cli_relative_spelling_of_a_durable_default_still_requires_bindings(
    tmp_path, monkeypatch, flag
):
    evidence, bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    _write_sharded_registry(evidence, _durable_evidence_rows())
    relative = (evidence if flag == "--evidence-registry" else bindings).relative_to(tmp_path)
    output = tmp_path / "validation.tsv"

    assert V.main([str(legacy), flag, str(relative), "--out", str(output), "--quiet"]) == 1
    assert "binding_registry_not_found" in _finding_codes(output)


@pytest.mark.parametrize("tamper", ["remove-shard", "edit-manifest", "edit-shard"])
def test_cli_rejects_a_sharded_registry_that_no_longer_matches_its_manifest(
    tmp_path, monkeypatch, tamper
):
    evidence, bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    _write_sharded_registry(evidence, _durable_evidence_rows())
    _write_sharded_registry(bindings, [])
    shard = sorted(evidence.glob("[0-9a-f][0-9a-f].jsonl"))[0]
    if tamper == "remove-shard":
        shard.unlink()
    elif tamper == "edit-manifest":
        manifest = json.loads((evidence / layout.MANIFEST_NAME).read_text(encoding="utf-8"))
        manifest["row_count"] += 1
        (evidence / layout.MANIFEST_NAME).write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    else:
        shard.write_bytes(shard.read_bytes().replace(b'"scope":"LOCALIZED"', b'"scope":"LOCAL"'))
    output = tmp_path / "validation.tsv"

    assert V.main([str(legacy), "--out", str(output), "--quiet"]) == 1
    assert "registry_manifest_mismatch" in _finding_codes(output)


@pytest.mark.parametrize(
    ("defect", "code"),
    [
        ("residue", "registry_shard_unexpected"),
        ("manifest-missing", "registry_manifest_missing"),
        ("misplaced-row", "registry_row_misplaced"),
    ],
)
def test_cli_reports_layout_defects_in_the_bindings_registry(
    tmp_path, monkeypatch, defect, code
):
    """Bindings-registry layout issues become validator findings, not only evidence ones
    (#870)."""

    evidence, bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    _write_sharded_registry(evidence, [])
    _write_sharded_registry(bindings, [])
    if defect == "residue":
        (bindings / ".00.jsonl.abcd1234").write_text("partial\n", encoding="utf-8")
    elif defect == "manifest-missing":
        (bindings / layout.MANIFEST_NAME).unlink()
    else:
        # An "aa" key sealed into shard 00: only the placement check can catch it.
        misplaced = layout.canonical_line({"evidence_id": "ug-evidence:" + "a" * 64})
        (bindings / "00.jsonl").write_text(misplaced, encoding="utf-8")
        (bindings / layout.MANIFEST_NAME).write_text(
            layout.build_manifest_text({"00.jsonl": misplaced.encode("utf-8")}),
            encoding="utf-8",
        )
    output = tmp_path / "validation.tsv"

    assert V.main([str(legacy), "--out", str(output), "--quiet"]) == 1
    assert code in _finding_codes(output)


@pytest.mark.parametrize("state", ["both-layouts", "unmigrated", "legacy-path-after-migration"])
def test_cli_rejects_every_mixed_registry_layout(tmp_path, monkeypatch, state):
    evidence, bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    rows = _durable_evidence_rows()
    flat = evidence.with_name("occurrence_evidence.jsonl")
    flat_text = "".join(
        layout.canonical_line(row) for row in sorted(rows, key=lambda row: row["evidence_id"])
    )
    if state != "unmigrated":
        _write_sharded_registry(evidence, rows)
    if state != "legacy-path-after-migration":
        flat.write_text(flat_text, encoding="utf-8")
    _write_sharded_registry(bindings, [])
    arguments = [str(legacy)]
    if state == "legacy-path-after-migration":
        arguments += ["--evidence-registry", str(flat)]
    output = tmp_path / "validation.tsv"

    assert V.main([*arguments, "--out", str(output), "--quiet"]) == 1
    assert "registry_layout_conflict" in _finding_codes(output)


def test_cli_bindings_without_evidence_fail(tmp_path, monkeypatch):
    _evidence, bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    _write_sharded_registry(bindings, [])
    output = tmp_path / "validation.tsv"

    assert V.main([str(legacy), "--out", str(output), "--quiet"]) == 1
    assert _finding_codes(output) == {"evidence_registry_not_found"}


@pytest.mark.parametrize("spelling", ["relative", "absolute"])
def test_cli_explicit_bindings_flag_naming_the_default_is_always_checked(
    tmp_path, monkeypatch, capsys, spelling
):
    """Passing --qualified-record-bindings, even as the default directory, checks it (#864)."""

    _evidence, bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    staging = tmp_path / "reports" / "occurrence_evidence.jsonl"
    staging.parent.mkdir()
    staging.write_text(
        "".join(json.dumps(row) + "\n" for row in _durable_evidence_rows()), encoding="utf-8"
    )
    named = bindings.relative_to(tmp_path) if spelling == "relative" else bindings
    output = tmp_path / "validation.tsv"

    arguments = ["--evidence-registry", str(staging), "--qualified-record-bindings", str(named)]
    assert V.main([str(legacy), *arguments, "--out", str(output), "--quiet"]) == 1
    assert _finding_codes(output) == {"binding_registry_not_found"}
    assert "NOT CHECKED" not in capsys.readouterr().err


def test_cli_relative_spelling_of_the_evidence_default_is_the_default(tmp_path, monkeypatch):
    """With both registries absent, a relative spelling of the default evidence path is the
    default: legacy-only input still exits 0, exactly as with no flag (#864)."""

    evidence, _bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    output = tmp_path / "validation.tsv"
    relative = str(evidence.relative_to(tmp_path))

    assert V.main([str(legacy), "--out", str(output), "--quiet"]) == 0
    assert _finding_codes(output) == set()
    assert (
        V.main([str(legacy), "--evidence-registry", relative, "--out", str(output), "--quiet"])
        == 0
    )
    assert _finding_codes(output) == set()


def test_cli_explicit_flat_staging_evidence_announces_unchecked_bindings(
    tmp_path, monkeypatch, capsys
):
    evidence, _bindings, legacy = _sharded_cli_defaults(tmp_path, monkeypatch)
    _write_sharded_registry(evidence, _durable_evidence_rows())
    staging = tmp_path / "reports" / "occurrence_evidence.jsonl"
    staging.parent.mkdir()
    staging.write_text(
        "".join(json.dumps(row) + "\n" for row in _durable_evidence_rows()), encoding="utf-8"
    )
    output = tmp_path / "validation.tsv"

    assert (
        V.main([str(legacy), "--evidence-registry", str(staging), "--out", str(output), "--quiet"])
        == 0
    )
    assert _finding_codes(output) == set()
    assert "qualified record bindings: NOT CHECKED" in capsys.readouterr().err


def test_sharded_loaders_name_the_shard_file_and_line(tmp_path):
    fixture = qualified_binding_fixture(tmp_path)
    binding_dir = fixture["binding_path"].with_name("qualified_record_bindings.jsonl.d")
    _write_sharded_registry(binding_dir, [fixture["binding"]])
    fixture["binding_path"].unlink()
    shard = binding_dir / layout.shard_name(fixture["evidence_id"])
    fixture["trait_path"].write_text(
        str(fixture["record_text"]) + "# curator edit\n", encoding="utf-8"
    )

    loaded, findings = V.load_qualified_record_bindings(
        binding_dir,
        {fixture["evidence_id"]: fixture["evidence"]},
        repo_root=fixture["repo"],
        traits_root=fixture["traits"],
    )
    assert set(loaded) == {fixture["evidence_id"]}
    assert [(finding.code, finding.file) for finding in findings] == [
        ("binding_record_sha256_mismatch", f"{shard}:1")
    ]

    _loaded, findings = V.load_qualified_record_bindings(
        binding_dir,
        {},
        repo_root=fixture["repo"],
        traits_root=fixture["traits"],
    )
    # Coverage findings name the registry directory, not a shard.
    assert f"{binding_dir}:0" in {
        finding.file for finding in findings if finding.code == "binding_extra_evidence"
    }

    evidence_dir = tmp_path / "occurrence_evidence.jsonl.d"
    tampered = dict(fixture["evidence"], source_release="110.0")
    _write_sharded_registry(evidence_dir, [tampered])
    registry, findings = V.load_evidence_registry(evidence_dir)
    assert registry == {}
    assert findings
    assert {finding.file for finding in findings} == {
        f"{evidence_dir / layout.shard_name(tampered['evidence_id'])}:1"
    }


@pytest.mark.parametrize("option", ["--pdxk-source-root", "--pdxk-receipt-root"])
def test_pdxk_cli_requires_both_private_roots(tmp_path, option):
    with pytest.raises(SystemExit) as error:
        V.main([option, str(tmp_path)])
    assert error.value.code == 2


@pytest.mark.parametrize(
    ("source", "locator", "release", "codes_expected"),
    [
        ("MetalPDB", "mapping.jsonl", "opaque", {"metalpdb_provider_receipt_required"}),
        (
            "Other",
            "urn:proteintraitsmech:metalpdb-sifts-receipt:sha256:" + "a" * 64,
            "opaque",
            {"metalpdb_provider_receipt_required"},
        ),
        (
            "BioLiP",
            "mapping.jsonl",
            "metalpdb-site-capture:sha256:" + "b" * 64,
            {"metalpdb_provider_receipt_required", "biolip_provider_receipt_required"},
        ),
        ("Other", "mapping.jsonl", "opaque", {"sifts_provider_receipt_required"}),
    ],
)
def test_unproven_pdxk_claim_preserves_each_provider_lock(
    tmp_path, source, locator, release, codes_expected
):
    evidence = pending_sifts_evidence(
        trait_id="proteintraitsmech:METAL_BINDING_SITE",
        evidence_source=source,
        provider_source=locator,
        source_release=release,
    )
    path = tmp_path / "evidence.jsonl"
    path.write_text(json.dumps(evidence) + "\n")
    ledger, findings = V.load_evidence_registry(
        path,
        pdxk_source_root=tmp_path,
        pdxk_receipt_root=tmp_path,
        registry={"UniProtKB:P12345": reference()},
    )
    assert not ledger
    assert codes(findings) == codes_expected


def test_standalone_pdxk_replay_dereferences_the_exact_occurrence(tmp_path, monkeypatch):
    import os
    import shutil

    if not (private := os.environ.get("PDXK_NATIVE_SOURCE_ROOT")):
        pytest.skip("private PDXK source captures required")
    from ground_uniprot_examples import _staged_reference
    from pdxk_verified_receipt import (
        SOURCE_FILES,
        build_verified_receipt,
        expected_evidence,
        receipt_bytes,
        receipt_digest,
        receipt_path,
    )

    sources = Path(private)
    receipts = tmp_path / "receipts"
    receipts.mkdir()
    fetched_reference = (
        ROOT
        / "data/grounding_snapshots/pdxk-4en4/site-capture-uniprot-2026_04"
        / "fetched-protein.jsonl"
    )
    protein = _staged_reference(json.loads(fetched_reference.read_text()))
    reference_path = tmp_path / "qualified-proteins.jsonl"
    reference_path.write_text(json.dumps(protein) + "\n")
    receipt, mapping = build_verified_receipt(sources, protein)
    entry = receipt_path(receipts, receipt_digest(receipt))
    entry.write_bytes(receipt_bytes(receipt))
    evidence = expected_evidence(receipt, mapping)
    ledger = tmp_path / "grounding.jsonl"
    ledger.write_text(json.dumps(evidence) + "\n")
    claim = {
        **{key: evidence[key] for key in V.OCCURRENCE_EVIDENCE_FIELDS if key in evidence},
        "source_evidence_id": evidence["evidence_id"],
        "qualification_status": "QUALIFIED",
    }
    exemplar = {
        **protein,
        "qualification_status": "QUALIFIED",
        "source": "UNIPROT_GROUNDING",
        "trait_occurrences": [claim],
    }
    record_path = tmp_path / "metal-site.yaml"
    record_path.write_text(
        yaml.safe_dump(
            {
                "identifier": evidence["trait_id"],
                "trait_axis": "STRUCTURE",
                "trait_category": "STRUCT_METAL_SITE",
                "canonical_examples": [exemplar],
            }
        )
    )
    report = tmp_path / "findings.tsv"
    # Other source registries have no role in this isolated evidence/record pair.
    monkeypatch.setattr(V, "DEFAULT_MEMBERSHIP_REGISTRY", tmp_path / "unused-memberships.jsonl")
    args = [
        str(record_path),
        "--registry",
        str(reference_path),
        "--evidence-registry",
        str(ledger),
        "--out",
        str(report),
        "--require-qualified",
        "--quiet",
    ]
    assert V.main(args) == 1
    assert "metalpdb_provider_receipt_required" in report.read_text()
    replay = ["--pdxk-source-root", str(sources), "--pdxk-receipt-root", str(receipts)]
    assert V.main([*args, *replay]) == 0, report.read_text()

    moved = tmp_path / "moved-sources"
    moved.mkdir()
    for name in SOURCE_FILES:
        shutil.copyfile(sources / name, moved / name)
    site_file = moved / "4en4_2.json"
    site_file.write_bytes(site_file.read_bytes() + b" ")
    assert (
        V.main([*args, "--pdxk-source-root", str(moved), "--pdxk-receipt-root", str(receipts)]) == 1
    )
    assert "metalpdb_provider_receipt_required" in report.read_text()

    opaque = {**evidence, "provider_entry_sha256": "0" * 64}
    opaque["evidence_id"] = V.compute_evidence_id(opaque)
    ledger.write_text(json.dumps(opaque) + "\n")
    assert V.main([*args, *replay]) == 1
    assert "metalpdb_provider_receipt_required" in report.read_text()

    # A self-consistently rehashed foreign evidence row cannot borrow the valid receipt.
    changed = {**evidence, "evidence_source": "BioLiP"}
    changed["evidence_id"] = V.compute_evidence_id(changed)
    ledger.write_text(json.dumps(changed) + "\n")
    assert V.main([*args, *replay]) == 1
    findings = report.read_text()
    assert all(
        code in findings
        for code in (
            "metalpdb_provider_receipt_required",
            "biolip_provider_receipt_required",
            "unknown_source_evidence",
        )
    )


@pytest.fixture
def private_report_case(tmp_path):
    from pdxk_verified_receipt import SOURCE_FILES

    case = tmp_path.resolve()
    sources = case / "private-sources"
    receipts = case / "private-receipts"
    sources.mkdir()
    receipts.mkdir()
    for name in SOURCE_FILES:
        (sources / name).write_bytes(("private fixture " + name).encode())
    receipt = receipts / ("a" * 64 + ".json")
    receipt.write_bytes(b"private receipt fixture")
    trait = case / "trait.yaml"
    trait.write_text("identifier: example:trait\n")
    registry = case / "registry.jsonl"
    evidence = case / "evidence.jsonl"
    registry.write_text("")
    evidence.write_text("")
    args = [
        str(trait),
        "--registry",
        str(registry),
        "--evidence-registry",
        str(evidence),
        "--membership-registry",
        str(registry),
        "--pdxk-source-root",
        str(sources),
        "--pdxk-receipt-root",
        str(receipts),
        "--quiet",
    ]
    return case, sources, receipt, args


@pytest.mark.parametrize("target", ["source", "receipt"])
@pytest.mark.parametrize(
    "alias", ["direct", "symlink", "hardlink", "directory symlink", "case variant"]
)
def test_validator_refuses_private_report_alias(private_report_case, target, alias):
    case, sources, receipt, args = private_report_case
    original = sources / "4en4_2.json" if target == "source" else receipt
    original_bytes = original.read_bytes()
    report = case / "external.tsv"
    if alias == "direct":
        report = original
    elif alias == "symlink":
        report.symlink_to(original)
    elif alias == "hardlink":
        report.hardlink_to(original)
    elif alias == "directory symlink":
        report.symlink_to(original.parent, target_is_directory=True)
        report = report / original.name
    else:
        report = original.with_name(original.name.upper())
        if not report.exists():
            pytest.skip("case-sensitive filesystem")
    assert V.main([*args, "--out", str(report), "--fail-on", "never"]) == 2
    assert original.read_bytes() == original_bytes
    assert report.samefile(original)


@pytest.mark.parametrize(
    "mode",
    ["no matching traits", "allow missing", "missing evidence ledger", "forged evidence ledger"],
)
def test_validator_rejects_private_output_before_reading_inputs(
    private_report_case, monkeypatch, mode
):
    case, _, receipt, args = private_report_case
    if mode in {"no matching traits", "allow missing"}:
        args[0] = str(case / "absent.yaml")
        if mode == "allow missing":
            args.append("--allow-missing")
    elif mode == "missing evidence ledger":
        (case / "evidence.jsonl").unlink()
    else:
        (case / "evidence.jsonl").write_text('{"provider_entry_sha256":"opaque"}\n')
    monkeypatch.setattr(
        V, "iter_yaml_files", lambda roots: pytest.fail("validation began before output preflight")
    )
    original = receipt.read_bytes()
    assert V.main([*args, "--out", str(receipt)]) == 2
    assert receipt.read_bytes() == original


@pytest.mark.parametrize("target", ["source", "receipt"])
def test_validator_cannot_create_directory_at_missing_reserved_address(private_report_case, target):
    _, sources, receipt, args = private_report_case
    reserved = sources / "4EN4.pdb" if target == "source" else receipt
    reserved.unlink()
    assert V.main([*args, "--out", str(reserved / "new" / "report.tsv")]) == 2
    assert not reserved.exists()


@pytest.mark.parametrize("target", ["separate", "co-located", "indirect co-located"])
def test_validator_preserves_independent_private_report_destinations(private_report_case, target):
    case, _, receipt, args = private_report_case
    directory = case if target == "separate" else receipt.parent
    if target == "indirect co-located":
        directory = case / "receipt-alias"
        directory.symlink_to(receipt.parent, target_is_directory=True)
    report = directory / "new" / "report.tsv"
    original = receipt.read_bytes()
    assert V.main([*args, "--out", str(report)]) == 0
    assert report.read_text().startswith("file\ttrait_id\t")
    assert receipt.read_bytes() == original


@pytest.mark.parametrize("alias", ["late hardlink", "late parent symlink"])
def test_validator_rechecks_private_input_alias_at_report_publication(
    private_report_case, monkeypatch, alias
):
    case, _, receipt, args = private_report_case
    directory = case / "reports"
    directory.mkdir()
    moved = case / "original-report-directory"
    report = directory / receipt.name
    original = receipt.read_bytes()
    write_header = V.csv.DictWriter.writeheader

    def redirect_after_header(writer):
        result = write_header(writer)
        if alias == "late hardlink":
            report.hardlink_to(receipt)
        else:
            directory.rename(moved)
            directory.symlink_to(receipt.parent, target_is_directory=True)
        return result

    monkeypatch.setattr(V.csv.DictWriter, "writeheader", redirect_after_header)
    assert V.main([*args, "--out", str(report)]) == 2
    assert report.samefile(receipt)
    assert receipt.read_bytes() == original
    assert not list((moved if moved.exists() else directory).glob(".pdxk-report-*"))


@pytest.mark.parametrize("older_resolve", [False, True])
def test_validator_reports_output_symlink_loops_before_missing_early_exit(
    private_report_case, monkeypatch, capsys, older_resolve
):
    case, _, _, args = private_report_case
    report, other = case / "loop.tsv", case / "other.tsv"
    report.symlink_to(other)
    other.symlink_to(report)
    if older_resolve:
        resolve = Path.resolve

        def legacy_resolve(path, *args, **kwargs):
            if path == report:
                raise RuntimeError("Symlink loop")
            return resolve(path, *args, **kwargs)

        monkeypatch.setattr(Path, "resolve", legacy_resolve)
    args[0] = str(case / "missing.yaml")
    assert V.main([*args, "--allow-missing", "--out", str(report)]) == 2
    assert "ERROR:" in capsys.readouterr().err
    assert report.is_symlink() and other.is_symlink()


def test_private_report_streams_to_null_without_allocating_or_replacing_files(
    private_report_case, monkeypatch
):
    import os
    import stat

    _, _, _, args = private_report_case
    sink = Path(os.devnull)
    before = sink.stat()
    if not stat.S_ISCHR(before.st_mode):
        pytest.skip("requires a character-device null sink")

    open_file = os.open

    def refuse_creation(path, flags, *args, **kwargs):
        if flags & os.O_CREAT:
            pytest.fail("the null sink must not create a temporary report")
        return open_file(path, flags, *args, **kwargs)

    def refuse_replacement(*args, **kwargs):
        pytest.fail("the null sink must never be replaced")

    # Protect the real system device even when this test runs against the regressed code.
    monkeypatch.setattr(os, "open", refuse_creation)
    monkeypatch.setattr(os, "replace", refuse_replacement)
    assert V.main([*args, "--out", str(sink)]) == 0
    assert os.path.samestat(before, sink.stat())


def test_private_fifo_reader_receives_the_complete_report(private_report_case):
    import os
    import select
    import stat
    import time
    from concurrent.futures import ThreadPoolExecutor

    case, sources, receipt, args = private_report_case
    inputs = {path: path.read_bytes() for path in (*sources.iterdir(), receipt)}
    args.extend(["--require-qualified", "--fail-on", "never"])
    report = case / "report.tsv"
    assert V.main([*args, "--out", str(report)]) == 0
    expected = report.read_bytes()
    assert b"\tno_qualified_example\t" in expected
    fifo = case / "report.fifo"
    os.mkfifo(fifo)
    before = fifo.stat()

    def receive(fd):
        deadline = time.monotonic() + 4
        data = bytearray()
        while len(data) < len(expected):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
                raise TimeoutError("FIFO reader did not receive the complete findings TSV")
            data.extend(os.read(fd, 65536))
        return bytes(data)

    # Establish the real read endpoint before the synchronous writer opens its end.
    with os.fdopen(os.open(fifo, os.O_RDONLY | os.O_NONBLOCK), "rb", buffering=0) as reader:
        with ThreadPoolExecutor(max_workers=1) as pool:
            incoming = pool.submit(receive, reader.fileno())
            assert V.main([*args, "--out", str(fifo)]) == 0
            assert stat.S_ISFIFO(fifo.stat().st_mode)
            assert os.path.samestat(before, fifo.stat())
            assert incoming.result(timeout=5) == expected
            assert os.read(reader.fileno(), 1) == b""
    assert all(path.read_bytes() == original for path, original in inputs.items())


def test_private_report_replaces_an_existing_regular_file_atomically(private_report_case):
    case, _, _, args = private_report_case
    report = case / "report.tsv"
    report.write_bytes(b"previous report\n")
    previous = case / "previous-inode"
    previous.hardlink_to(report)
    assert V.main([*args, "--out", str(report)]) == 0
    assert report.read_bytes().startswith(b"file\ttrait_id\t")
    assert previous.read_bytes() == b"previous report\n"
    assert not previous.samefile(report)


def test_private_report_rejects_unix_socket_intact(private_report_case, monkeypatch):
    import os
    import socket
    import stat

    case, _, _, args = private_report_case
    report = case / "report.sock"
    monkeypatch.chdir(case)  # Short AF_UNIX address even with a long pytest base directory.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(report.name)
        except PermissionError:
            pytest.skip("this sandbox prohibits creating an AF_UNIX socket")
        before = report.stat()
        assert V.main([*args, "--out", str(report)]) == 2
        assert stat.S_ISSOCK(report.stat().st_mode)
        assert os.path.samestat(before, report.stat())


def test_private_fifo_swapped_to_protected_hardlink_before_open_is_preserved(
    private_report_case, monkeypatch
):
    import os

    case, sources, _, args = private_report_case
    source = sources / "4en4_2.json"
    snapshot = source.read_bytes()
    fifo = case / "report.fifo"
    os.mkfifo(fifo)
    open_file = os.open
    swapped = False

    def swap_before_open(path, flags, *args, **kwargs):
        nonlocal swapped
        if Path(path).name == fifo.name and flags & os.O_ACCMODE != os.O_RDONLY:
            fifo.unlink()
            fifo.hardlink_to(source)
            swapped = True
        return open_file(path, flags, *args, **kwargs)

    with os.fdopen(open_file(fifo, os.O_RDONLY | os.O_NONBLOCK), "rb"):
        monkeypatch.setattr(os, "open", swap_before_open)
        assert V.main([*args, "--out", str(fifo)]) == 2
    assert swapped and fifo.samefile(source)
    assert source.read_bytes() == snapshot


def test_private_regular_report_swapped_to_fifo_during_serialization_stays_fifo(
    private_report_case, monkeypatch
):
    import os
    import stat

    case, _, _, args = private_report_case
    report = case / "report.tsv"
    report.write_text("previous report")
    write_header = V.csv.DictWriter.writeheader
    replacement = None

    def replace_after_header(writer):
        nonlocal replacement
        result = write_header(writer)
        report.unlink()
        os.mkfifo(report)
        replacement = report.stat()
        return result

    monkeypatch.setattr(V.csv.DictWriter, "writeheader", replace_after_header)
    assert V.main([*args, "--out", str(report)]) == 2
    assert stat.S_ISFIFO(report.stat().st_mode)
    assert os.path.samestat(replacement, report.stat())


@pytest.mark.parametrize("source", ["manifest.json", "O00764.json.gz", "resolved.jsonl", "explicit", "approval"])
@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_report_protects_public_proofs_without_private_roots(tmp_path, monkeypatch, source, alias):
    import pdxk_public_site as public

    monkeypatch.setattr(public, "PINS_DIR", tmp_path / "snapshot")
    public.PINS_DIR.mkdir()
    ledger = tmp_path / "selected.jsonl"
    proof = ledger if source in {"explicit", "approval"} else public.PINS_DIR / source
    proof.write_bytes(b"captured proof fixture")
    output = tmp_path / "report.tsv"
    if alias == "direct":
        output = proof
    elif alias == "symlink":
        output.symlink_to(proof)
    else:
        output.hardlink_to(proof)
    args = [str(tmp_path / "absent.yaml"), "--allow-missing", "--out", str(output)]
    if source == "explicit":
        args.extend(["--binding-resolution-ledger", str(ledger)])
    elif source == "approval":
        args.extend(["--binding-approval-ledger", str(ledger), "--binding-approval-sha256", "a" * 64])
    monkeypatch.setattr(V, "iter_yaml_files", lambda _: pytest.fail("preflight ran too late"))
    assert V.main(args) == 2
    assert proof.read_bytes() == b"captured proof fixture"
    assert output.samefile(proof)


def test_report_rechecks_default_public_proof_after_open(tmp_path, monkeypatch):
    import os
    import pdxk_public_site as public

    monkeypatch.setattr(public, "PINS_DIR", tmp_path)
    proof = tmp_path / "manifest.json"
    proof.write_bytes(b"untouched public proof")
    output = tmp_path / "report.tsv"
    open_file = os.open

    def redirect_at_open(path, flags, *args, **kwargs):
        if path == output:
            output.hardlink_to(proof)
        return open_file(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", redirect_at_open)
    with pytest.raises(ValueError, match="protected PDXK"):
        V._write_findings(output, [])
    assert output.samefile(proof)
    assert proof.read_bytes() == b"untouched public proof"
