from __future__ import annotations

import importlib.util
import sys
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "audit_causal_graphs.py"
sys.path.insert(0, str(SCRIPT.parent))


def _load():
    spec = importlib.util.spec_from_file_location("audit_causal_graphs", SCRIPT)
    assert spec is not None
    assert isinstance(spec.loader, SourceFileLoader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


A = _load()
VALID_TYPES = {"LIGAND", "MOLECULAR_FUNCTION", "PROTEIN", "RESIDUE", "STATE"}


def _edge(subject: str, object_: str) -> dict:
    return {
        "subject": subject,
        "predicate": "causally upstream of",
        "predicate_id": "RO:0002411",
        "object": object_,
        "evidence": [{"reference": "PMID:1", "snippet": "evidence"}],
    }


def _audit(nodes: list[dict], edges: list[dict]):
    errors: list[str] = []
    warns: list[A.AuditWarning] = []
    stats = {"records": 0, "graphs": 0, "nodes": 0, "edges": 0, "grounded": 0, "snippet_edges": 0}
    A.audit_record(
        {
            "causal_graphs": [
                {
                    "graph_id": "resistance",
                    "nodes": nodes,
                    "edges": edges,
                },
            ],
        },
        "record.yaml",
        VALID_TYPES,
        errors,
        warns,
        stats,
    )
    return errors, warns


def test_described_local_state_nodes_do_not_warn_about_grounding() -> None:
    errors, warns = _audit(
        [
            {
                "node_id": "determinant",
                "label": "determinant",
                "node_type": "PROTEIN",
                "grounding": "ARO:1",
            },
            {
                "node_id": "state",
                "label": "local catalytic state",
                "node_type": "STATE",
                "description": "Local state with no stable external CURIE.",
            },
        ],
        [_edge("determinant", "state")],
    )

    assert errors == []
    assert warns == []


def test_source_local_residue_nodes_do_not_warn_about_grounding() -> None:
    errors, warns = _audit(
        [
            {
                "node_id": "ligand",
                "label": "ligand",
                "node_type": "LIGAND",
                "grounding": "pdb.ligand:ATP",
            },
            {
                "node_id": "pdb_residue",
                "label": (
                    "binding residue E1534 "
                    "(PDB 5ek0 chain A author numbering; no UniProt position asserted)"
                ),
                "node_type": "RESIDUE",
            },
            {
                "node_id": "rhea_reactive_part",
                "label": "L-seryl residue",
                "node_type": "RESIDUE",
                "description": "The reacting group Rhea names inside a generic protein participant.",
            },
        ],
        [
            _edge("pdb_residue", "ligand"),
            _edge("rhea_reactive_part", "ligand"),
        ],
    )

    assert errors == []
    assert warns == []


def test_under_modeled_residue_nodes_still_warn_about_grounding() -> None:
    errors, warns = _audit(
        [
            {
                "node_id": "determinant",
                "label": "determinant",
                "node_type": "PROTEIN",
                "grounding": "ARO:1",
            },
            {
                "node_id": "mutation",
                "label": "mutation locus",
                "node_type": "RESIDUE",
            },
        ],
        [_edge("mutation", "determinant")],
    )

    assert errors == []
    assert len(warns) == 1
    assert "node 'mutation' has no grounding" in str(warns[0])
    assert warns[0].key == "record.yaml|resistance|ungrounded-node|mutation"


def test_described_local_molecular_function_nodes_do_not_warn_about_grounding() -> None:
    errors, warns = _audit(
        [
            {
                "node_id": "determinant",
                "label": "determinant",
                "node_type": "PROTEIN",
                "grounding": "ARO:1",
            },
            {
                "node_id": "modification",
                "label": "enzymatic modification of the antibiotic",
                "node_type": "MOLECULAR_FUNCTION",
                "local": True,
                "description": "Local broad modification node with no stable external CURIE.",
            },
        ],
        [_edge("determinant", "modification")],
    )

    assert errors == []
    assert warns == []


def test_undocumented_local_nodes_still_warn_about_grounding() -> None:
    errors, warns = _audit(
        [
            {
                "node_id": "determinant",
                "label": "determinant",
                "node_type": "PROTEIN",
                "grounding": "ARO:1",
            },
            {
                "node_id": "modification",
                "label": "enzymatic modification of the antibiotic",
                "node_type": "MOLECULAR_FUNCTION",
                "local": True,
            },
        ],
        [_edge("determinant", "modification")],
    )

    assert errors == []
    assert len(warns) == 1
    assert "node 'modification' has no grounding" in str(warns[0])


def test_warning_keys_pin_warning_identity() -> None:
    edge = _edge("determinant", "activity")
    edge.pop("predicate_id")
    edge["evidence"] = [{"reference": "PMID:1"}]

    errors, warns = _audit(
        [
            {
                "node_id": "determinant",
                "label": "determinant",
                "node_type": "PROTEIN",
                "grounding": "ARO:1",
            },
            {
                "node_id": "activity",
                "label": "local activity",
                "node_type": "MOLECULAR_FUNCTION",
            },
        ],
        [edge],
    )

    assert errors == []
    assert [warning.key for warning in warns] == [
        "record.yaml|resistance|ungrounded-node|activity",
        "record.yaml|resistance|missing-predicate-id|determinant->activity",
        "record.yaml|resistance|missing-snippet|determinant->activity",
    ]


def test_diff_baseline_sees_warning_swaps_at_unchanged_counts() -> None:
    current = {
        "record.yaml|resistance|ungrounded-node|new_node": 1,
    }
    known = {
        "record.yaml|resistance|ungrounded-node|old_node": 1,
    }

    fixed, new = A.diff_baseline(current, known)

    assert fixed == ["record.yaml|resistance|ungrounded-node|old_node"]
    assert new == ["record.yaml|resistance|ungrounded-node|new_node"]


def test_diff_baseline_preserves_duplicate_warning_counts() -> None:
    current = {
        "record.yaml|resistance|missing-snippet|determinant->activity": 2,
    }
    known = {
        "record.yaml|resistance|missing-snippet|determinant->activity": 1,
    }

    fixed, new = A.diff_baseline(current, known)

    assert fixed == []
    assert new == ["record.yaml|resistance|missing-snippet|determinant->activity"]


@pytest.fixture
def graph():
    return {
        "graph_id": "example",
        "nodes": [
            {"node_id": name, "label": name, "node_type": "PROTEIN", "grounding": f"TEST:{name}"}
            for name in ("a", "b")
        ],
        "edges": [_edge("a", "b")],
    }


@pytest.fixture
def audit_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(A, "TRAITS", tmp_path)

    def run(*args, status=0):
        monkeypatch.setattr(sys, "argv", [str(SCRIPT), *map(str, args)])
        rc = A.main()
        out, err = capsys.readouterr()
        assert rc == status, (out, err)
        return out, err

    return run


def _write(path, graph):
    path.write_text(yaml.safe_dump({"causal_graphs": [graph]}), encoding="utf-8")


@pytest.mark.parametrize(("part", "change", "error"), [
    ("graph", {"graph_id": None}, "missing graph_id"),
    ("node", {"node_type": "UNKNOWN"}, "bad node_type 'UNKNOWN'"),
    ("node", {"grounding": "bad"}, "grounding 'bad' not a CURIE"),
    ("node", {"xrefs": ["bad"]}, "xref 'bad' not a CURIE"),
    ("edge", {"predicate_id": "bad"}, "predicate_id 'bad' not a CURIE"),
    ("edge", {"subject": "x"}, "subject 'x' is not a node_id in this graph (dangling)"),
    ("edge", {"object": "x"}, "object 'x' is not a node_id in this graph (dangling)"),
    ("edge", {"evidence": []}, "has NO evidence"),
    ("edge", {"evidence": [{"snippet": "text"}]}, "evidence missing reference"),
])
def test_structure_errors_fail_the_command(tmp_path, audit_cli, graph, part, change, error):
    target = {"graph": graph, "node": graph["nodes"][0], "edge": graph["edges"][0]}[part]
    target.update(change)
    path = tmp_path / "bad.yaml"
    _write(path, graph)
    out, _ = audit_cli(path, status=1)
    assert f"ERROR {path} graph" in out and error in out
    assert "1 errors" in out


def test_file_directory_and_default_scopes(tmp_path, audit_cli, graph):
    good = tmp_path / "good.yaml"
    _write(good, graph)
    nested = tmp_path / "nested" / "deeper"
    nested.mkdir(parents=True)
    graph["nodes"].append(graph["nodes"][0].copy())
    bad = nested / "bad.yaml"
    _write(bad, graph)
    missing = tmp_path / "deleted.yaml"

    for args in [(good,), ("--file", good)]:
        out, err = audit_cli(*args)
        assert "1 records, 1 graphs, 2 nodes, 1 edges" in out
        assert "0 errors, 0 warnings" in out and not err
    out, err = audit_cli(missing)
    assert "0 records" in out and f"Skipping missing path: {missing}" in err
    for args, count in [((nested.parent,), 1), ((good, nested.parent, missing), 2), ((), 2)]:
        out, _ = audit_cli(*args, status=1)
        assert f"{count} records, {count} graphs" in out
        assert f"ERROR {bad} graph example: duplicate node_id 'a'" in out
        assert "1 errors, 0 warnings" in out


def test_strict_promotes_warnings_to_failures(tmp_path, audit_cli, graph):
    del graph["edges"][0]["predicate_id"]
    path = tmp_path / "warning.yaml"
    _write(path, graph)
    out, _ = audit_cli(path)
    assert "has no predicate_id" in out and "0 errors, 1 warnings" in out
    strict, _ = audit_cli("--strict", path, status=1)
    assert "0 errors, 1 warnings" in strict
