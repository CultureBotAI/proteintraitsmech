"""The bounded PDXK source projection reproduces both installed content-gate receipts."""

from dataclasses import replace
import json
import os
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ground_uniprot_examples as ground  # noqa: E402
import pdxk_fixture_content_gate as legacy  # noqa: E402
from pdxk_fixture_promotion import TARGET_RECORDS  # noqa: E402
from uniprot_record_content_gate import ContentGateError, SourceConfig  # noqa: E402


def records():
    return [yaml.safe_load((ROOT / path).read_bytes()) for path in sorted(TARGET_RECORDS)]


def test_matching_legacy_content_projections():
    rows = {r["identifier"]: r for r in records()}
    config = SourceConfig()
    gate = legacy.PdxkContentGate(list(rows.values()), config)
    for shard, trait in (("10", "PANTHER:PTHR10534"), ("ca", "CDD:cd01173")):
        path = ROOT / "data/grounding/qualified_record_bindings.jsonl.d" / (shard + ".jsonl")
        (binding,) = (
            r
            for line in path.read_bytes().splitlines()
            if (r := json.loads(line))["trait_id"] == trait
            and r["content_gate_projection"]["candidate"]["candidate_id"]
            in {
                "ug-061e2deda0c3e33b1b2f8112481d969d2897698bc6dcd7b2cc483529a8b92677",
                "ug-4f27f9f74f42a312fe55c6c81089276222d341fa96aab6a7103df6da767eb8a6",
            }
        )
        stored = binding["content_gate_projection"]
        actual, _ = ground._content_gate_projection(gate, rows[trait], stored["candidate"], config)
        assert actual == stored
        assert ground._value_digest(actual) == binding["content_gate_digest"]


def test_failed_projection_and_wrong_record_remain_closed(tmp_path, monkeypatch):
    bad = tmp_path / "changed-source-entry.json"
    bad.write_bytes(legacy.PROJECTION.read_bytes() + b"\n")
    monkeypatch.setattr(legacy, "PROJECTION", bad)
    with pytest.raises(ContentGateError, match="snapshot digest"):
        legacy.PdxkContentGate(records(), SourceConfig())
    with pytest.raises(ContentGateError, match="three"):
        legacy.PdxkContentGate(records()[:2], SourceConfig())


@pytest.mark.skipif(
    not os.environ.get("PDXK_CONTENT_GATE_RAW"),
    reason="original InterPro 109 and PANTHER 19 releases required",
)
def test_reextract_from_original_pinned_release_files():
    raw = Path(os.environ["PDXK_CONTENT_GATE_RAW"])
    cfg = replace(
        SourceConfig(),
        interpro_xml=raw / "interpro/interpro.xml.gz",
        panther_classifications=raw / "panther/PANTHER19.0_HMM_classifications",
    )
    regenerated = json.dumps(legacy.projection(records(), cfg), sort_keys=True, indent=2) + "\n"
    assert regenerated.encode() == legacy.PROJECTION.read_bytes()
