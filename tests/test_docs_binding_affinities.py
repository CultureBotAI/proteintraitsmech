"""Exercise the production shard writer and the affinity disclosure on GO:0005509."""

import gzip
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("affinity_docs_build", ROOT / "scripts/build_docs_index.py")
BUILD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILD)
PILOT = ROOT / "data/traits/function/molecular_function/go/calcium-ion-binding-go0005509.yaml"
NODE_TEST = ROOT / "tests/binding_affinity_browser.cjs"


@pytest.fixture
def preview(tmp_path, monkeypatch):
    """Build actual browser shards for the public pilot, without walking the whole corpus."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(BUILD, "OUT_DIR", data_dir)
    source = yaml.safe_load(PILOT.read_text())
    records = [BUILD.load_record(PILOT)]
    counts = {key: BUILD._tally(records, key) for key in ("axis", "cat", "src", "sta")}
    BUILD.write_labels(records)
    BUILD.write_detail(BUILD.split_detail(records))
    shards = BUILD.write_shards(records)
    manifest = {
        "total": 1, "counts": counts, "shards": shards, "cube": BUILD._cube(records),
        "lookup": {"algorithm": "sha256-first16-mod", "buckets": 1, "directory": "lookup"},
    }
    (data_dir / "facets.json").write_text(json.dumps(manifest))
    (data_dir / "methods.json").write_text("{}")
    for asset in ("browse.html", "browse.js", "browse.css", "theme-toggle.js", "shard-selection.js", "facet-counts.js"):
        shutil.copyfile(ROOT / "docs" / asset, tmp_path / asset)
    return tmp_path, source, shards[0]["file"]


def test_binding_affinity_is_lossless_and_detail_only(preview):
    directory, source, shard = preview
    records = json.loads((directory / "data" / shard).read_text())
    assert len(records) == 1
    assert "affinities" not in records[0]
    detail = json.loads(gzip.decompress((directory / "data" / records[0]["df"]).read_bytes()))
    assert detail["GO:0005509"]["affinities"] == source["experimental_binding_affinities"]
    assert any(obs["target_protein_id"] == "UniProtKB:P12814" for obs in detail["GO:0005509"]["affinities"])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js unavailable")
def test_affinity_comparator_units_and_escaped_source_text():
    subprocess.run(["node", str(NODE_TEST), "render", str(ROOT / "docs/browse.js")], check=True)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js unavailable")
def test_calcium_affinity_disclosure_on_desktop_and_mobile(preview):
    # A developer with Playwright/Chromium installed can exercise the browser
    # without network, third-party services, or changes to any existing site.
    directory, _, _ = preview
    result = subprocess.run(["node", str(NODE_TEST), "browse", str(directory)], capture_output=True, text=True)
    if result.returncode == 77:
        pytest.skip(result.stderr.strip())
    assert result.returncode == 0, result.stderr
