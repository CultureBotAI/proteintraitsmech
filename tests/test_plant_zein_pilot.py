"""Plant-only reference membership, coordinate and sequence-hash counts for the #1569 pilot."""

import csv
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import plant_zein_pilot as pilot  # noqa: E402


def write_source(path, rows):
    with path.open("w", newline="") as out:
        writer = csv.writer(out, delimiter="\t")
        writer.writerows([pilot.COLUMNS, *rows])


def row(accession, reviewed, ref, seq):
    return [accession, reviewed, "4558", ref, "1", "", str(len(seq)), seq]


def hit(pid, start, end):
    return SimpleNamespace(target_name="UniProtKB:" + pid, alignment_from=start, alignment_to=end,
                           line_number=3, as_dict=lambda: {"domain_score_bits": "50"})


def test_baseline_and_unique_additions(tmp_path):
    path = tmp_path / "source.tsv"
    write_source(path, [row("P00001", "reviewed", "", "MAAA"),
                        row("Q00001", "unreviewed", "UP000000768: Chromosome 3", "MAAA"),
                        row("Q00002", "unreviewed", "UP000000768: Chromosome 5", "MKKK")])
    targets = pilot.read_targets(path, "sorghum")
    _, result = pilot.results([hit("P00001", 1, 4), hit("Q00001", 1, 2), hit("Q00001", 3, 4),
                               hit("Q00002", 1, 4)], targets)
    assert result["reference_proteome_targets"] == 2
    assert result["targets"] == 3
    assert result["reviewed_trait_accession_pairs"] == 1
    assert result["additional_unreviewed_trait_accession_pairs"] == 2
    assert result["additional_unreviewed_hit_sequence_hashes_vs_all_reviewed_species_targets"] == 1
    assert result["newly_covered_traits_vs_same_species_reviewed"] == 0
    assert result["alignments"] == {"reviewed": 1, "unreviewed": 3}
    with pytest.raises(ValueError, match="duplicate native"):
        pilot.results([hit("P00001", 1, 4)] * 2, targets)


@pytest.mark.parametrize("field,value", [(1, "unknown"), (2, "4577"), (3, "UP000007305"),
                                          (4, "0"), (5, "unknown"), (6, "6"), (7, "12??")])
def test_unreviewed_target_identity(tmp_path, field, value):
    path = tmp_path / "source.tsv"
    invalid = row(pilot.CONTROL, "unreviewed", "UP000000768: Chromosome 5", "MKKK")
    invalid[field] = value
    write_source(path, [invalid])
    with pytest.raises(ValueError):
        pilot.read_targets(path, "canary")


def test_control_cannot_imply_a_new_trait_or_reviewed_baseline(tmp_path):
    path = tmp_path / "source.tsv"
    one = row(pilot.CONTROL, "unreviewed", "UP000000768: Chromosome 5", "MKKK")
    write_source(path, [one])
    _, counts = pilot.results([hit(pilot.CONTROL, 1, 4)], pilot.read_targets(path, "canary"))
    assert counts["newly_covered_traits_vs_same_species_reviewed"] is None
    assert counts["additional_unreviewed_trait_accession_pairs"] is None
    assert counts["additional_unreviewed_hit_sequence_hashes_vs_all_reviewed_species_targets"] is None
    assert counts["observed_unreviewed_hit_accessions"] == 1
    assert counts["observed_unreviewed_hit_sequence_hashes"] == 1
    write_source(path, [one, one])
    with pytest.raises(ValueError, match="duplicate target"):
        pilot.read_targets(path, "canary")
