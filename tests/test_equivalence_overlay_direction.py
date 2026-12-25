"""An asymmetric overlay predicate must not survive mirroring unchanged.

`load_equivalence` presents every overlay row from both ends so each record lists its own
equivalences. For `close_match` -- declared `symmetric: true` in biolink-model -- that is
free. For `narrow_match`/`broad_match` it is not: biolink-model describes `narrow match` as
"terms ... that have a narrower, more specific meaning. Narrower terms are typically shown
as children", maps it exactly to `skos:narrowMatch`, and gives it `inverse: broad match`.
So the OBJECT is the narrower term, and copying the predicate into the reverse direction
published both "B is narrower than A" and "A is narrower than B" for one pair. `browse.js`
renders the stored predicate verbatim, so one of the two record pages was always wrong.
"""

from __future__ import annotations

import importlib.util
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def _load():
    spec = importlib.util.spec_from_file_location(
        "build_docs_index", REPO / "scripts" / "build_docs_index.py")
    assert spec is not None
    assert isinstance(spec.loader, SourceFileLoader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


B = _load()


def _overlay(tmp_path: Path, monkeypatch, rows: list[tuple[str, str, str]]):
    eq = tmp_path / "data" / "equivalence"
    eq.mkdir(parents=True)
    body = ["subject\tpredicate\tobject\trelation_source"]
    body += [f"{s}\t{p}\t{o}\tunit-test" for s, p, o in rows]
    (eq / "unit.tsv").write_text("\n".join(body) + "\n", encoding="utf-8")
    monkeypatch.setattr(B, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(B, "EQUIV", {})
    B.load_equivalence()
    return B.EQUIV


def test_narrow_match_is_mirrored_as_broad_match(tmp_path, monkeypatch):
    equiv = _overlay(tmp_path, monkeypatch, [("A:1", "biolink:narrow_match", "B:2")])

    assert equiv["A:1"] == [["B:2", "biolink:narrow_match", "unit-test"]]
    assert equiv["B:2"] == [["A:1", "biolink:broad_match", "unit-test"]]


def test_broad_match_is_mirrored_as_narrow_match(tmp_path, monkeypatch):
    """The direction the builders now emit for containment."""
    equiv = _overlay(tmp_path, monkeypatch, [("SPECIFIC:1", "biolink:broad_match", "GENERAL:2")])

    assert equiv["SPECIFIC:1"] == [["GENERAL:2", "biolink:broad_match", "unit-test"]]
    assert equiv["GENERAL:2"] == [["SPECIFIC:1", "biolink:narrow_match", "unit-test"]]


@pytest.mark.parametrize("predicate", ["biolink:close_match", "biolink:overlaps",
                                       "biolink:related_to", "biolink:exact_match"])
def test_symmetric_predicates_are_mirrored_unchanged(tmp_path, monkeypatch, predicate):
    equiv = _overlay(tmp_path, monkeypatch, [("A:1", predicate, "B:2")])

    assert equiv["A:1"] == [["B:2", predicate, "unit-test"]]
    assert equiv["B:2"] == [["A:1", predicate, "unit-test"]]


@pytest.mark.parametrize("predicate,inverse", [
    ("biolink:part_of", "biolink:has_part"),
    ("biolink:member_of", "biolink:has_member"),
    ("biolink:subclass_of", "biolink:superclass_of"),
])
def test_other_asymmetric_predicates_are_inverted_too(tmp_path, monkeypatch, predicate, inverse):
    """The overlays carry only match predicates today, but the loader reads whatever is in
    data/equivalence/*.tsv, and the typed trait_relations vocabulary uses these."""
    equiv = _overlay(tmp_path, monkeypatch, [("A:1", predicate, "B:2")])

    assert equiv["B:2"] == [["A:1", inverse, "unit-test"]]


def test_inverse_table_is_an_involution():
    """Every entry's inverse must itself invert back, or mirroring twice would drift."""
    for predicate, inverse in B._INVERSE_PREDICATE.items():
        assert B._INVERSE_PREDICATE[inverse] == predicate


def test_committed_overlays_carry_no_bare_narrow_match():
    """The two builders now emit `broad_match` with the specific term as subject. A
    `narrow_match` row in the committed overlays means one of them regressed, or a file
    was hand-edited back."""
    rows = []
    for path in sorted((REPO / "data" / "equivalence").glob("*.tsv")):
        for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
            if i == 0 or "\t" not in line:
                continue
            if line.split("\t")[1:2] == ["biolink:narrow_match"]:
                rows.append(f"{path.name}: {line}")

    assert rows == []
