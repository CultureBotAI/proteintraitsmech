"""Release a one-record browser index before running the full sharded build."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_docs_index as build  # noqa: E402


def test_one_record_native_build_and_content_states(tmp_path, monkeypatch):
    traits = tmp_path / "data" / "traits"
    traits.mkdir(parents=True)
    (traits / "example.yaml").write_text(
        "identifier: EX:1\nlabel: Example\ntrait_axis: OTHER\n"
        "synonyms:\n  - synonym_text: Alias\n"
        "evidence:\n  - reference: DOI:10.0000/example\n"
        "mapped_xrefs:\n  - object: EX:2\n"
    )
    output = tmp_path / "docs" / "data"
    monkeypatch.setattr(build, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(build, "TRAITS_DIR", traits)
    monkeypatch.setattr(build, "OUT_DIR", output)
    registry = tmp_path / "registry.jsonl"
    registry.write_text("")
    monkeypatch.setattr(build, "PROTEIN_REGISTRY", registry)
    assert build.main() == 0
    manifest = json.loads((output / "facets.json").read_text())
    shard, = manifest["shards"]
    row, = json.loads((output / shard["file"]).read_text())
    assert row["cf"] == "++-" and shard["contentVectors"] == ["++-"]
    assert shard["firstId"] == row["id"] and shard["count"] == manifest["total"] == 1
    assert manifest["content"]["counts"]["cross-references"]["missing"] == 1
    assert manifest["content"]["cube"][0][-2:] == ["++-", 1]
    assert build.content_vector({"syn": []}) == "?-?"
