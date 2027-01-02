"""Reader-facing Pfam labels and their source history (#1853)."""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_docs_index  # noqa: E402
import seed_pfam  # noqa: E402


SOURCE_LABEL = "LRC39 N-terminal domin"
DISPLAY_LABEL = "LRC39 N-terminal domain"


def test_pf30666_page_preserves_the_source_spelling_in_history():
    path = ROOT / "data/traits/sequence/domain/pfam/lrc39-n-pf30666.yaml"
    record = build_docs_index.load_record(path)
    assert record["label"] == DISPLAY_LABEL
    assert any(SOURCE_LABEL in event["changes"] for event in record["history"])


def test_pfam_seed_corrects_only_the_known_description():
    for accession, description, expected in (
        ("PF30666", SOURCE_LABEL, DISPLAY_LABEL),
        ("PF30666", "Updated source description", "Updated source description"),
        ("PF00001", SOURCE_LABEL, SOURCE_LABEL),
    ):
        text = seed_pfam.build_yaml(accession, "LRC39_N", description, "", "Domain",
                                   "SEQUENCE", "SEQ_DOMAIN", [], None)
        record = yaml.safe_load(text)
        assert record["label"] == expected
        assert record["definition"].startswith(expected + ".")
