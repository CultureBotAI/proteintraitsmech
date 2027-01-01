import importlib
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
align = importlib.import_module("seed_cofactor_alignment")


@pytest.mark.parametrize("number,symbol,alias", [
    ("33336", "La", "lanthanum"),
    ("33382", "Lu", "lutetium"),
])
def test_category_is_provenance_only(number, symbol, alias):
    inputs = {"cofactor_id": alias, "category": "metals"}
    fresh = align.build_aligned(number, symbol, {}, inputs)
    saved = align.OUT_DIR / f"{symbol.lower()}-chebi{number}.yaml"
    for text in (fresh, saved.read_text()):
        record = yaml.safe_load(text)
        assert [s["synonym_text"] for s in record["synonyms"]] == [alias]
        assert "MicroGrowAgents" in record["definition_source"]
        assert "metals" in record["definition_source"]


# Source name, old number, verified target and the preferred label in compounds.tsv.gz.
@pytest.mark.parametrize("term,old,target,label", [
    ("Eu", "33375", "32999", "europium atom"),
    ("Gd", "33376", "33375", "gadolinium atom"),
    ("Tb", "33377", "33376", "terbium atom"),
    ("Dy", "33373", "33377", "dysprosium atom"),
    ("Pr", "33401", "49828", "praseodymium atom"),
    ("W", "30154", "27998", "tungsten"),
    ("pantothenate", "16646", "16454", "pantothenate"),
    ("H4MPT", "15361", "17321", "5,6,7,8-tetrahydromethanopterin"),
    ("vitamin B12", "16335", "176843", "vitamin B12"),
    ("CoM", "17755", "17905", "coenzyme M"),
    ("CoB", "15721", "28890", "coenzyme B"),
    ("siroheme", "28788", "28599", "siroheme"),
    ("heme C", "60052", "60562", "ferroheme c"),
    ("heme A", "60344", "24479", "heme a"),
    ("methanophenazine", "62733", "29118", "methanophenazine"),
    ("mycofactocin", "145862", "167637", "mycofactocin"),
    ("FMN", "17621", "17621", "FMN"),
])
def test_alignment_checks_the_proposed_label(term, old, target, label):
    assert align.checked_id("CHEBI:" + old, term, {target: label}) == "CHEBI:" + target
    with pytest.raises(ValueError, match=term):
        align.checked_id("CHEBI:" + old, term, {target: "unrelated compound"})


@pytest.mark.parametrize("term,old", [
    ("F420", "28343"),
    ("biotin carboxyl carrier protein", "61202"),
])
def test_no_exact_link_for_a_family_or_protein(term, old):
    assert align.checked_id("CHEBI:" + old, term, {"16848": "coenzyme γ-F420-2"}) == ""


def test_remap_simultaneously_and_keep_native_traits():
    records = {
        "CHEBI:33375": ("eu-trait", "Eu"),
        "CHEBI:33376": ("gd-trait", "Gd"),
        "CHEBI:15361": ("pyruvate-trait", ""),
    }
    mg = {"CHEBI:15361": {"name": "H4MPT"}}
    names = {"33375": "gadolinium atom", "32999": "europium atom", "15361": "pyruvate",
             "17321": "5,6,7,8-tetrahydromethanopterin"}
    ours, linked, held = align.align_sources(records, mg, names)
    assert ours == {"CHEBI:32999": "eu-trait", "CHEBI:33375": "gd-trait",
                    "CHEBI:15361": "pyruvate-trait"}
    assert linked == {"CHEBI:17321": {"name": "H4MPT"}}
    assert not held
