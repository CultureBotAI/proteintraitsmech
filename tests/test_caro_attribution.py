"""The carO record must retain its own source alongside family evidence (#443)."""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import rewrite_aro_caro_graph as caro  # noqa: E402


def test_caro_cites_its_own_definition_on_the_record_and_on_rebuild():
    record = yaml.safe_load(caro.TARGET.read_text(encoding="utf-8"))
    edge = next(
        e for e in record["causal_graphs"][0]["edges"]
        if e["subject"] == "determinant" and e["object"] == "resistance"
    )
    own = [ev for ev in edge["evidence"] if ev["reference"] == record["identifier"]]
    assert [ev["snippet"] for ev in own] == [record["definition"]]
    edge["evidence"].remove(own[0])
    rebuilt, changed = caro.enrich_record(record)
    assert changed
    assert own[0] in next(
        e["evidence"] for e in rebuilt["causal_graphs"][0]["edges"]
        if e["subject"] == "determinant" and e["object"] == "resistance"
    )
