"""Check literature affinity observations through the normal closed trait-record validator."""

from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_strict import validate_one  # noqa: E402


def measurement(**overrides):
    return {
        "target_protein_id": "UniProtKB:P0DP23",
        "target_material": "purified recombinant mature construct",
        "target_source_taxon_id": "NCBITaxon:9606",
        "partner_id": "CHEBI:29108",
        "partner_kind": "METAL_ION",
        "partner_material": "calcium ion supplied as calcium chloride",
        "assay_system": "PURIFIED_IN_VITRO",
        "method": "ITC",
        "method_details": "Thermograms fitted per the cited experimental protocol",
        "metric": "KD",
        "relation": "EQUAL",
        "value": 5.3,
        "unit": "MICROMOLAR",
        "conditions": {"ph": 7.2, "temperature_celsius": 25, "buffer": "HEPES"},
        "source_locator": "Table 2, first row",
        "evidence": {"reference": "fixture:synthetic-assay"},
        **overrides,
    }


def errors(tmp_path, *observations):
    record = {"identifier": "fixture:binding", "label": "binding trait", "trait_axis": "FUNCTION"}
    if observations:
        record["experimental_binding_affinities"] = list(observations)
    path = tmp_path / "affinity.yaml"
    path.write_text(yaml.safe_dump(record))
    found = validate_one(path)
    assert all(row["category"] != "validator_crash" for row in found), found
    return found


def rejects(tmp_path, observation, path=None):
    found = errors(tmp_path, observation)
    assert found, "invalid affinity measurement passed"
    if path is not None:
        assert f"/experimental_binding_affinities/0/{path}" in [row["path"] for row in found], found


def test_legacy_trait_and_measurement_specific_context(tmp_path):
    assert errors(tmp_path) == []
    purified = measurement(
        replicates=3, interpretation="APPARENT",
        uncertainty={"kind": "SD", "value": 0.3, "description": "between replicates"},
        conditions={"ph": 7, "temperature_celsius": 25, "buffer": "HEPES",
                    "concentration_molar": 0.000002, "partner_concentration_molar": 0.00005},
        assay_parameters=[{"name": "protein construct", "value": "untagged after purification"}],
    )
    cellular = measurement(
        metric="KA", unit="PER_MOLAR", relation="APPROXIMATE", value=56000,
        assay_system="CULTURED_CELLS", assay_taxon_id="NCBITaxon:10090",
        expression_host_taxon_id="NCBITaxon:562", partner_source_taxon_id="NCBITaxon:9606",
        uncertainty={"kind": "CI", "lower": 30000, "upper": 60000, "description": "95% CI"},
        conditions={"temperature_celsius": 37}, missing_context=["BUFFER", "PH"],
    )
    competitive = measurement(
        metric="KI", unit="NANOMOLAR", relation="LT", binding_model="competitive inhibition",
        method="COMPETITION_ASSAY",
    )
    assert errors(tmp_path, purified, cellular, competitive) == []


@pytest.mark.parametrize("relation", ["LT", "LE", "GT", "GE"])
def test_censored_value_without_assumed_precision(tmp_path, relation):
    assay = measurement(relation=relation)
    assert errors(tmp_path, assay) == []
    assay["uncertainty"] = {"kind": "SD", "value": 0.4, "description": "across runs"}
    rejects(tmp_path, assay, "uncertainty")


@pytest.mark.parametrize("system", ["CULTURED_CELLS", "EX_VIVO", "IN_VIVO"])
def test_assay_taxon_independent_of_protein_origin(tmp_path, system):
    assay = measurement(assay_system=system)
    rejects(tmp_path, assay, "assay_taxon_id")
    assay["missing_context"] = ["ASSAY_TAXON"]
    assert errors(tmp_path, assay) == []
    assay["assay_taxon_id"] = "NCBITaxon:9606"
    rejects(tmp_path, assay, "assay_taxon_id")


def test_unreported_environment_and_taxon_are_explicit(tmp_path):
    assay = measurement(conditions={}, missing_context=["PH", "TEMPERATURE", "BUFFER", "TARGET_SOURCE_TAXON"])
    assay.pop("target_source_taxon_id")
    assert errors(tmp_path, assay) == []
    for name, marker in (("ph", "PH"), ("temperature_celsius", "TEMPERATURE"), ("buffer", "BUFFER")):
        incomplete = {**assay, "missing_context": [m for m in assay["missing_context"] if m != marker]}
        rejects(tmp_path, incomplete, "conditions/" + name)
    assay["target_source_taxon_id"] = "NCBITaxon:9606"
    rejects(tmp_path, assay, "target_source_taxon_id")


@pytest.mark.parametrize(("overrides", "path"), [
    ({"value": 0}, "value"), ({"value": -1.2}, "value"),
    ({"value": float("nan")}, "value"), ({"value": float("inf")}, "value"),
    ({"metric": "KD", "unit": "PER_MOLAR"}, "unit"), ({"metric": "KA"}, "unit"),
    ({"metric": "KI", "binding_model": "   "}, "binding_model"),
    ({"metric": "KI", "unit": "PER_NANOMOLAR", "binding_model": "competitive"}, "unit"),
    ({"evidence": {"reference": "  "}}, "evidence/reference"),
    ({"missing_context": ["ASSAY_TAXON", "ASSAY_TAXON"]}, "missing_context/1"),
    ({"missing_context": ["PH"]}, "conditions/ph"),
    ({"assay_parameters": [{"name": "Salt", "value": "A"}, {"name": " salt ", "value": "B"}]},
     "assay_parameters/1/name"),
    ({"assay_parameters": [{"name": " ", "value": "A"}]}, "assay_parameters/0/name"),
    ({"assay_parameters": [{"name": "salt", "value": " "}]}, "assay_parameters/0/value"),
])
def test_incompatible_or_unreported_measurement_fields(tmp_path, overrides, path):
    rejects(tmp_path, measurement(**overrides), path)


@pytest.mark.parametrize(("field", "value"), [
    ("ph", float("nan")), ("temperature_celsius", float("inf")),
    ("ionic_strength_molar", float("nan")), ("concentration_molar", float("inf")),
    ("partner_concentration_molar", float("nan")), ("buffer", "   "),
])
def test_context_requires_finite_or_nonblank_value(tmp_path, field, value):
    assay = measurement()
    assay["conditions"][field] = value
    rejects(tmp_path, assay, "conditions/" + field)


@pytest.mark.parametrize("bounds", [
    {"lower": 0}, {"lower": 1}, {"upper": 7}, {"lower": 0, "upper": 8},
    {"lower": 5.3}, {"upper": 5.3},
])
def test_reported_one_or_two_sided_uncertainty_limits(tmp_path, bounds):
    uncertainty = {"kind": "CI", "description": "reported confidence limits", **bounds}
    assert errors(tmp_path, measurement(uncertainty=uncertainty)) == []


@pytest.mark.parametrize("bounds", [
    {}, {"value": 1, "lower": 2}, {"value": 1, "upper": 7}, {"value": 1, "lower": 2, "upper": 7},
    {"lower": -1}, {"upper": -1}, {"lower": 6}, {"upper": 4},
    {"lower": 8, "upper": 2}, {"lower": 2, "upper": 3},
    {"lower": float("nan")}, {"upper": float("inf")},
    {"lower": 2, "upper": float("inf")}, {"value": float("nan")}, {"value": -0.2},
])
def test_invalid_uncertainty(tmp_path, bounds):
    rejects(tmp_path, measurement(uncertainty={"kind": "reported", "description": "fixture", **bounds}))


@pytest.mark.parametrize(("field", "value"), [
    ("target_source_taxon_id", "NCBITaxon:0"), ("partner_source_taxon_id", "NCBITaxon:09606"),
    ("expression_host_taxon_id", "NCBITaxon:9606\n"), ("assay_taxon_id", "human"),
    ("target_protein_id", "uniprot:P0DP23"), ("partner_id", "not a CURIE"),
    ("method_details", "  "), ("target_material", " "), ("partner_material", " "),
    ("source_locator", " "), ("replicates", 0), ("replicates", 1.25),
    ("metric", "IC50"), ("method", "PREDICTION"), ("unit", "nanomolar"),
    ("assay_system", "human"), ("binding_model", {"unstructured": "object"}),
    ("conditions", "room temperature"), ("assay_parameters", {"name": "setting"}),
    ("missing_context", [{}]), ("uncertainty", ["1.2"]),
])
def test_schema_rejects_malformed_observations_without_crashing(tmp_path, field, value):
    rejects(tmp_path, measurement(**{field: value}))
