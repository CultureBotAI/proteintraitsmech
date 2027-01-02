"""Both copies of each saved assertion must agree with the record's ARO source."""

import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import rewrite_aro_aac_ib_cr_graphs as aac  # noqa: E402
from aro_assertion import assertion_note  # noqa: E402


@pytest.mark.parametrize("target", aac.TARGETS, ids=lambda t: t.identifier)
def test_assertions_cite_nearest_source(target):
    doc = yaml.safe_load((aac.ARO_DIR / target.filename).read_text(encoding="utf-8"))
    sources = {
        r["object"]: r["relation_source"].split(" via ")[1].split(" ", 1)
        for r in doc["trait_relations"]
        if r["relation_source"].startswith("ARO confers_resistance_to_drug_class via ")
    }
    seen = Counter()
    for graph in doc["causal_graphs"]:
        ids = {n["node_id"]: n.get("grounding") for n in graph["nodes"]}
        for edge in graph["edges"]:
            for item in edge["evidence"]:
                if item["snippet"].startswith("relationship: confers_resistance_to_drug_class "):
                    drug = ids[edge["object"]]
                    source, name = sources[drug]
                    assert item["snippet"].split()[2] == drug
                    assert item["reference"] == source
                    assert item["notes"] == assertion_note(doc["identifier"], source, name)
                    seen[drug] += 1
    assert seen == {"ARO:0000001": 2, "ARO:0000016": 2}


def test_refresh_uses_the_release_and_keeps_the_rest_of_the_record():
    from refresh_aac_assertions import refresh

    path = aac.ARO_DIR / aac.TARGETS[0].filename
    original = path.read_text(encoding="utf-8")
    doc = yaml.safe_load(original)
    assertion = next(
        ev for edge in doc["causal_graphs"][0]["edges"] for ev in edge["evidence"]
        if ev["snippet"].startswith("relationship: confers_resistance_to_drug_class ARO:0000016 ")
    )
    terms = {doc["identifier"]: {"name": doc["label"], "is_a": [],
                                 "rel": [assertion["snippet"].removeprefix("relationship: ")]}}
    assertion["reference"] = "ARO:3000345"
    assertion["notes"] = "Stale inheritance note"
    stale = aac.replace_block(original, "causal_graphs", aac._dump({"causal_graphs": doc["causal_graphs"]}))
    after = refresh(stale, path, terms)
    repaired = yaml.safe_load(after)
    assert repaired["curation_history"].pop()["llm_assisted"]
    assert repaired == yaml.safe_load(original)
    assert refresh(after, path, terms) == after
    with pytest.raises(ValueError, match="unexpected source"):
        refresh(stale, path, {})
