"""Check the cofactor hierarchy with small, invented flat files."""

import gzip
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import seed_chebi_cofactor as seed  # noqa: E402


@pytest.fixture
def generate(tmp_path, monkeypatch):
    monkeypatch.setattr(seed, "CMP", tmp_path / "compounds.tsv.gz")
    monkeypatch.setattr(seed, "REL", tmp_path / "relation.tsv.gz")
    monkeypatch.setattr(seed, "OUT_DIR", tmp_path / "out")
    monkeypatch.setattr(seed, "COFACTOR_ROOT", "100")
    monkeypatch.setattr(sys, "argv", ["seed", "--apply"])

    def run(edges):
        ids = {node for _, child, parent in edges for node in (child, parent)}
        with gzip.open(seed.CMP, "wt") as stream:
            stream.write("id\tname\tascii_name\tdefinition\n")
            for node in sorted(ids):
                stream.write(f"{node}\tExample {node}\t\t\n")
        with gzip.open(seed.REL, "wt") as stream:
            stream.write("id\trelation_type_id\tinit_id\tfinal_id\n")
            for number, (kind, child, parent) in enumerate(edges):
                stream.write(f"{number}\t{kind}\t{child}\t{parent}\n")
        assert seed.main() == 0
        records = [yaml.safe_load(path.read_text()) for path in seed.OUT_DIR.glob("*.yaml")]
        return {doc["identifier"]: doc.get("parent_traits", []) for doc in records}

    return run


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("ancestor", ["101", "900001"])
def test_keep_each_asserted_role_regardless_of_order_or_id_length(generate, reverse, ancestor):
    edges = [(5, "200", "100"), (5, ancestor, "100"), (5, "201", ancestor),
             (4, "300", "200"), (4, "300", "200"), (4, "300", "201"), (4, "300", "999")]
    graph = generate(edges[::-1] if reverse else edges)
    assert graph[seed.rid("300")] == [seed.rid("200"), seed.rid("201")]


@pytest.mark.parametrize("reverse", [False, True])
def test_filter_role_parents_after_collecting_all_edges(generate, reverse):
    edges = [(5, "200", "100"), (5, "201", "100"),
             (5, "300", "100"), (5, "300", "999"),
             (5, "400", "200"), (5, "400", "200"), (5, "400", "201")]
    graph = generate(edges[::-1] if reverse else edges)
    assert graph[seed.rid("300")] == [seed.rid("100")]
    assert graph[seed.rid("400")] == [seed.rid("200"), seed.rid("201")]
    assert seed.rid("999") not in graph
    assert graph[seed.rid("100")] == []
