"""Cleaning InterPro abstracts without destroying their citations (#159).

Every seeder that read an InterPro abstract stripped inline `<db_xref/>`
elements along with the markup. The element is not decoration -- it is the
accession the sentence is about:

    This domain is usually find associated with <db_xref db="PFAM" dbkey="PF07730"/> .
    ->  This domain is usually find associated with .

16,699 inline db_xrefs across the release, of which 5,521 are EC numbers and
2,930 are UniProt accessions.

The tests that matter here are the ORDER of operations (substitute before
stripping, or the attributes are already gone) and the distinction between
`db_xref` and `cite` -- one is content, the other is an InterPro-internal
bibliography key that genuinely should go.
"""

from __future__ import annotations

import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

from interpro_text import (  # noqa: E402
    DB_PREFIX, clean_abstract, clean_abstract_element, render_xref,
)


# --- the bug ------------------------------------------------------------------------

def test_a_db_xref_is_substituted_not_deleted():
    """THE DEFECT. The accession is the content of the sentence."""
    raw = ('<p>This domain is usually find associated with '
           '<db_xref db="PFAM" dbkey="PF07730"/> .</p>')
    assert clean_abstract(raw) == (
        "This domain is usually find associated with Pfam:PF07730.")


@pytest.mark.parametrize("db,key,want", [
    ("PFAM", "PF07730", "Pfam:PF07730"),
    ("EC", "3.2.2.20", "EC:3.2.2.20"),
    ("SWISSPROT", "P00648", "UniProtKB:P00648"),
    ("INTERPRO", "IPR005398", "InterPro:IPR005398"),
    ("PDBE", "3NGK", "PDB:3NGK"),
    ("CAZY", "GH27", "CAZy:GH27"),
    ("NCBIFAM", "TIGR01564", "NCBIfam:TIGR01564"),
    ("PROSITEDOC", "PDOC00018", "PROSITE:PDOC00018"),
    ("SSF", "52171", "SUPERFAMILY:52171"),
])
def test_each_database_renders_with_its_corpus_prefix(db, key, want):
    assert render_xref(db, key) == want


def test_an_unknown_database_keeps_its_accession():
    """Losing the accession is the bug being fixed, so an unmapped db must not
    fall back to deletion. A slightly odd prefix is the lesser problem."""
    assert render_xref("NEWDB", "X123") == "NEWDB:X123"
    assert "NEWDB:X123" in clean_abstract('<p>see <db_xref db="NEWDB" dbkey="X123"/></p>')


def test_substitution_happens_before_the_generic_tag_strip():
    """Order is the whole bug. Strip tags first and the attributes are gone
    before anything can read them -- which is exactly what the old code did."""
    raw = '<p><i>x</i> <db_xref db="EC" dbkey="1.1.1.1"/> <b>y</b></p>'
    assert clean_abstract(raw) == "x EC:1.1.1.1 y"


# --- what should still be dropped ---------------------------------------------------

def test_a_cite_is_removed_with_its_brackets():
    """`cite idref` is an InterPro-internal publication key, meaningless outside
    their database. Unlike db_xref, deleting it is right."""
    raw = ('<p>Members form hexamers [<cite idref="PUB00019120"/>, '
           '<cite idref="PUB00019121"/>].</p>')
    assert clean_abstract(raw) == "Members form hexamers."


def test_brackets_left_empty_are_swept():
    for raw, want in [("<p>a ( ) b</p>", "a b"),
                      ("<p>a [ , ] b</p>", "a b"),
                      ("<p>a () b</p>", "a b")]:
        assert clean_abstract(raw) == want


def test_brackets_with_content_survive():
    """The sweep must not eat real parentheticals -- including one that now holds
    a substituted accession."""
    assert clean_abstract("<p>ATCase (a trimer) acts</p>") == "ATCase (a trimer) acts"
    assert clean_abstract('<p>x (<db_xref db="EC" dbkey="1.1.1.1"/>) y</p>') \
        == "x (EC:1.1.1.1) y"


def test_entities_are_unescaped_and_whitespace_collapsed():
    assert clean_abstract("<p>alpha &amp;  beta\n  gamma</p>") == "alpha & beta gamma"


def test_space_before_punctuation_is_closed_up():
    assert clean_abstract("<p>a word , and another .</p>") == "a word, and another."


# --- the element entry point --------------------------------------------------------

def test_the_element_path_substitutes_too():
    """seed_interpro parsed with ElementTree and used `itertext()`, which cannot
    see attributes -- so an empty <db_xref/> contributed nothing at all. That is
    why InterPro's own records showed no empty-paren tell while PANTHER's did:
    same deletion, different leftovers."""
    import xml.etree.ElementTree as ET
    el = ET.fromstring('<abstract><p>see <db_xref db="PFAM" dbkey="PF00001"/> '
                       'here</p></abstract>')
    assert clean_abstract_element(el) == "see Pfam:PF00001 here"


def test_a_missing_element_is_empty():
    assert clean_abstract_element(None) == ""


# --- the map ------------------------------------------------------------------------

def test_the_prefix_map_covers_every_database_seen_inline():
    """The twelve that actually occur inside abstracts in the current release."""
    for db in ("INTERPRO", "EC", "SWISSPROT", "PFAM", "PDBE", "CAZY", "NCBIFAM",
               "PROSITEDOC", "GENPROP", "PIRSF", "SSF", "PROSITE"):
        assert db in DB_PREFIX, db


def test_padding_inside_brackets_is_closed_up():
    """InterPro writes `( <db_xref/> )`. Deleting the element left `( )`, which
    the sweep removed; substituting leaves `( Pfam:PF02310 )` -- faithful but
    badly set. 4,663 records had it before this."""
    raw = '<p>a domain ( <db_xref db="PFAM" dbkey="PF02310"/> ) and more</p>'
    assert clean_abstract(raw) == "a domain (Pfam:PF02310) and more"
    assert clean_abstract("<p>x [ y ] z</p>") == "x [y] z"


def test_a_parenthesised_xref_survives_as_a_readable_reference():
    """The Pfam case (#171). `enrich_pfam_definitions` was the FOURTH copy of
    this cleaning and the last found; it used itertext() (blind to attributes)
    and swept only `[ ]`, never `( )`. That combination is exactly why Pfam
    records kept the empty-paren tell after the other three were fixed."""
    raw = ('<p>contains an N-terminal BRCA2 repeat-like region '
           '( <db_xref db="INTERPRO" dbkey="IPR063564"/> ) that mediates '
           'interaction</p>')
    assert clean_abstract(raw) == (
        "contains an N-terminal BRCA2 repeat-like region (InterPro:IPR063564) "
        "that mediates interaction")


@pytest.mark.parametrize("cleaner", ["release", "api"])
def test_asymmetric_inline_references_keep_their_accessions(cleaner):
    from interpro_text import clean_api_description

    raw = ("({swissprot:D4GXU1]), {interpro:IPR028204] and {ec:3.2.1.-]. "
           "Keep {note:example], [a:b], {x:y} and {ec:bad].")
    expected = ("(UniProtKB:D4GXU1), InterPro:IPR028204 and EC:3.2.1.-. "
                "Keep {note:example], [a:b], {x:y} and {ec:bad].")
    if cleaner == "api":
        assert clean_api_description([{"text": raw}]) == expected
    else:
        assert clean_abstract(raw) == expected


def test_text_audit_reports_only_the_recognized_broken_xrefs(tmp_path, monkeypatch, capsys):
    import audit_text_quality as audit

    monkeypatch.setattr(audit, "REPO", tmp_path)
    monkeypatch.setattr(sys, "argv", ["audit-text", str(tmp_path), "--list"])
    records = {
        "swissprot": "{swissprot:D4GXU1]",
        "interpro": "{interpro:IPR028204]",
        "ec": "{ec:3.2.1.-]",
    }
    for name, marker in records.items():
        (tmp_path / f"{name}.yaml").write_text(f"identifier: Test:{name}\ndefinition: See {marker}.\n")
    clean = tmp_path / "chemical.yaml"
    clean.write_text("identifier: Test:clean\ndefinition: Keep [(2~{S}), [ec:3.2.1.-] and {ec:bad].\n")

    assert audit.main() == 1
    report = capsys.readouterr().out
    for name in records:
        assert f"{name}.yaml" in report
    assert "chemical.yaml" not in report
    for name in records:
        (tmp_path / f"{name}.yaml").unlink()
    assert audit.main() == 0
