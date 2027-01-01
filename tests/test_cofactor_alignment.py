import importlib
import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
align = importlib.import_module("seed_cofactor_alignment")


@pytest.mark.parametrize("number,symbol,alias", [
    ("33336", "La", "lanthanum"),
    ("33382", "Lu", "lutetium"),
])
def test_category_is_provenance_only(number, symbol, alias):
    inputs = {"cofactor_id": alias, "category": "metals"}
    fresh = align.build_aligned(number, symbol, {}, inputs)
    saved = align.OUT_DIR / f"{symbol.lower()}-chebi{number}.yaml"
    for text in (fresh, saved.read_text()):
        record = yaml.safe_load(text)
        assert [s["synonym_text"] for s in record["synonyms"]] == [alias]
        assert "MicroGrowAgents" in record["definition_source"]
        assert "metals" in record["definition_source"]
