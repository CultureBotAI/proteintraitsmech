"""Keep the published InterPro address across the IPR061984 spelling correction."""

import gzip
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_docs_index  # noqa: E402
import seed_interpro  # noqa: E402


RECORD = Path("sequence/domain/interpro/lrc39-n-terminal-domin-ipr061984.yaml")
PREVIOUS = "LRC39, N-terminal domin"
CURRENT = "LRC39, N-terminal domain"


def test_existing_interpro_address_displays_the_current_name():
    record = build_docs_index.load_record(ROOT / "data/traits" / RECORD)
    assert record["id"] == "InterPro:IPR061984"
    assert record["label"] == CURRENT
    assert any(PREVIOUS in event["changes"] for event in record["history"])


@pytest.mark.parametrize("name", [PREVIOUS, CURRENT])
def test_interpro_seed_keeps_the_published_path(tmp_path, monkeypatch, name):
    source = tmp_path / "interpro.xml.gz"
    tree = tmp_path / "tree.txt"
    tree.touch()
    with gzip.open(source, "wt") as stream:
        stream.write(f'<entries><interpro id="IPR061984" type="Domain">'
                     f'<name>{name}</name></interpro></entries>')
    monkeypatch.setattr(seed_interpro, "XML_GZ", source)
    monkeypatch.setattr(seed_interpro, "TREE", tree)
    monkeypatch.setattr(seed_interpro, "INTERPRO2GO", tmp_path / "interpro2go")
    monkeypatch.setattr(seed_interpro, "TRAITS_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["seed_interpro", "--apply"])
    assert seed_interpro.main() == 0
    assert list(tmp_path.rglob("*.yaml")) == [tmp_path / RECORD]
    assert yaml.safe_load((tmp_path / RECORD).read_text())["label"] == CURRENT
