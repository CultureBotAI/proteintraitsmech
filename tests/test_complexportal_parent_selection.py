"""`complex_parent` must ask GO's aspect and ancestry, not the label's spelling.

The rule it replaced took the first GO term whose NAME contained "complex", which gave 67
complexes a process or function as their `rdfs:subClassOf` parent and sent 338 to the
generic root while a specific class sat in their own annotations. Each test below is one
of the shapes that produced.
"""

from __future__ import annotations

import importlib.util
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    assert spec is not None
    assert isinstance(spec.loader, SourceFileLoader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


S = _load("seed_complexportal")
R = _load("repair_complexportal_complex_parents")

CC = "cellular_component"
BP = "biological_process"
MF = "molecular_function"

# A miniature GO: the real shape of the cases that broke, with the aspect and the is_a
# chain that `complex_parent` now consults.
INDEX = {
    "GO:0032991": (CC, ()),                                  # protein-containing complex
    "GO:1902494": (CC, ("GO:0032991",)),                     # catalytic complex
    "GO:1904949": (CC, ("GO:1902494",)),                     # ATPase complex
    "GO:0005680": (CC, ("GO:1902494",)),                     # anaphase-promoting complex
    "GO:0120259": (CC, ("GO:0032991",)),                     # 7SK snRNP
    "GO:0005763": (CC, ("GO:0032991",)),                     # mito small ribosomal subunit
    "GO:0000795": (CC, ("GO:0098687",)),                     # synaptonemal complex
    "GO:0098687": (CC, ()),                                  # chromosomal region
    "GO:0031145": (BP, ()),   # anaphase-promoting complex-dependent catabolic process
    "GO:0051123": (BP, ()),   # RNA polymerase II preinitiation complex assembly
    "GO:0106140": (MF, ()),   # P-TEFb complex binding
}


def test_a_process_whose_name_contains_complex_is_not_a_parent():
    """"Anaphase-promoting complex" `is_a` *anaphase-promoting complex-dependent
    catabolic process* was the single clearest instance of the old bug."""
    gos = [("GO:0031145", "anaphase-promoting complex-dependent catabolic process"),
           ("GO:0005680", "anaphase-promoting complex")]

    assert S.complex_parent(gos, INDEX) == "GO:0005680"


def test_a_molecular_function_whose_name_contains_complex_is_not_a_parent():
    gos = [("GO:0106140", "P-TEFb complex binding"), ("GO:0120259", "7SK snRNP")]

    assert S.complex_parent(gos, INDEX) == "GO:0120259"


def test_a_complex_class_without_the_word_complex_is_still_chosen():
    """The 338 root fallbacks: the right class simply does not say "complex"."""
    gos = [("GO:0005763", "mitochondrial small ribosomal subunit")]

    assert S.complex_parent(gos, INDEX) == "GO:0005763"


def test_the_deepest_candidate_wins_not_the_first():
    """Field order is not specificity. ATPase complex is two is_a steps below the root;
    catalytic complex is one. The old rule took whichever came first."""
    deep_last = [("GO:1902494", "catalytic complex"), ("GO:1904949", "ATPase complex")]
    deep_first = list(reversed(deep_last))

    assert S.complex_parent(deep_last, INDEX) == "GO:1904949"
    assert S.complex_parent(deep_first, INDEX) == "GO:1904949"


def test_source_order_breaks_a_tie_so_the_result_is_deterministic():
    a = [("GO:0120259", "7SK snRNP"), ("GO:0005763", "mitochondrial small ribosomal subunit")]

    assert S.complex_parent(a, INDEX) == "GO:0120259"
    assert S.complex_parent(list(reversed(a)), INDEX) == "GO:0005763"


def test_a_cellular_component_outside_the_complex_branch_is_rejected():
    """A synaptonemal complex is a chromosomal region in GO, not a protein-containing
    complex: right aspect, wrong branch. The generic root is weak but type-correct."""
    assert S.complex_parent([("GO:0000795", "synaptonemal complex")], INDEX) == "GO:0032991"


def test_no_candidate_falls_back_to_the_generic_root():
    assert S.complex_parent([], INDEX) == "GO:0032991"
    assert S.complex_parent([("GO:0051123", "preinitiation complex assembly")],
                            INDEX) == "GO:0032991"


def test_the_root_itself_is_never_chosen_as_a_specific_parent():
    """Listing the root among the annotations must not beat a real class."""
    gos = [("GO:0032991", "protein-containing complex"), ("GO:1904949", "ATPase complex")]

    assert S.complex_parent(gos, INDEX) == "GO:1904949"


def test_depth_survives_a_cycle_in_the_index():
    """The index is built from records on disk, and `audit_hierarchy` exists because those
    can contain a cycle. Depth resolution must terminate rather than trust them."""
    looped = {"GO:0032991": (CC, ()), "GO:0000001": (CC, ("GO:0000002",)),
              "GO:0000002": (CC, ("GO:0000001",))}

    assert S.complex_depth("GO:0000001", looped) is None
    assert S.complex_depth("GO:0032991", looped) == 0


def test_repair_keeps_a_correct_parent_that_is_absent_from_xrefs():
    """The 8-xref cap: 68 records' correct parent is not among their own xrefs, so a
    candidate set of xrefs alone would have demoted them to the generic root."""
    assert R.best_parent("GO:1904949", ["GO:0005886", "GO:0006914"], INDEX) == "GO:1904949"


def test_repair_prefers_a_deeper_xref_over_a_shallow_current_parent():
    assert R.best_parent("GO:1902494", ["GO:1904949"], INDEX) == "GO:1904949"


def test_repair_replaces_a_parent_absent_from_the_corpus():
    """CPX-1711 named GO:0097344, obsolete in GO and absent here -- the one dangling
    parent in 248,517 edges."""
    assert R.best_parent("GO:0097344", [], INDEX) == "GO:0032991"


def test_repair_rejects_a_process_parent_even_with_no_replacement():
    assert R.best_parent("GO:0031145", [], INDEX) == "GO:0032991"


def test_go_index_reads_the_real_corpus():
    """The seeder's structure source is committed data, so this is a real dependency and
    a silent empty index would make every complex generic."""
    index = S.go_complex_index()

    assert index.get("GO:0032991", ("", ()))[0] == CC
    assert sum(1 for aspect, _ in index.values() if aspect == CC) > 3000
    assert S.complex_depth("GO:1902494", index) == 1
