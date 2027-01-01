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


@pytest.mark.parametrize("paths, expected", [
    pytest.param({"Child": ["Left", "Right"]}, {"Child": ["Left", "Right"]}, id="two-roots"),
    pytest.param(
        {"One": ["Left", "Shared"], "Two": ["Right", "Shared"]},
        {"One": ["Left", "Shared"], "Two": ["Right", "Shared"]},
        id="shared-and-distinct",
    ),
    pytest.param(
        {"Middle": ["Left", "Right"],
         "Child": ["Left; Middle", "Right; Middle", "Right"]},
        {"Middle": ["Left", "Right"], "Child": ["Middle", "Right"]},
        id="direct-and-indirect",
    ),
])
@pytest.mark.parametrize("reverse", [False, True])
def test_local_keyword_ancestry(tmp_path, monkeypatch, paths, expected, reverse):
    # Resolve emitted IDs to labels so a missing target cannot pass as a valid edge.
    names = sorted(set(paths).union(*expected.values()))
    raw = tmp_path / "keywlist.txt"
    blocks = []
    for number, name in enumerate(names, start=9000):
        chains = paths.get(name, [])
        hierarchy = "".join(f"HI   Ligand: {p}; {name}.\n" for p in (reversed(chains) if reverse else chains))
        blocks.append(f"ID   {name}.\nAC   KW-{number:04d}\nCA   Ligand.\n{hierarchy}//\n")
    raw.write_text("".join(blocks))
    monkeypatch.setattr(seed, "RAW", raw)
    monkeypatch.setattr(seed, "TRAITS", tmp_path)
    monkeypatch.setattr(sys, "argv", ["seed", "--apply"])
    assert seed.main() == 0

    records = [yaml.safe_load(p.read_text()) for p in tmp_path.rglob("*.yaml")]
    labels = {record["identifier"]: record["label"] for record in records}
    assert {r["label"]: [labels[p] for p in r["parent_traits"]]
            for r in records if "parent_traits" in r} == expected
