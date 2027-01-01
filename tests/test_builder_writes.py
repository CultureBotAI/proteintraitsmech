"""Exercise the five remaining graph writers after their early exits (#144).

Only source files and indexes are fixtures. Run the actual joins, graph builders,
section splices and CLI writes. MetalPDB has its own test_builder_construction.py.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_biolip_causal_graphs as biolip  # noqa: E402
import build_ec_causal_graphs as ec  # noqa: E402
import build_mcsa_causal_graphs as mcsa  # noqa: E402
import build_rhea_causal_graphs as rhea  # noqa: E402
import build_rhea_mcsa_residue_graphs as joined  # noqa: E402
import rhea_rdf  # noqa: E402


def _reactions():
    """Two distinct matches so the join can visit a bad record before the good one."""
    data = rhea_rdf.Rhea()
    for i in (1, 2):
        rid = f"90000{i}"
        left, right = rid + "_L", rid + "_R"
        child = f"91000{i}"
        data.reactions[rid] = {
            "sides": [left, right], "ec": [f"9.9.9.{i}"], "directional": [child],
            "equation": "Left = Right", "pmids": [], "go": [], "balanced": False, "transport": False,
        }
        data.directional[child] = {"accession": f"RHEA:{child}", "substrates": left,
                                   "products": right, "equation": "Left => Right"}
        for side, name, suffix in [(left, "Left", 1), (right, "Right", 2)]:
            data.sides[side] = {side: "1"}
            data.participants[side] = {"compound": side}
            curie = f"CHEBI:990{i}{suffix}"
            data.compounds[side] = {"accession": curie, "chebi": curie, "name": name}
    return data


def _mcsa_inputs(root, mod, monkeypatch):
    entries = []
    for i in (1, 2):
        entries.append({
            "mcsa_id": i, "all_ecs": [f"9.9.9.{i}"],
            "residues": [{"residue_chains": [{"is_reference": True, "code": "Ala", "auth_resid": 7}]}],
            "reaction": {
                "mechanisms": [{"mechanism_id": 1, "mechanism_text": "Fixture step Ala7."}],
                "compounds": [
                    {"name": "Left", "type": "reactant", "chebi_id": f"990{i}1"},
                    {"name": "Right", "type": "product", "chebi_id": f"990{i}2"},
                ],
            },
        })
    cache = root / "entries.jsonl"
    cache.write_text("".join(json.dumps(e) + "\n" for e in entries))
    if mod is mcsa:
        monkeypatch.setattr(mcsa, "CACHE", cache)
        monkeypatch.setattr(mcsa, "kb_cath", set)
    else:
        sites = root / "sites"
        sites.mkdir()
        monkeypatch.setattr(joined, "MCSA_RAW", cache)
        monkeypatch.setattr(joined, "MCSA_DIR", sites)
        for i in (1, 2):
            (sites / f"{i}.yaml").write_text(
                f"identifier: MCSA:{i}\nlabel: Site {i}\ncausal_graphs:\n"
                "- graph_id: catalysis\n  nodes:\n"
                "  - {node_id: ala7, node_type: RESIDUE, label: Example, description: Fixture role.}\n"
            )


def _biolip_inputs(root, monkeypatch):
    row = [""] * 21
    row[0], row[1], row[4] = "0xyz", "A", "XYZ"
    row[7], row[8], row[20] = "A7 C8", "A1 C2", "AA"  # Only A7 agrees.
    table = root / "index.tsv"
    table.write_text("\t".join(row) + "\n")
    monkeypatch.setattr(biolip, "BIOLIP", table)
    monkeypatch.setattr(biolip, "ligand_table", dict)
    monkeypatch.setattr(biolip, "chebi_by_inchikey", dict)


CHEMISTRY = {("activity", "RO:0002233", "sub1"), ("activity", "RO:0002234", "prd1")}
CASES = {
    ec: ("EC:9.9.9.2", "reaction_chemistry", CHEMISTRY),
    rhea: ("RHEA:900002", "reaction_chemistry", CHEMISTRY),
    biolip: ("proteintraitsmech:BIOLIP_2", "ligand_binding", {
        ("resA7", "RO:0002436", "ligand"), ("resA7", "BFO:0000050", "site"),
    }),
    mcsa: ("MCSA:2", "catalysis", {
        ("ala7", "RO:0002436", "step1"), ("ala7", "BFO:0000050", "active_site"),
        ("active_site", "RO:0002327", "activity"), ("activity", "RO:0002233", "reactant0"),
        ("activity", "RO:0002234", "product0"),
    }),
    joined: ("RHEA:900002", "catalytic_residues_mcsa2", {
        ("activity", "skos:closeMatch", "mcsa"), ("ala7", "RO:0002500", "activity"),
    }),
}


@pytest.fixture(params=list(CASES), ids=["ec", "rhea", "biolip", "mcsa", "rhea-mcsa"])
def builder(request, tmp_path, monkeypatch, capsys):
    mod = request.param
    ident, _, _ = CASES[mod]
    root = tmp_path / "records"
    root.mkdir()
    directory = {mcsa: "MCSA_DIR", joined: "RHEA_DIR"}.get(mod, "ROOT")
    monkeypatch.setattr(mod, directory, root)
    if mod in (ec, rhea, joined):
        monkeypatch.setattr(rhea_rdf, "load", _reactions)
    if mod in (ec, rhea):
        monkeypatch.setattr(mod, "kb_identifiers", lambda: {"RHEA:900002"})
        monkeypatch.setattr(mod, "go_labels", dict)
        monkeypatch.setattr(mod, "enzyme_entries", lambda: {"9.9.9.2": {"name": "Example", "dr": [], "ca": ""}})
    if mod is ec:
        monkeypatch.setattr(ec, "ec2go_lines", dict)
    if mod in (mcsa, joined):
        _mcsa_inputs(tmp_path, mod, monkeypatch)
    axis, category = {
        biolip: ("STRUCTURE", "STRUCT_BINDING_SITE"),
        mcsa: ("STRUCTURE", "STRUCT_ACTIVE_SITE"),
    }.get(mod, ("FUNCTION", "FUNC_ENZYMATIC_ACTIVITY"))
    text = (f"identifier: {ident}\nlabel: Example\ndefinition: A fixture.\ndefinition_source: Test\n"
            f"trait_axis: {axis}\ntrait_category: {category}\nterm_kind: CLASS\nmapping_status: SEEDED\n")
    if mod is biolip:
        _biolip_inputs(tmp_path, monkeypatch)
        text += "xrefs:\n  - pdb.ligand:XYZ\ncanonical_examples:\n  - note: PDB 0xyz chain A\n"
    path = root / "good.yaml"
    path.write_text(text + "license: CC0\n")

    def run(*args):
        monkeypatch.setattr(sys, "argv", [mod.__file__, *args])
        assert mod.main() == 0
        return capsys.readouterr().err

    return mod, path, run


def _count(summary, name):
    match = re.search(rf"^ +{re.escape(name)} +(\d+)$", summary, re.M)
    return int(match[1]) if match else 0


@pytest.mark.parametrize("with_bad_neighbor", [False, True])
def test_build_preview_apply_and_repeat(builder, with_bad_neighbor):
    mod, path, run = builder
    ident, graph_id, expected = CASES[mod]
    before = path.read_bytes()
    if with_bad_neighbor:
        bad = path.with_name("bad.yaml")
        malformed = f"identifier: {ident[:-1]}1\ncausal_graphs: [unclosed\n".encode()
        bad.write_bytes(malformed)
    preview = run()
    assert _count(preview, "written") == 1, preview
    assert path.read_bytes() == before
    summary = run("--apply")
    assert _count(summary, "written") == 1, summary
    if with_bad_neighbor:
        assert f"WARN unreadable {bad}" in summary
        assert _count(summary, "skipped: record could not be read") == 1
        assert bad.read_bytes() == malformed
    installed = path.read_bytes()
    doc = yaml.safe_load(installed)
    graph, = doc["causal_graphs"]
    event, = doc["curation_history"]
    assert graph["graph_id"] == graph_id and graph_id in event["action"]
    assert event["curator"] == "edison-causal-graphs"
    assert doc["mapping_status"] == ("SEEDED" if mod is joined else "REVIEWED")
    nodes = {n["node_id"]: n for n in graph["nodes"]}
    assert len(nodes) == len(graph["nodes"])
    host = {biolip: "site", mcsa: "active_site"}.get(mod, "activity")
    assert nodes[host]["grounding"] == ident
    if mod in (ec, rhea):
        assert nodes["sub1"]["grounding"] == "CHEBI:99021"
        assert nodes["prd1"]["grounding"] == "CHEBI:99022"
    if mod is biolip:
        assert nodes["ligand"]["grounding"] == "pdb.ligand:XYZ"
    assert set(nodes) == {nid for start, _, end in expected for nid in (start, end)}
    assert len(graph["edges"]) == len(expected)
    assert {(e["subject"], e["predicate_id"], e["object"]) for e in graph["edges"]} == expected
    for edge in graph["edges"]:
        evidence, = edge["evidence"]
        assert evidence["reference"] and evidence["snippet"]
        if mod in (ec, rhea):
            assert (evidence["reference"], evidence["snippet"]) == ("RHEA:910002", "Left => Right")
    if mod is joined:
        assert nodes["mcsa"]["grounding"] == "MCSA:2"
        assert _count(summary, "residue edges") == 1
    else:
        assert _count(summary, "nodes") == len(nodes)
        assert _count(summary, "edges") == len(expected)
    assert _count(run("--apply"), "written") == 0
    assert path.read_bytes() == installed


@pytest.mark.parametrize(("key", "section"), [("causal_graphs", "graph"), ("curation_history", "history")])
def test_refused_splice_leaves_record_and_counts_unchanged(builder, key, section):
    _, path, run = builder
    before = path.read_bytes() + f"{key}: []\n".encode()
    path.write_bytes(before)
    summary = run("--apply")
    assert f"could not splice the {section}" in summary
    assert path.read_bytes() == before
    for counter in ("written", "nodes", "edges", "residue edges"):
        assert _count(summary, counter) == 0, summary
