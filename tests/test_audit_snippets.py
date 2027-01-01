"""Offline snippet audit checks with invented sources and records."""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_snippets as audit
import promote_family_drafts as promote


@pytest.fixture
def offline(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "OBO", tmp_path / "absent.obo")
    monkeypatch.setattr(audit, "TRAITS", tmp_path)
    monkeypatch.setattr(promote, "FAMILY_SNIPPETS", {})

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["audit_snippets.py", *args])
        return audit.main()

    return run


def test_config_fields_are_covered_without_the_obo():
    fields = Counter(field.partition("[")[0] for _, field, _, _ in audit.iter_config_snippets())
    minimum = Counter(mech=257, mech_res=184, det_res=271, res_drug=184,
                      extra_edges=537, protein_traits=68)
    assert fields >= minimum, minimum - fields


def test_parallel_acrr_edges_keep_distinct_predicates():
    keys = [audit.config_key(family, field, ref, text)
            for family, field, ref, text in audit.iter_config_snippets()
            if family == "ARO:3000451" and ref == "ARO:3000702"
            and "determinant" in field and "repression" in field]
    assert len(keys) == 2
    assert {key.split("|", 3)[1] for key in keys} == {
        "extra_edges[determinant-RO:0002327->repression]",
        "extra_edges[determinant-RO:0002212->repression]",
    }


def test_installed_configs_still_check_kb_sources_without_an_obo(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(audit, "TRAITS", tmp_path)
    monkeypatch.setattr(audit, "OBO", tmp_path / "missing.obo")
    monkeypatch.setattr(sys, "argv", ["audit", "--configs-only", "--max-configs", "0"])
    source = tmp_path / "invented-pf04563.yaml"
    source.write_text("identifier: Pfam:PF04563\ndefinition: Invented text.\n")
    assert audit.main() == 1
    assert "cites Pfam:PF04563" in capsys.readouterr().out


def test_config_baseline_names_the_changed_edge_without_an_obo(offline, tmp_path, capsys):
    (tmp_path / "example.yaml").write_text("identifier: Pfam:PF00001\ndefinition: good text\n")
    edges = [{"subject": "a", "object": target,
              "evidence": [{"reference": "Pfam:PF00001", "snippet": "bad | text"}]}
             for target in ("b", "c")]
    promote.FAMILY_SNIPPETS["test"] = {"extra_edges": edges}
    baseline = tmp_path / "known.json"
    args = ("--configs-only", "--config-baseline", str(baseline))
    assert offline(*args, "--update-baseline") == 0
    known = json.loads(baseline.read_text())
    assert len(known) == 2 and all(v == 1 for v in known.values())
    assert {k.split("|", 3)[1] for k in known} == {"extra_edges[a->b]", "extra_edges[a->c]"}
    assert offline(*args) == 0
    assert offline("--configs-only", "--max-configs", "1") == 1
    capsys.readouterr()

    edges[1]["evidence"][0]["snippet"] = "changed | text"
    assert offline(*args) == 1
    out = capsys.readouterr().out
    assert "1 FIXED · 1 NEW" in out
    assert re.findall(r"^  NEW +test +(\S+)", out, re.M) == ["extra_edges[a->c]"]
    assert "changed | text" in out
    for edge in edges:
        edge["evidence"][0]["snippet"] = "good text"
    assert offline("--configs-only", "--max-configs", "0") == 0


@pytest.mark.parametrize("args", [
    ("--max-configs", "0"), ("--config-baseline", "missing.json"),
    ("--configs-only", "--path", "typo"), ("--configs-only", "--max", "0"),
])
def test_unused_options_are_rejected(offline, args, capsys):
    with pytest.raises(SystemExit) as exc:
        offline(*args)
    assert exc.value.code == 2
    assert "--config" in capsys.readouterr().err


def test_term_boundaries_and_unique_ownership(offline, tmp_path, capsys):
    audit.OBO.write_text(
        "[Term]\nid: ARO:1\nname: shared phrase\nunique    phrase\nlast words\n"
        "[Typedef]\nid: ARO:9\nrelation prose\n"
        "[Term]\nid: ARO:2\nfirst words\nname: shared phrase\n"
        "[Term]\nid: ARO:3\nname: cited source\n"
    )
    assert audit._norm("unique\n  phrase") == "unique phrase"
    stanzas = audit.load_obo_stanzas()
    assert set(stanzas) == {"ARO:1", "ARO:2", "ARO:3"}
    assert stanzas["ARO:1"].endswith("unique phrase last words")
    assert stanzas["ARO:2"].startswith("first words")
    assert not any("last words first words" in body for body in stanzas.values())

    def check(*quotes):
        evidence = [{"reference": "ARO:3", "snippet": text} for text in quotes]
        graph = {"edges": [{"subject": "a", "object": "b", "evidence": evidence}]}
        (tmp_path / "sample.yaml").write_text(yaml.safe_dump({"causal_graphs": [graph]}))
        return offline("--strict"), capsys.readouterr().out

    assert check("cited\nsource")[0] == 0
    rc, out = check("unique\nphrase", "shared phrase", "last words first words")
    assert rc == 1
    assert re.search(r"misattributed .*: 1$", out, re.M)
    assert re.search(r"needs reading .*: 2$", out, re.M)
    assert "1x  ARO:3  ->  ARO:1" in out
    assert check("cited source")[0] == 0


def test_kb_lookup_checks_identity_and_normalizes_folded_text(offline, tmp_path):
    (tmp_path / "decoy-pf001.yaml").write_text("identifier: Pfam:OTHER\nlabel: unrelated\n")
    (tmp_path / "unknown.yaml").write_text(
        'identifier: "Pfam:PF001"\ndefinition: >-\n  first\n  second\n'
    )
    found = audit.load_kb_definitions({"Pfam:PF001", "Pfam:absent"})
    assert set(found) == {"Pfam:PF001"}
    assert "first second" in found["Pfam:PF001"]
