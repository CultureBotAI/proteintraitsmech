"""Each hierarchy path can supply a distinct direct, local parent."""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import seed_uniprot_keywords as seed  # noqa: E402


@pytest.mark.parametrize("reverse", [False, True])
def test_keyword_paths_contribute_all_seeded_immediate_parents(tmp_path, monkeypatch, reverse):
    raw = tmp_path / "keywlist.txt"
    paths = [
        "HI   Ligand: Unseeded; Example.",
        "HI   Ligand: Root; First; Example.",
        "HI   Ligand: Second; Example.",
        "HI   Ligand: First; Example.",
        "HI   Other: Root; Example.",
    ]
    if reverse:
        paths.reverse()
    raw.write_text(
        "ID   Root.\nAC   KW-0001\nCA   Ligand.\n//\n"
        "ID   First.\nAC   KW-0002\nCA   Ligand.\n//\n"
        "ID   Second.\nAC   KW-0003\nCA   Ligand.\n//\n"
        "ID   Unseeded.\nAC   KW-0004\nCA   Other.\n//\n"
        "ID   Example.\nAC   KW-0005\nCA   Ligand.\n" + "\n".join(paths) + "\n//\n"
    )
    monkeypatch.setattr(seed, "RAW", raw)
    monkeypatch.setattr(seed, "TRAITS", tmp_path)
    monkeypatch.setattr(sys, "argv", ["seed", "--apply"])
    assert seed.main() == 0
    child, = tmp_path.rglob("example-kw-0005.yaml")
    assert yaml.safe_load(child.read_text()).get("parent_traits") == [
        "UniProtKB-KW:KW-0002", "UniProtKB-KW:KW-0003",
    ]
