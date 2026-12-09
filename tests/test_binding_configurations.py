"""Validate synthetic binding assertions as complete ProteinTraitRecord YAML files."""

import re
import sys
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from validate_strict import validate_one  # noqa: E402


ZINC = {"partner_id": "CHEBI:29105", "partner_kind": "METAL_ION"}
MAGNESIUM = {"partner_id": "CHEBI:18420", "partner_kind": "METAL_ION"}
BIOTIN = {"partner_id": "CHEBI:15956", "partner_kind": "SMALL_MOLECULE"}
DNA = {"partner_id": "CHEBI:16991", "partner_kind": "DNA"}


def configuration(*partners, **fields):
    return {
        "binding_unit": "PER_SITE",
        "unit_label": "binding site",
        "partners": list(partners),
        "evidence": [{"reference": "fixture:binding-study"}],
        **fields,
    }


def validate(tmp_path, *configurations):
    record = {
        "identifier": "proteintraitsmech:BINDING_TEST",
        "label": "Binding validation fixture",
        "trait_axis": "STRUCTURE",
    }
    if configurations:
        record["binding_configurations"] = list(configurations)
    path = tmp_path / "record.yaml"
    path.write_text(yaml.safe_dump(record))
    return validate_one(path)


def rejects(tmp_path, config):
    errors = validate(tmp_path, config)
    assert errors, "strict validation accepted the invalid binding configuration"
    assert all(error["category"] != "validator_crash" for error in errors), errors


def center(label="Zn1"):
    return {"center_label": label, "coordination_number": 4}


def test_legacy_record_without_binding_configurations(tmp_path):
    assert validate(tmp_path) == []


def test_readme_binding_examples_pass_strict_validation(tmp_path):
    blocks = re.findall(
        r"^```yaml\n(binding_configurations:.*?)\n```$",
        (REPO / "README.md").read_text(),
        flags=re.MULTILINE | re.DOTALL,
    )
    assert blocks, "expected a worked binding example in the README"
    for block in blocks:
        assert validate(tmp_path, *yaml.safe_load(block)["binding_configurations"]) == []


def test_scoped_counts_and_alternative_configurations(tmp_path):
    # The second ion has no reported species. Only one of the centers is assigned.
    mixed_site = configuration(
        {
            **ZINC,
            "minimum_partner_count": 1,
            "metal_centers": [{**center(), "geometry": "tetrahedral"}],
        },
        total_metal_ions=2,
    )
    # Four donors around one zinc atom are compatible with one ion per site.
    one_zinc = configuration(
        {**ZINC, "partner_count": 1, "metal_centers": [center()]},
        total_metal_ions=1,
    )
    assert validate(tmp_path, mixed_site, one_zinc) == []


def test_chemical_and_macromolecular_partners_with_different_units(tmp_path):
    tetramer = configuration(
        {**BIOTIN, "partner_count": 4},
        binding_unit="PER_BIOLOGICAL_ASSEMBLY",
        unit_label="tetramer",
        conditions="saturating biotin",
    )
    chain = configuration(
        {
            **DNA,
            "partner_label": "DNA duplex",
            "minimum_partner_count": 1,
            "maximum_partner_count": 2,
        },
        binding_unit="PER_PROTEIN_CHAIN",
        unit_label="DNA-binding chain",
    )
    motif = configuration(
        {"partner_id": "UniProtKB:P0DP23", "partner_kind": "PROTEIN"},
        binding_unit="PER_TRAIT_OCCURRENCE",
        unit_label="calmodulin-binding motif",
    )
    assert validate(tmp_path, tetramer, chain, motif) == []


@pytest.mark.parametrize(
    "kind", ["RNA", "PEPTIDE", "POLYSACCHARIDE", "MACROMOLECULAR_COMPLEX", "OTHER_MACROMOLECULE"]
)
def test_unquantified_macromolecular_partner(tmp_path, kind):
    partner = {"partner_id": "fixture:partner", "partner_kind": kind}
    assert validate(tmp_path, configuration(partner)) == []


@pytest.mark.parametrize("field", ["binding_unit", "unit_label", "partners", "evidence"])
def test_required_configuration_fields(tmp_path, field):
    config = configuration(ZINC)
    del config[field]
    rejects(tmp_path, config)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("binding_unit", "PER_ASSAY"),
        ("unit_label", "   "),
        ("partners", []),
        ("evidence", []),
        ("evidence", [{"notes": "no supporting reference"}]),
        ("evidence", [{"reference": "   "}]),
        ("total_metal_ions", 0),
        ("total_metal_ions", 1.5),
    ],
)
def test_invalid_configuration_fields(tmp_path, field, value):
    rejects(tmp_path, configuration(ZINC, **{field: value}))


@pytest.mark.parametrize(
    "partner",
    [
        {"partner_kind": "METAL_ION"},
        {"partner_id": "CHEBI:29105"},
        {**ZINC, "partner_id": "zinc"},
        {**ZINC, "partner_id": "https://example.org/zinc"},
        {**ZINC, "partner_kind": "ATOM"},
        {**DNA, "partner_label": " "},
        {**ZINC, "partner_count": 0},
        {**ZINC, "minimum_partner_count": -1},
        {**ZINC, "maximum_partner_count": 0},
        {**ZINC, "partner_count": 1.5},
        {**ZINC, "minimum_partner_count": 3, "maximum_partner_count": 2},
        {**ZINC, "partner_count": 1, "minimum_partner_count": 1},
        {**ZINC, "partner_count": 1, "maximum_partner_count": 1},
        {**BIOTIN, "metal_centers": [center()]},
        {**ZINC, "metal_centers": [{"center_label": "Zn1"}]},
        {**ZINC, "metal_centers": [{"coordination_number": 6}]},
        {**ZINC, "metal_centers": [center(" ")]},
        {**ZINC, "metal_centers": [{**center(), "coordination_number": 0}]},
        {**ZINC, "metal_centers": [{**center(), "coordination_number": 4.5}]},
        {**ZINC, "metal_centers": [center(), center()]},
    ],
)
def test_invalid_partner_or_center(tmp_path, partner):
    rejects(tmp_path, configuration(partner))


@pytest.mark.parametrize("limit", ["partner_count", "maximum_partner_count"])
def test_listed_centers_cannot_exceed_partner_count(tmp_path, limit):
    partner = {**ZINC, limit: 1, "metal_centers": [center("Zn1"), center("Zn2")]}
    rejects(tmp_path, configuration(partner))


def test_duplicate_partner_identifier_with_different_kinds(tmp_path):
    rejects(tmp_path, configuration(ZINC, {**ZINC, "partner_kind": "SMALL_MOLECULE"}))


def test_total_metal_ions_requires_at_least_one_metal_partner(tmp_path):
    rejects(tmp_path, configuration(DNA, total_metal_ions=1))


@pytest.mark.parametrize(
    "zinc_count",
    [
        {"partner_count": 2},
        {"minimum_partner_count": 2},
        {"metal_centers": [center("Zn1"), center("Zn2")]},
    ],
)
def test_total_counts_known_and_unquantified_metal_partners(tmp_path, zinc_count):
    partners = [{**ZINC, **zinc_count}, MAGNESIUM, {**BIOTIN, "partner_count": 4}]
    assert validate(tmp_path, configuration(*partners, total_metal_ions=3)) == []
    rejects(tmp_path, configuration(*partners, total_metal_ions=2))
