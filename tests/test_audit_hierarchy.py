"""The parent_traits integrity gate, and the PRINTS repair it exists to verify.

Both halves are tested against records written under ``tmp_path``: the audit's own
regression (233 cyclic PRINTS pairs) is history now, so a test that read the real corpus
would pass for as long as the corpus stays clean and prove nothing about the detector.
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


A = _load("audit_hierarchy")
R = _load("repair_prints_sibling_parents")


def _record(directory: Path, identifier: str, *, parents: tuple[str, ...] = (),
            category: str = "SEQ_FAMILY", indent: str = "  ") -> Path:
    body = [
        f"identifier: {identifier}",
        f'label: "{identifier} label"',
        "definition: >-",
        f"  Definition for {identifier}.",
        "trait_axis: SEQUENCE",
        f"trait_category: {category}",
        "term_kind: CLASS",
        "mapping_status: SEEDED",
    ]
    if parents:
        body.append("parent_traits:")
        body.extend(f"{indent}- {p}" for p in parents)
    body.append("license: CC0-1.0")
    path = directory / f"{identifier.replace(':', '-').lower()}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path


def _corpus(tmp_path: Path, monkeypatch) -> Path:
    root = tmp_path / "data" / "traits" / "sequence" / "family" / "prints"
    root.mkdir(parents=True)
    monkeypatch.setattr(A, "TRAITS", tmp_path / "data" / "traits")
    monkeypatch.setattr(A, "REPO_ROOT", tmp_path)
    return root


def test_mutual_parents_are_a_cycle(tmp_path, monkeypatch):
    """The exact shape that outlived the seeder fix: A parents B, B parents A."""
    root = _corpus(tmp_path, monkeypatch)
    _record(root, "PRINTS:PR00081", parents=("PRINTS:PR00080",))
    _record(root, "PRINTS:PR00080", parents=("PRINTS:PR00081",))

    parents = {r[0]: r[3] for r in A.load_corpus(1)}
    cycles = A.find_cycles(parents)

    assert [sorted(c) for c in cycles] == [["PRINTS:PR00080", "PRINTS:PR00081"]]


def test_self_parent_is_a_cycle(tmp_path, monkeypatch):
    root = _corpus(tmp_path, monkeypatch)
    _record(root, "PRINTS:PR00001", parents=("PRINTS:PR00001",))

    cycles = A.find_cycles({r[0]: r[3] for r in A.load_corpus(1)})

    assert cycles == [["PRINTS:PR00001"]]


def test_longer_cycle_is_found(tmp_path, monkeypatch):
    """Three-step cycles are not what PRINTS produced, so the detector must not be
    tuned to pairs: Tarjan reports the whole component."""
    root = _corpus(tmp_path, monkeypatch)
    _record(root, "PRINTS:PR00001", parents=("PRINTS:PR00002",))
    _record(root, "PRINTS:PR00002", parents=("PRINTS:PR00003",))
    _record(root, "PRINTS:PR00003", parents=("PRINTS:PR00001",))

    cycles = A.find_cycles({r[0]: r[3] for r in A.load_corpus(1)})

    assert [sorted(c) for c in cycles] == [["PRINTS:PR00001", "PRINTS:PR00002",
                                           "PRINTS:PR00003"]]


def test_a_clean_chain_is_not_a_cycle(tmp_path, monkeypatch):
    root = _corpus(tmp_path, monkeypatch)
    _record(root, "PRINTS:PR00001", parents=("PRINTS:PR00002",))
    _record(root, "PRINTS:PR00002")

    assert A.find_cycles({r[0]: r[3] for r in A.load_corpus(1)}) == []


def test_diamond_is_not_a_cycle(tmp_path, monkeypatch):
    """Two parents reaching one grandparent share a node without forming a component."""
    root = _corpus(tmp_path, monkeypatch)
    _record(root, "PRINTS:PR00001", parents=("PRINTS:PR00002", "PRINTS:PR00003"))
    _record(root, "PRINTS:PR00002", parents=("PRINTS:PR00004",))
    _record(root, "PRINTS:PR00003", parents=("PRINTS:PR00004",))
    _record(root, "PRINTS:PR00004")

    assert A.find_cycles({r[0]: r[3] for r in A.load_corpus(1)}) == []


def test_both_indent_styles_are_read(tmp_path, monkeypatch):
    """`  - X` and `- X` both occur in the corpus; a parser that saw one would under-read
    the graph and silently clear whatever it could not see."""
    root = _corpus(tmp_path, monkeypatch)
    _record(root, "PRINTS:PR00001", parents=("PRINTS:PR00002",), indent="  ")
    _record(root, "PRINTS:PR00002", parents=("PRINTS:PR00001",), indent="")

    parents = {r[0]: r[3] for r in A.load_corpus(1)}

    assert parents["PRINTS:PR00001"] == ("PRINTS:PR00002",)
    assert parents["PRINTS:PR00002"] == ("PRINTS:PR00001",)
    assert len(A.find_cycles(parents)) == 1


def test_external_parent_is_not_dangling_but_a_missing_minted_one_is(tmp_path, monkeypatch):
    """The prefix restriction is the whole point of the dangling check.

    `PATO:0001234` is an external ontology term this corpus deliberately does not seed, so
    it must not be reported. `PRINTS:PR09999` is in a prefix the corpus DOES mint records
    with, so a parent naming it resolves to nothing here -- the CPX-1711 -> GO:0097344
    shape -- and must be.
    """
    root = _corpus(tmp_path, monkeypatch)
    _record(root, "PRINTS:PR00001", parents=("PATO:0001234", "PRINTS:PR09999"))
    _record(root, "PRINTS:PR00002")

    records = A.load_corpus(1)
    parents = {r[0]: r[3] for r in records}
    own = {i.split(":", 1)[0] for i in parents}
    dangling = [(i, k) for i, kids in parents.items() for k in kids
                if k.split(":", 1)[0] in own and k not in parents]

    assert dangling == [("PRINTS:PR00001", "PRINTS:PR09999")]


def test_main_fails_on_a_cycle_and_passes_once_repaired(tmp_path, monkeypatch, capsys):
    """End to end: the gate is red, the repair runs, the gate is green."""
    root = _corpus(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "TRAITS", tmp_path / "data" / "traits")
    monkeypatch.setattr(R, "ROOT", tmp_path)
    a = _record(root, "PRINTS:PR00081", parents=("PRINTS:PR00080",))
    _record(root, "PRINTS:PR00080", parents=("PRINTS:PR00081",))
    monkeypatch.setattr(sys, "argv", ["audit_hierarchy.py", "--workers", "1"])

    assert A.main() == 1
    assert "CYCLE" in capsys.readouterr().out

    for path, _identifier, _parents in R.candidates():
        path.write_text(R.strip_parent_block(path.read_text(encoding="utf-8")),
                        encoding="utf-8")

    assert A.main() == 0
    assert "parent_traits" not in a.read_text(encoding="utf-8")


def test_strip_parent_block_touches_nothing_else(tmp_path):
    """The repair is a splice, not a rewrite: every other byte survives."""
    record = _record(tmp_path, "PRINTS:PR00081", parents=("PRINTS:PR00080",))
    before = record.read_text(encoding="utf-8")

    after = R.strip_parent_block(before)

    assert "parent_traits" not in after
    assert "PRINTS:PR00080" not in after
    expected = [ln for ln in before.splitlines()
                if ln not in ("parent_traits:", "  - PRINTS:PR00080")]
    assert after.splitlines() == expected


def test_strip_parent_block_is_idempotent(tmp_path):
    record = _record(tmp_path, "PRINTS:PR00080")
    text = record.read_text(encoding="utf-8")

    assert R.strip_parent_block(text) == text


def test_repair_skips_a_parent_from_another_source(tmp_path, monkeypatch, capsys):
    """Only the manufactured PRINTS->PRINTS edges are this script's to remove. A parent
    in another prefix came from somewhere else and is reported, not deleted."""
    root = _corpus(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "TRAITS", tmp_path / "data" / "traits")
    monkeypatch.setattr(R, "ROOT", tmp_path)
    keep = _record(root, "PRINTS:PR00001", parents=("InterPro:IPR000001",))
    monkeypatch.setattr(sys, "argv", ["repair_prints_sibling_parents.py", "--apply"])

    assert R.main() == 0

    assert "InterPro:IPR000001" in keep.read_text(encoding="utf-8")
    assert "SKIP PRINTS:PR00001" in capsys.readouterr().out


def test_repair_ignores_records_from_other_sources(tmp_path, monkeypatch):
    root = _corpus(tmp_path, monkeypatch)
    monkeypatch.setattr(R, "TRAITS", tmp_path / "data" / "traits")
    monkeypatch.setattr(R, "ROOT", tmp_path)
    other = _record(root, "Pfam:PF00001", parents=("Pfam:CL0001",))
    monkeypatch.setattr(sys, "argv", ["repair_prints_sibling_parents.py", "--apply"])

    assert R.main() == 0

    assert "Pfam:CL0001" in other.read_text(encoding="utf-8")
