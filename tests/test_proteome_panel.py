"""Offline safety and identity checks for the UniProt reference panel (#1569)."""

import csv
from dataclasses import replace
import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adhoc import prepare_proteome_panel as panel  # noqa: E402

SP = ">sp|P12345|A_YEAST Alpha OS=Yeast OX=559292 PE=1 SV=2\nMST\n"
ALT = ">sp|P12345-2|A_YEAST Isoform of P12345, Beta OS=Yeast OX=559292\nMS\n"
TR = ">tr|A0A123|B_YEAST Gamma (Fragment) OS=Yeast OX=559292 PE=4 SV=1\nMST\n"
CANONICAL = panel.YEAST + "_559292.fasta.gz"
EXTRA = panel.YEAST + "_559292_additional.fasta.gz"


def source(root, name, text):
    raw = gzip.compress(text.encode(), mtime=0)
    (root / name).write_bytes(raw)
    return panel.Source(
        "https://example.org/" + name,
        text.count(">"),
        hashlib.md5(raw, usedforsecurity=False).hexdigest(),
        hashlib.sha256(raw).hexdigest(),
    )


def test_source_contract():
    inputs = panel.sources()
    assert len(inputs) == 16
    assert set(s.group for s in inputs) == set(panel.PANEL) | {"Swiss-Prot"}
    assert [s.name for s in panel.sources(True)] == [panel.SWISS, CANONICAL, EXTRA]
    assert all(s.url.startswith("https://ftp.uniprot.org/") for s in inputs)
    assert sum(s.count for s in inputs if s.name == panel.SWISS) == 576073


def test_union_preserves_accessions_and_provenance(tmp_path):
    inputs = [
        source(tmp_path, panel.SWISS, SP),
        source(tmp_path, CANONICAL, TR + SP),
        source(tmp_path, EXTRA, ALT),
    ]
    dest = tmp_path / "panel"
    actual = panel.generate(inputs, tmp_path, dest)
    assert actual["totals"]["repeated_accessions"] == 1
    assert actual["totals"]["isoform_ids"] == 1
    assert actual["totals"]["unique_sequences"] == 2
    assert actual["totals"]["accessions"] == 3
    assert actual["totals"]["fragments"] == 1
    unique = ">UniProtKB:P12345\nMST\n>UniProtKB:P12345-2\nMS\n"
    assert (dest / "unique.fasta").read_text() == unique
    assert (dest / "targets.fasta").read_text() == ">UniProtKB:A0A123\nMST\n" + unique
    with (dest / "accessions.tsv").open() as fh:
        tr, sp, alt = list(csv.DictReader(fh, delimiter="\t"))
    assert sp["source_files"] == panel.SWISS + "," + CANONICAL
    assert tr["representative_id"] == sp["protein_id"]
    assert tr["database"] == "tr" and sp["database"] == "sp"
    assert alt["sequence_version"] == "" and sp["sequence_version"] == "2"
    assert panel.generate(inputs, tmp_path, dest, verify=True) == actual
    with pytest.raises(ValueError, match="fresh"):
        panel.generate(inputs, tmp_path, dest)
    (dest / "unique.fasta").write_text("changed")
    forged = json.loads((dest / "manifest.json").read_text())
    forged["sha256"]["unique.fasta"] = panel.digest(dest / "unique.fasta")
    (dest / "manifest.json").write_text(json.dumps(forged))
    with pytest.raises(ValueError, match="replay differs"):
        panel.generate(inputs, tmp_path, dest, verify=True)


@pytest.mark.parametrize(
    "bad",
    [
        SP.replace("MST", "MAT"),
        SP.replace("SV=2", "SV=1"),
        SP.replace("sp|", "tr|"),
        SP.replace("559292", "12345"),
        SP + SP,
        SP.replace("MST", "MS*"),
    ],
)
def test_bad_inputs_never_publish(tmp_path, bad):
    inputs = [source(tmp_path, panel.SWISS, SP), source(tmp_path, CANONICAL, bad)]
    with pytest.raises(ValueError):
        panel.generate(inputs, tmp_path, tmp_path / "panel")
    assert not (tmp_path / "panel").exists()


@pytest.mark.parametrize("reverse", [False, True])
def test_source_specific_fragment_status(tmp_path, reverse):
    # #1839. A shared accession may only have a marker in Swiss-Prot.
    marked = SP.replace(" OS=", " (Fragments) OS=")
    inputs = [source(tmp_path, panel.SWISS, marked), source(tmp_path, CANONICAL, SP)]
    if reverse:
        inputs.reverse()
    dest = tmp_path / "panel"
    result = panel.generate(inputs, tmp_path, dest)
    assert result["totals"]["fragment_marker_differences"] == 1
    assert result["totals"]["fragments"] == 1
    with (dest / "accessions.tsv").open() as fh:
        (row,) = csv.DictReader(fh, delimiter="\t")
    assert row["fragment_files"] == panel.SWISS
    assert row["fragment"] == "1"
    assert set(row["source_files"].split(",")) == {panel.SWISS, CANONICAL}


def test_truncated_wrong_or_changed_input(tmp_path):
    item = source(tmp_path, panel.SWISS, SP)
    with pytest.raises(ValueError, match="count mismatch"):
        panel.collect([replace(item, count=2)], tmp_path)
    with pytest.raises(ValueError, match="checksum mismatch"):
        panel.acquire([replace(item, md5="0" * 32)], tmp_path)
    (tmp_path / item.name).write_bytes(b"bad")
    with pytest.raises(ValueError, match="checksum mismatch"):
        panel.collect([item], tmp_path)
