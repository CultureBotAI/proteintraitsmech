"""Check parser choice at the record reader, including split PyYAML installations."""

import importlib
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml


# Same class name as PyYAML's error, different identity, as on the affected wheel.
class YAMLError(Exception):
    pass


class ParserError(YAMLError):
    pass


class SplitLoader(yaml.SafeLoader):
    def get_single_node(self):
        try:
            return super().get_single_node()
        except yaml.YAMLError as exc:
            raise ParserError(str(exc)) from exc


class NullTagLoader(yaml.SafeLoader):
    def get_single_node(self):
        node = super().get_single_node()
        node.tag = None
        return node


@pytest.mark.parametrize("loader", [getattr(yaml, "CSafeLoader", None), SplitLoader, NullTagLoader, None])
def test_record_reader(loader, monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    if loader is None:
        monkeypatch.delattr(yaml, "CSafeLoader", raising=False)
    else:
        monkeypatch.setattr(yaml, "CSafeLoader", loader, raising=False)
    with patch.dict(sys.modules):
        for name in ("trait_yaml", "record_io", "audit_snippets"):
            sys.modules.pop(name, None)
        reader = importlib.import_module("trait_yaml")
        records = importlib.import_module("record_io")
        audit = importlib.import_module("audit_snippets")
    bad, good = tmp_path / "bad.yaml", tmp_path / "good.yaml"
    bad.write_text("causal_graphs: [unclosed")
    good.write_text("identifier: demo\ncausal_graphs:\n- graph_id: g\n  edges:\n"
                    "  - evidence: [{reference: ref, snippet: example}]\n")
    with pytest.raises(records.RecordError, match="does not parse"):
        records.graph_ids(bad.read_text())
    assert records.graph_ids(good.read_text()) == {"g"}
    assert reader.load_trait_yaml(good.read_text()) == yaml.safe_load(good.read_text())
    with pytest.raises(yaml.YAMLError) as original:
        yaml.safe_load(bad.read_text())
    with pytest.raises(yaml.YAMLError) as accelerated:
        reader.load_trait_yaml(bad.read_text())
    assert str(accelerated.value) == str(original.value)
    assert [row[-3:] for row in audit.iter_evidence([bad, good])] == [("ref", "example", "demo")]
    if loader is SplitLoader:
        assert records._Loader is audit._Loader is SplitLoader


def test_audit_does_not_hide_unrelated_failures(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    import audit_snippets
    import trait_yaml

    def broken(*args, **kwargs):
        raise RuntimeError("unexpected failure")

    path = tmp_path / "record.yaml"
    path.write_text("causal_graphs: []")
    monkeypatch.setattr(yaml, "load", broken)
    with pytest.raises(RuntimeError, match="unexpected failure"):
        list(audit_snippets.iter_evidence([path]))
    with pytest.raises(RuntimeError, match="unexpected failure"):
        trait_yaml.load_trait_yaml(path.read_text())
