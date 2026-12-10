"""Historical TIGRFAMs migration scope and text preservation (#1445)."""

from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import repair_tigrfams_attribution as repair  # noqa: E402


def test_only_two_metadata_fields_change():
    before = (
        "identifier: NCBIfam:TIGR01060\n"
        "definition: |\n  Preserved text with license: US Government public domain\n"
        "canonical_examples:\n  - protein_id: UniProtKB:P09104\n"
        "license: US Government public domain\n# Keep the original comment\n"
    )
    after = repair.corrected(before)
    old, new = yaml.safe_load(before), yaml.safe_load(after)
    assert new.pop("source_attribution") == repair.TIGRFAMS_ATTRIBUTION
    assert new.pop("license") == repair.TIGRFAMS_LICENSE
    old.pop("license")
    assert new == old
    assert after.replace(repair.NEW_LICENSE + "\n" + repair.CREDIT,
                         repair.OLD_LICENSE) == before
    assert repair.corrected(after) == after


@pytest.mark.parametrize("label", [
    "license: CC-BY-4.0",
    repair.OLD_LICENSE + "\n" + repair.OLD_LICENSE,
    repair.OLD_LICENSE + "\nsource_attribution: Existing curatorial credit",
])
def test_refuses_ambiguous_or_curated_terms(label):
    with pytest.raises(ValueError, match="Inspect"):
        repair.corrected(label + "\n")


def test_inventory_requires_matching_primary_ids_and_complete_coverage(tmp_path):
    records = tmp_path / "function/protein_family/ncbifam"
    records.mkdir(parents=True)
    control = records / "renamed.yaml"
    control.write_text("identifier: NCBIfam:TIGR01060\n")
    (records / "related-tigr01060.yaml").write_text(
        "identifier: NCBIfam:NF123456\nxrefs:\n  - NCBIfam:TIGR01060\n")
    (records / "later-model.yaml").write_text("identifier: NCBIfam:TIGR99999\n")
    assert repair.inventory(tmp_path, {"TIGR01060"}) == {"TIGR01060": control}
    with pytest.raises(ValueError, match="Missing"):
        repair.inventory(tmp_path, {"TIGR01060", "TIGR01061"})
    (records / "copy.yaml").write_text(control.read_text())
    with pytest.raises(ValueError, match="Duplicate"):
        repair.inventory(tmp_path, {"TIGR01060"})


def test_rejects_changed_original_table(tmp_path: Path):
    table = tmp_path / "hmm_PGAP.tsv"
    table.write_text("#ncbi_accession\tsource\nTIGR01060.2\tJCVI\n")
    with pytest.raises(ValueError, match="SHA-256"):
        repair.historical_accessions(table)
