"""Does each promoter-owned record match what its config would emit today? (#408)

Nothing related a record on disk to the config that claims it. `--verify-all` checks that a
config's CURIEs RESOLVE and never that the records it owns match what it would write, so
config edits landed without a `--repromote` and the corpus drifted silently.

THE BUCKETS ARE THE DESIGN, and a scalar would have been actively misleading: when #408 was
first classified, 449 records differed by TEXT and only 78 differed once parsed — the rest
was YAML layout from before the dumper was standardised (#194). Re-promoting 371 no-ops
would have read as progress while a real semantic drift hid in the same total.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import audit_reproducible as A  # noqa: E402

SCRIPT = REPO / "scripts" / "audit_reproducible.py"
BASELINE = REPO / "audit" / "reproducible-baseline.json"
OBO = REPO / "data" / "raw" / "aro" / "aro.obo"


def _graph(**over):
    g = {"graph_id": "resistance", "title": "t", "description": "d",
         "nodes": [{"node_id": "determinant"}],
         "edges": [{"subject": "determinant", "object": "resistance",
                    "evidence": [{"reference": "ARO:1", "snippet": "s", "notes": "n"}]}]}
    g.update(over)
    return g


def test_classify_separates_layout_from_prose_from_evidence_from_structure():
    """The four outcomes that must not be collapsed into one number."""
    old = _graph()
    assert A.classify(old, _graph()) == "reproduces"

    # graph-level prose moved: the config's wording evolved after promotion
    assert A.classify(old, _graph(description="different")) == "description"
    assert A.classify(old, _graph(title="different")) == "description"

    # an edge's evidence differs -- a snippet, reference or note
    ev = _graph()
    ev["edges"][0]["evidence"][0]["notes"] = "changed"
    assert A.classify(old, ev) == "evidence"

    # the graph itself differs -- this is the bucket that matters
    st = _graph()
    st["edges"].append({"subject": "determinant", "object": "drug0"})
    assert A.classify(old, st) == "structure"
    nodes = _graph(nodes=[{"node_id": "determinant"}, {"node_id": "extra"}])
    assert A.classify(old, nodes) == "structure"
    # an edge whose PREDICATE moved is structural, not evidence
    pred = _graph()
    pred["edges"][0]["predicate_id"] = "RO:0002411"
    assert A.classify(old, pred) == "structure"


def test_reordered_edges_keep_their_identities_and_multiplicity():
    a = {"subject": "a", "object": "b", "predicate": "activates", "evidence": [{"ref": "1"}]}
    b = {**a, "subject": "c"}
    c = {**a, "evidence": [{"ref": "2"}]}
    old = _graph(edges=[a, b, c])
    assert A.classify(old, _graph(edges=[c, a, b])) == "order"
    assert A.classify(old, _graph(edges=[c, a, b], title="new")) == "description"
    assert A.classify(old, _graph(edges=[b, c, c])) == "evidence"
    assert A.classify(old, _graph(edges=[b, b, c])) == "structure"
    assert A.classify(old, _graph(edges=[b, c, {**a, "predicate": "inhibits"}])) == "structure"


def test_a_prose_change_is_not_reported_as_structural():
    """`description` and `structure` carry opposite consequences: one is a trivial
    re-promotion, the other may destroy a curator's work (#204). Conflating them is how a
    re-promotion sweep eats hand-added literature."""
    old = _graph()
    new = _graph(description="the config's prose evolved")
    assert A.classify(old, new) == "description"
    assert A.classify(old, new) != "structure"


def test_the_baseline_key_carries_the_bucket():
    """A record moving from `description` to `structure` is a NEW fact, not the same one at
    a different severity -- so the bucket is part of its identity."""
    a = A.baseline_key("description", "ARO:1")
    b = A.baseline_key("structure", "ARO:1")
    assert a != b
    assert A.baseline_key("description", "ARO:1") == a


def test_diff_baseline_reports_both_directions():
    known = {"description|ARO:1": 1, "structure|ARO:2": 1}
    fixed, new = A.diff_baseline(dict(known), known)
    assert (fixed, new) == ([], [])
    # a SWAP: one fixed, one appeared, total unchanged -- the case a ceiling cannot see
    swapped = {"description|ARO:1": 1, "structure|ARO:3": 1}
    fixed, new = A.diff_baseline(swapped, known)
    assert new == ["structure|ARO:3"] and fixed == ["structure|ARO:2"]


def test_it_refuses_a_tree_with_no_promoter_owned_records(tmp_path):
    """#418 and #432: a check that examined nothing must not report a clean corpus. The
    recipe forwards {{args}}, so a typo'd --aro-dir would otherwise be a silent bypass."""
    empty = tmp_path / "aro"
    empty.mkdir()
    (empty / "x.yaml").write_text("identifier: ARO:1\n", encoding="utf-8")
    # A SYNTHETIC obo, not a skipif. `data/raw` is gitignored, so the real one is absent in
    # CI and the script's OBO check would fire first -- this test would then pass on the
    # wrong branch locally and fail outright in CI, which is how it was written.
    obo = tmp_path / "aro.obo"
    obo.write_text('[Term]\nid: ARO:1\nname: t\ndef: "x." []\n', encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "--aro-dir", str(empty),
                          "--obo", str(obo)],
                         capture_output=True, text=True, cwd=REPO)
    assert out.returncode == 1, out.stdout
    assert "examined nothing" in out.stdout


def test_update_baseline_without_baseline_is_refused(tmp_path):
    """It wrote nothing and exited 0, which reads as 'baseline updated'."""
    obo = tmp_path / "aro.obo"
    obo.write_text('[Term]\nid: ARO:1\nname: t\ndef: "x." []\n', encoding="utf-8")
    out = subprocess.run([sys.executable, str(SCRIPT), "--update-baseline",
                          "--obo", str(obo)], capture_output=True, text=True, cwd=REPO)
    assert out.returncode == 1 and "needs --baseline" in out.stdout, out.stdout


def _pinned_ceiling() -> int:
    """The ceiling FROM THE JUSTFILE, not a copy of it.

    Hardcoding `31` here meant the recipe and its test could drift apart silently: raise
    one and the other still asserts the old number, so the check that is supposed to notice
    a ceiling being relaxed is the thing that stops noticing.
    """
    m = re.search(r"--max-drift (\d+)", (REPO / "justfile").read_text(encoding="utf-8"))
    assert m, "no --max-drift pinned in the justfile audit-reproducible recipe"
    return int(m.group(1))


@pytest.mark.skipif(not OBO.exists(), reason="data/raw/aro/aro.obo absent; run just fetch-aro")
def test_the_committed_baseline_matches_the_corpus_and_the_probe_fired():
    """The real thing. Asserts the sweep actually examined the corpus as well as passing --
    'DRIFTED: 0 of 0' would satisfy a naive check."""
    out = subprocess.run(
        [sys.executable, str(SCRIPT), "--max-drift", str(_pinned_ceiling()),
         "--baseline", str(BASELINE)],
        capture_output=True, text=True, cwd=REPO)
    assert out.returncode == 0, out.stdout[-1500:]
    assert "0 NEW" in out.stdout, out.stdout[-800:]
    import re
    m = re.search(r"promoter-owned records examined: ([\d,]+)", out.stdout)
    assert m and int(m.group(1).replace(",", "")) >= 7_000, out.stdout[:400]
    m2 = re.search(r"DRIFTED: ([\d,]+) of ([\d,]+) comparable", out.stdout)
    assert m2, out.stdout[:600]
    assert int(m2.group(2).replace(",", "")) >= 1_000, "the comparable set collapsed"


@pytest.mark.skipif(not OBO.exists(), reason="aro.obo absent")
def test_the_baseline_is_not_empty_and_names_real_records():
    """An empty baseline would make the identity gate vacuous while the ceiling still
    passed. And a key naming a record that no longer exists is stale, not clean."""
    known = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert known, "an empty baseline makes the identity gate vacuous"
    record_ids = {match[1] for path in A.P.ARO_DIR.glob("*.yaml")
                  if (match := A.IDENT.search(path.read_text(encoding="utf-8")))}
    for key in known:
        bucket, ident = key.split("|", 2)[:2]
        assert bucket in A.BUCKETS and bucket != "failed", bucket
        assert ident.startswith("ARO:"), ident
        assert ident in record_ids, f"baseline names a missing record: {ident}"


def test_baseline_survives_a_rename_and_reports_the_new_path(tmp_path, monkeypatch, capsys):
    from collections import Counter

    obo = tmp_path / "release.obo"
    obo.touch()
    record = tmp_path / "renamed.yaml"
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"description|ARO:1|original.yaml": 1}))
    monkeypatch.setattr(A.P.E, "parse_obo", lambda _: {})
    monkeypatch.setattr(A.P.D, "obo_names", lambda _: {})
    rows = [("description", "ARO:1", record)]
    monkeypatch.setattr(A, "audit", lambda *_: (rows, Counter(r[0] for r in rows), {}))
    args = ["audit", "--obo", str(obo), "--aro-dir", str(tmp_path), "--baseline", str(baseline)]
    monkeypatch.setattr(sys, "argv", args)
    assert A.main() == 0
    assert "0 FIXED · 0 NEW" in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", args + ["--update-baseline"])
    assert A.main() == 0
    assert json.loads(baseline.read_text()) == {"description|ARO:1": 1}
    rows[:] = [("structure", "ARO:1", record)]
    monkeypatch.setattr(sys, "argv", args)
    assert A.main() == 1
    out = capsys.readouterr().out
    assert "1 FIXED · 1 NEW" in out
    assert any(str(record) in line for line in out.splitlines() if line.startswith("  NEW "))


def test_extra_edge_reorder_changes_hash_and_fails_drift_gate(tmp_path, monkeypatch, capsys):
    import yaml

    family, ident = "ARO:1", "ARO:2"
    edges = [dict(subject="determinant", object="resistance", predicate=word,
                  predicate_id=f"TEST:{i}", evidence=[dict(reference="PMID:1", snippet=word)])
             for i, word in enumerate(("first", "second"))]
    cfg = {"reference": "PMID:1", "det_res": "test", "extra_edges": edges}
    p = A.P
    monkeypatch.setattr(p, "FAMILY_SNIPPETS", {family: cfg})
    monkeypatch.setattr(p, "ARO_DIR", tmp_path)
    monkeypatch.setattr(p.E, "parse_obo", lambda _: {})
    monkeypatch.setattr(p.D, "obo_names", lambda _: {})
    monkeypatch.setattr(p.E, "ancestry", lambda *_: {family})
    path = tmp_path / "case.yaml"
    path.write_text(f"identifier: {ident}\nlabel: Example\nmapping_status: SEEDED\n"
                    "causal_graphs:\n- graph_id: resistance-draft\n")
    obo = tmp_path / "fixture.obo"
    obo.touch()
    baseline = tmp_path / "known.json"
    baseline.write_text("{}")

    def promote():
        monkeypatch.setattr(sys, "argv", ["promote", "--family", family, "--repromote", "--apply"])
        assert p.main() == 0
        assert "1 records written" in capsys.readouterr().out
        doc = yaml.safe_load(path.read_bytes())
        graph = doc["causal_graphs"][0]
        assert p.promoter_wrote_this(doc, family) == (p.graph_fingerprint(graph), family)
        return graph

    first = promote()
    edges.reverse()
    saved = path.read_bytes()
    monkeypatch.setattr(sys, "argv", ["audit", "--obo", str(obo), "--aro-dir", str(tmp_path),
                                      "--baseline", str(baseline), "--max-drift", "0"])
    rc = A.main()
    out = capsys.readouterr().out
    assert path.read_bytes() == saved
    second = promote()
    assert first["edges"][1:] == second["edges"][1:][::-1]
    assert p.graph_fingerprint(first) != p.graph_fingerprint(second)
    assert rc == 1, out
    assert "DRIFTED: 1 of 1" in out and "order|ARO:2" in out and "exceeding" in out
    assert A.audit({}, {}, tmp_path)[1] == {"reproduces": 1}
    saved = path.read_bytes()
    assert promote() == second and path.read_bytes() == saved
