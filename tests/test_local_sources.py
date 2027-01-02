"""Local source paths must be supplied by the caller."""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def _recipe(tmp_path, recipe, *args):
    return subprocess.run(
        [
            "just", "--no-dotenv", "--justfile", str(REPO / "justfile"),
            "--working-directory", str(tmp_path), recipe, *args,
        ],
        capture_output=True,
        text=True,
    )


def test_trait_catalog_is_explicit(tmp_path, monkeypatch):
    monkeypatch.delenv("TRAITONTOMAP_CATALOG", raising=False)
    monkeypatch.delenv("TRAIT_ONTO_MAP", raising=False)
    missing = _recipe(tmp_path, "fetch-traitontomap")
    assert missing.returncode != 0
    assert "TRAITONTOMAP_CATALOG" in missing.stderr
    assert "trait_catalog.tsv" in missing.stderr
    assert not (tmp_path / "data").exists()

    catalog = tmp_path / "sample catalog.tsv"
    catalog.write_bytes(b"id\tlabel\n1\tfixture\n")
    monkeypatch.setenv("TRAITONTOMAP_CATALOG", str(catalog))
    result = _recipe(tmp_path, "fetch-traitontomap")
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "data/raw/traitontomap/trait_catalog.tsv").read_bytes() == catalog.read_bytes()


def test_seed_cofactor_checks_the_root_before_the_first_seeder(tmp_path, monkeypatch):
    monkeypatch.delenv("MICROGROWAGENTS_ROOT", raising=False)
    result = _recipe(tmp_path, "seed-cofactor")
    assert result.returncode != 0
    assert "MICROGROWAGENTS_ROOT" in result.stderr
    assert "seed_chebi_cofactor.py" not in result.stderr


def test_alignment_requires_a_root_and_prefers_the_flag(tmp_path, monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(REPO / "scripts"))
    align = importlib.import_module("seed_cofactor_alignment")
    monkeypatch.delenv("MICROGROWAGENTS_ROOT", raising=False)
    monkeypatch.setattr(sys, "argv", ["seed_cofactor_alignment.py"])
    monkeypatch.setattr(align, "load_names", lambda: pytest.fail("read ChEBI before checking root"))
    with pytest.raises(SystemExit) as exc:
        align.main()
    assert exc.value.code == 2
    error = capsys.readouterr().err
    assert "MICROGROWAGENTS_ROOT" in error and "--mg-root" in error
    assert "data/references" in error

    root = tmp_path / "local checkout"
    refs = root / "data/references"
    refs.mkdir(parents=True)
    (refs / "cofactors_complete.tsv").write_text("chebi_id\nCHEBI:9999999\n")
    monkeypatch.setattr(align, "load_names", lambda: ({}, {}))
    monkeypatch.setattr(align, "our_chebi_ids", dict)
    monkeypatch.setattr(align, "OUT_DIR", tmp_path / "traits")
    monkeypatch.setenv("MICROGROWAGENTS_ROOT", str(root))
    assert align.main() == 0
    assert "MG=1 curated" in capsys.readouterr().out

    monkeypatch.setenv("MICROGROWAGENTS_ROOT", str(tmp_path / "unused"))
    monkeypatch.setattr(sys, "argv", ["seed_cofactor_alignment.py", "--mg-root", str(root)])
    assert align.main() == 0
    assert "MG=1 curated" in capsys.readouterr().out


@pytest.mark.parametrize("source", ["argument", "environment", "sibling"])
def test_trait_catalog_checkout(tmp_path, monkeypatch, source):
    monkeypatch.delenv("TRAITONTOMAP_CATALOG", raising=False)
    monkeypatch.delenv("TRAIT_ONTO_MAP", raising=False)
    work = tmp_path / "Mechs/ProteinTraitsMech"
    work.mkdir(parents=True)
    root = tmp_path / ("ENIGMA/trait-onto-map" if source == "sibling" else "source (local)")
    catalog = root / "data/catalog/trait_catalog.tsv"
    catalog.parent.mkdir(parents=True)
    catalog.write_bytes(b"id\tlabel\n1\tfixture\n")
    if source == "environment":
        monkeypatch.setenv("TRAIT_ONTO_MAP", str(root))
    args = [str(root)] if source == "argument" else []
    result = _recipe(work, "fetch-traitontomap", *args)
    assert result.returncode == 0, result.stderr
    assert (work / "data/raw/traitontomap/trait_catalog.tsv").read_bytes() == catalog.read_bytes()
