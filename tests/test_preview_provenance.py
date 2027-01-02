"""Small, offline examples for the three read-only provenance comparisons."""

import csv
import gzip
import io
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import preview_provenance as preview  # noqa: E402


def test_pfam_requires_the_actual_member_list(tmp_path):
    xml = tmp_path / "interpro.xml.gz"
    with gzip.open(xml, "wt") as out:
        out.write('<root><interpro id="IPR1"><member_list><db_xref db="PFAM" dbkey="PF1"/>'
                  '</member_list><abstract><db_xref db="PFAM" dbkey="PF2"/></abstract></interpro></root>')
    members = preview.memberships(xml)
    for ident, action in [("Pfam:PF1", "preview"), ("Pfam:PF2", "hold")]:
        mapping = {"object": "InterPro:IPR1", "mapping_source": "pfam2interpro"}
        row, = preview.mappings(ident, [mapping], set(), members)
        assert row[:2] == (446, action)
        assert row[4] == ("interpro-member-list" if action == "preview" else "pfam2interpro")
        assert mapping["mapping_source"] == "pfam2interpro"


def test_overlay_alone_cannot_authorize_a_mapping():
    ident, target = "CDD:cd1", "InterPro:IPR1"
    members = {ident: {target}}
    row, = preview.mappings(ident, [], {target}, members)
    assert row[:2] == (452, "preview")
    assert target in row[4]
    assert not list(preview.mappings(ident, [{"object": target, "mapping_source": "interpro-member-list"}],
                                     {target}, members))
    for actual in [set(), {"InterPro:IPR2"}, {target, "InterPro:IPR2"}]:
        row, = preview.mappings(ident, [], {target}, {ident: actual})
        assert row[1] == "hold"


@pytest.mark.parametrize("label,xrefs,action", [
    ("enzymatic activity EC 1.2.3.4", ["EC:1.2.3.4"], "preview"),
    ("enzymatic activity EC 1.2.3.4", ["EC:1.2.3.5"], "hold"),
    ("enzymatic activity EC 1.2.3.-", ["EC:1.2.3.-"], "hold"),
    ("enzymatic activity EC 1.2.3.4, 1.2.3.5", ["EC:1.2.3.4", "EC:1.2.3.5"], "hold"),
    ("antibiotic resistance phenotype", [], "hold"),
    ("A narrower term", [], "hold"),
    ("Synonym", [], None),
])
def test_preview_leaves_grounding_and_ambiguous_terms_alone(tmp_path, label, xrefs, action):
    raw = tmp_path / "raw"
    for sub in ["ec", "interpro"]:
        (raw / sub).mkdir(parents=True)
    with gzip.open(raw / "interpro/interpro.xml.gz", "wt") as out:
        out.write('<root><interpro id="IPR1"><member_list><db_xref db="CDD" dbkey="cd1"/>'
                  '</member_list></interpro></root>')
    (raw / "go.obo").write_text('[Term]\nid: GO:0000001\nname: Example activity\n'
                                'synonym: "Synonym" EXACT []\n[Term]\nid: GO:0000002\nname: A narrower term\n')
    (raw / "ec/ec2go").write_text("EC:1.2.3.4 > GO:Example activity ; GO:0000001\n")
    overlay = tmp_path / "overlay.tsv"
    overlay.write_text("subject\tpredicate\tobject\trelation_source\n")
    traits = tmp_path / "traits"
    traits.mkdir()
    path = traits / "test.yaml"
    node = dict(node_id="a", grounding="GO:0000001", label=label, xrefs=xrefs)
    text = yaml.safe_dump(dict(identifier="Example:1", causal_graphs=[dict(graph_id="g", nodes=[node])]))
    path.write_text(text)
    output = io.StringIO()
    preview.run(traits, raw, overlay, output)
    rows = list(csv.DictReader(io.StringIO(output.getvalue()), delimiter="\t"))
    assert [r["action"] for r in rows] == ([action] if action else [])
    if action:
        assert rows[0]["after"] == ("Example activity" if action == "preview" else label)
        assert "GO:0000001" in rows[0]["field"]
    assert path.read_text() == text
    assert list(traits.iterdir()) == [path]
