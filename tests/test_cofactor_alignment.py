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


def test_unresolved_and_duplicate_traits_are_visible_without_false_links(capsys):
    records = {
        "CHEBI:24024": ("old-mfr", "MFR"),
        "CHEBI:25374": ("old-moco", "MoCo"),
        "CHEBI:17755": ("old-com", "CoM"),
        "CHEBI:17905": ("native-com", ""),
        "CHEBI:28788": ("old-siroheme", "siroheme"),
        "CHEBI:28599": ("native-siroheme", ""),
        "CHEBI:15721": ("old-cob", "CoB"),
        "CHEBI:28890": ("native-cob", ""),
    }
    mg = {cid: {"name": term} for cid, (_, term) in records.items() if term}
    labels = {"17905": "coenzyme M", "28599": "siroheme", "28890": "coenzyme B",
              "17448": "methanofuran", "21437": "Mo-molybdopterin cofactor"}
    ours, linked, held = align.align_sources(records, mg, labels)
    assert ours == {"CHEBI:17905": "native-com", "CHEBI:28599": "native-siroheme",
                    "CHEBI:28890": "native-cob"}
    assert linked.keys() == ours.keys()
    assert {v[0] for v in held.values()} == {v[0] for v in records.values() if v[1]}
    log = capsys.readouterr().err
    for key in ("24024", "25374", "old-com", "native-com", "old-siroheme", "native-siroheme"):
        assert key in log


@pytest.mark.parametrize("reverse", [True, False])
def test_conflicting_heme_names_do_not_depend_on_source_order(tmp_path, reverse, capsys):
    refs = tmp_path / "data/references"
    refs.mkdir(parents=True)
    rows = ["CHEBI:60052\theme C\theme_c\tmetals\n", "CHEBI:60052\theme d1\theme_d1\tother\n"]
    (refs / "cofactors_complete.tsv").write_text(
        "chebi_id\tchemical_name\tcofactor_id\tcategory\n"
        + "".join(reversed(rows) if reverse else rows)
    )
    raw = align.load_mg_cofactors(tmp_path)
    ours, linked, _ = align.align_sources(
        {"CHEBI:60052": ("siroheme-charge", ""), "CHEBI:60562": ("ferroheme-c", "")},
        raw, {"60052": "siroheme(8−)", "60562": "ferroheme c"},
    )
    assert ours == {"CHEBI:60052": "siroheme-charge", "CHEBI:60562": "ferroheme-c"}
    assert linked == {"CHEBI:60562": {"name": "heme C", "cofactor_id": "heme_c",
                                      "category": "metals"}}
    assert "heme d1" in capsys.readouterr().err


def test_two_source_rows_cannot_overwrite_the_same_target():
    sources = {"CHEBI:33375": {"name": "Eu"}, "CHEBI:32999": {"name": "europium atom"}}
    with pytest.raises(ValueError, match="32999"):
        align.align_sources({}, sources, {"32999": "europium atom"})


def test_crosswalk_refuses_a_changed_pfas_label_before_writing(tmp_path, monkeypatch):
    output = tmp_path / "cofactor_crosswalk.tsv"
    output.write_bytes(b"previous export")
    monkeypatch.setattr(align, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(align, "CROSSWALK", output)
    monkeypatch.setattr(align, "our_chebi_ids", dict)
    monkeypatch.setattr(align, "load_mg_cofactors", lambda root: {})
    labels = {"16238": "FAD", "15846": "NAD+", "30411": "adenosine", "33913": "corrinoid"}
    monkeypatch.setattr(align, "load_names", lambda: (labels, {}))
    monkeypatch.setattr(sys, "argv", ["align", "--mg-root", str(tmp_path), "--apply"])
    with pytest.raises(ValueError, match="cobalamin"):
        align.main()
    assert output.read_bytes() == b"previous export"
