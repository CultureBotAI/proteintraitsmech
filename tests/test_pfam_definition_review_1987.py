"""After #1987, 2026-12-30. Test attribution checks using synthetic mappings only."""

from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import pfam_definition_review_1987 as review  # noqa: E402


@pytest.fixture
def mapped():
    return dict(identifier="Pfam:PF99999", definition="Example", license="fixture",
                definition_source=yaml.safe_load(review.borrowed_source("IPR999999", "PF99999")),
                mapped_xrefs=[dict(object="InterPro:IPR999999", mapping_source="pfam2interpro")])


def test_direct_and_mapped_attribution(mapped):
    assert review.attribution(mapped) == "interpro_abstract"
    mapped["definition_source"] = yaml.safe_load(review.borrowed_source("IPR999999", "PF99999", True))
    assert review.attribution(mapped) == "interpro_description"
    mapped["definition_source"] = "Pfam"
    assert review.attribution(mapped) == "pfam"


@pytest.mark.parametrize("field,value", [
    ("identifier", "Pfam:PF99998"), ("mapped_xrefs", []), ("definition_source", ""),
    ("mapped_xrefs", [dict(object="InterPro:IPR999998", mapping_source="pfam2interpro")]),
    ("mapped_xrefs", [dict(object="InterPro:IPR999999", mapping_source="other")]),
])
def test_neither_mapping_nor_credit_alone_suffices(mapped, field, value):
    mapped[field] = value
    assert review.attribution(mapped) == "unresolved"


@pytest.mark.parametrize("field", ["definition", "license"])
def test_incomplete(mapped, field):
    mapped.pop(field)
    assert review.attribution(mapped) == "incomplete"


def test_foreign_receipt():
    with pytest.raises(ValueError, match="receipt"):
        review.audit(b"{}", True)
