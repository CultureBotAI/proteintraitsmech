"""Verify Pfam inventory and legacy cohort selection for the plant registry continuation."""

from collections import Counter
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import select_plant_carbon_registry_cohort as selector  # noqa: E402


def test_pfam_families_are_distinct_from_clans_and_other_providers(monkeypatch):
    paths = ["data/traits/sequence/family/pfam/photo-rc-pf00124.yaml",
             "data/traits/sequence/homologous_superfamily/pfam/clan-cl0124.yaml",
             "data/traits/sequence/domain/interpro/example-ipr000124.yaml"]
    monkeypatch.setattr(selector, "git", lambda *args: "\n".join(paths).encode())
    assert selector.record_paths({"Pfam:PF00124"}, "Pfam") == {"Pfam:PF00124": paths[0]}
    assert selector.ACCESSION["Pfam"].fullmatch("Pfam:PF00124")
    assert not selector.ACCESSION["Pfam"].fullmatch("Pfam:CL0124")
    assert not selector.ACCESSION["Pfam"].fullmatch("InterPro:IPR000124")


def test_report_separates_first_examples_from_missing_matching_carriers(monkeypatch):
    rows = [("Pfam:PF00001", "already_sequence_backed", 2, None, "p", "path1"),
            ("Pfam:PF00002", "candidate", 1, "p", "p", "path2"),
            ("Pfam:PF00003", "no_matching_legacy_carrier", 0, None, "p", "path3"),
            ("Pfam:PF00004", "no_matching_legacy_carrier", 3, None, "p", "path4")]

    def inventory(profiles, trait, provider):
        assert provider == "Pfam"
        return rows, Counter(r[1] for r in rows)

    monkeypatch.setattr(selector, "inventory", inventory)
    report, counts = selector.pfam_inventory(None)
    assert report == rows
    assert counts["no_matching_legacy_carrier"] == 2
    assert counts["no_canonical_example"] == 1
    manifest, counts = selector.select(None, provider="Pfam")
    assert manifest == [("Pfam:PF00002", "p", "path2")]
    assert counts["selected_traits"] == counts["selected_proteins"] == 1
