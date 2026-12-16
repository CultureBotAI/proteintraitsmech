"""Exercise the standalone Mech tree output and its browser adapter (2026-12-12)."""

from html.parser import HTMLParser
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


SKILL = Path(__file__).resolve().parents[1] / ".claude" / "skills" / "mech-tree"
CLI = SKILL / "scripts" / "render_tree.py"
spec = importlib.util.spec_from_file_location("portable_mech_tree", CLI)
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)


class PayloadReader(HTMLParser):
    """Read the embedded data exactly as an HTML tokenizer sees it."""

    def __init__(self):
        super().__init__()
        self.in_payload = False
        self.payload = ""
        self.external_scripts = []
        self.script_count = 0

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self.script_count += 1
            attributes = dict(attrs)
            self.in_payload = attributes.get("id") == "mech-tree-data"
            if "src" in attributes:
                self.external_scripts.append(attributes["src"])

    def handle_data(self, data):
        if self.in_payload:
            self.payload += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_payload = False


def sample():
    return {
        "title": "Example tree",
        "records": [
            {
                "id": "local:one", "label": "First", "group": "Examples",
                "categories": ["One", "Two"],
                "relations": [{"target": "remote:outside", "predicate": "references"}],
            }
        ],
    }


def test_standalone_roundtrip_and_preserve_previous_output(tmp_path):
    data = sample()
    data["title"] = data["records"][0]["label"] = '</script><script>alert("example")</script> & Ō'
    input_file = tmp_path / "input.json"
    output_file = tmp_path / "tree.html"
    input_file.write_text(json.dumps(data))
    command = [sys.executable, str(CLI), str(input_file), "--output", str(output_file)]
    subprocess.run(command, check=True)
    before = output_file.read_bytes()
    page = PayloadReader()
    page.feed(before.decode())
    assert json.loads(page.payload) == data
    assert page.script_count == 4
    assert not page.external_scripts
    data["records"].append(data["records"][0])
    input_file.write_text(json.dumps(data))
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode and "duplicate record ID" in result.stderr
    assert output_file.read_bytes() == before


@pytest.mark.parametrize("url", [
    "javascript:void(0)", "//example.org", "https://me:pw@example.org", "https://example.org:bad"
])
@pytest.mark.parametrize("where", ["record", "relation"])
def test_reject_unsafe_source_links(url, where):
    data = sample()
    record = data["records"][0]
    target = record if where == "record" else record["relations"][0]
    target["url"] = url
    with pytest.raises(ValueError, match="url"):
        renderer.validate(data)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")
def test_unique_membership_paging_and_external_targets():
    data = sample()
    data["records"][0]["relations"].append({"target": "local:0", "predicate": "references"})
    data["records"].extend(
        {"id": f"local:{i}", "label": f"Sibling {i}", "group": "Examples", "categories": ["One"]}
        for i in range(50)
    )
    program = (SKILL / "assets" / "portable-adapter.js").read_text() + """
const assert = require("node:assert/strict");
const adapter = createPortableTree(JSON.parse(require("node:fs").readFileSync(0, "utf8")));
const [group] = adapter.groups();
assert.equal(group.count, 51);
assert.deepEqual(group.children.map(child => child.count), [51, 1]);
const first = adapter.records("Examples", "One", 1), last = adapter.records("Examples", "One", 2);
assert.equal(first.items.length, 50);
assert.equal(last.items.length, 1);
assert.equal(last.pages, 2);
assert.equal(last.total, 51);
assert.equal(new Set([...first.items, ...last.items].map(item => item.id)).size, 51);
assert.equal(adapter.record("local:one").relations[0].target, "remote:outside");
assert.deepEqual(adapter.record("local:one").relations.map(relation => relation.targetLocal), [false, true]);
assert.equal(adapter.record("remote:outside"), null);
"""
    subprocess.run(["node", "-e", program], input=json.dumps(data), text=True, check=True)


def test_ptm_preview_inlines_original_adapter_and_keeps_existing_output_on_error(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    source = SKILL.parents[2] / "docs"
    for name in ("trait-tree.html", "mech-tree.css", "theme-toggle.js", "mech-tree.js", "trait-tree-adapter.js"):
        shutil.copyfile(source / name, docs / name)
    output = tmp_path / "preview.html"
    cmd = [sys.executable, str(SKILL / "scripts" / "preview_ptm.py"), "--docs", str(docs), "--output", str(output)]
    subprocess.run(cmd, check=True)
    rendered = output.read_text()
    assert '<script>' + (docs / "trait-tree-adapter.js").read_text() + '</script>' in rendered
    assert 'href="https://culturebotai.github.io/proteintraitsmech/browse.html"' in rendered
    (docs / "theme-toggle.js").unlink()
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert output.read_text() == rendered


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq is not installed")
def test_disease_canary_keeps_typed_and_unresolved_targets_separate():
    source = {
        "name": "Example", "disease_term": {"term": {"id": "MONDO:example"}},
        "category": "Nutritional", "parents": ["External family"],
        "pathophysiology": [{"name": "Mechanism", "downstream": [
            {"target": "Phenotype"}, {"target": "Missing"}
        ]}],
        "phenotypes": [
            {"name": "Phenotype", "sequelae": [{"target": "Outcome"}, {"target": "Outside"}]},
            {"name": "Outcome"},
        ],
    }
    result = subprocess.run(["jq", "-f", str(SKILL / "scripts" / "dismech_record.jq")],
                            input=json.dumps(source), text=True, capture_output=True, check=True)
    data = json.loads(result.stdout)
    renderer.validate(data)
    disease, mechanism, phenotype, outcome = data["records"]
    assert disease["categories"] == ["Nutritional"]
    assert disease["relations"][0] == {
        "predicate": "parents", "target": "External family", "label": "External family"
    }
    assert mechanism["relations"][0] == {
        "predicate": "downstream", "label": "Phenotype", "target": phenotype["id"]
    }
    assert mechanism["relations"][1]["target"] == "MONDO:example#unresolved/Missing"
    assert phenotype["relations"] == [
        {"predicate": "sequelae", "label": "Outcome", "target": outcome["id"]},
        {"predicate": "sequelae", "label": "Outside", "target": "MONDO:example#unresolved/Outside"},
    ]
    assert not outcome["relations"]
    source["category"] = " "
    source["pathophysiology"][0]["downstream"] = [{}, {"target": " "}]
    result = subprocess.run(["jq", "-f", str(SKILL / "scripts" / "dismech_record.jq")],
                            input=json.dumps(source), text=True, capture_output=True, check=True)
    data = json.loads(result.stdout)
    renderer.validate(data)
    assert data["records"][0]["categories"] == ["Uncategorized"]
    assert data["records"][1]["relations"] == []
