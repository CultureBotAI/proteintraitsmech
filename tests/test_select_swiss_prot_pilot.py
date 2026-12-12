"""Regression tests for the deterministic Swiss-Prot pilot selector (#1569)."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/select_swiss_prot_pilot.py"
sys.path.insert(0, str(SCRIPT.parent))
import select_swiss_prot_pilot as selector  # noqa: E402

SAMPLES = [
    (">sp|P06733|ENO1_HUMAN Alpha-enolase OS=Homo sapiens OX=9606 GN=ENO 1 PE=1 SV=2", "MSK"),
    (">sp|P09104|ENO2_HUMAN Gamma-enolase OS=Homo sapiens OX=9606 GN=ENO2 PE=1 SV=3", "MSI"),
    (
        ">sp|O77206|LUCIF_LINPO Luciferase (Fragment) OS=Lingulodinium polyedra OX=160621 PE=1 SV=1",
        "MSET",
    ),
]


def fasta(entries):
    return "".join(f"{header}\n{sequence}\n" for header, sequence in entries).encode()


def run(path, out, entries=3, residues=10, size=2, digest=None):
    pin = digest or hashlib.sha256(path.read_bytes()).hexdigest()
    args = argparse.Namespace(
        input=path,
        input_sha256=pin,
        release="2026_03",
        source_scope="control",
        expected_entries=entries,
        expected_residues=residues,
        size=size,
        output_dir=out,
        seed=selector.DEFAULT_SEED,
    )
    # The checked-in CLI only permits real, pinned source bytes. Register each miniature
    # synthetic input inside this test process to exercise the same parsing/writing path.
    with patch.dict(selector.SOURCE_PINS, {("2026_03", "control", pin): (entries, residues)}):
        try:
            selector.write_cohort(args)
        except ValueError as exc:
            return subprocess.CompletedProcess([], 1, "", str(exc))
    return subprocess.CompletedProcess([], 0, "", "")


def test_diverse_reproducible_cohort_and_digests(tmp_path):
    outputs = []
    for idx, entries in enumerate((SAMPLES, list(reversed(SAMPLES)))):
        source = tmp_path / f"source{idx}"
        raw = fasta(entries)
        source.write_bytes(raw if idx == 0 else gzip.compress(raw))
        output = tmp_path / f"out{idx}"
        result = run(source, output)
        assert result.returncode == 0, result.stderr
        manifest = json.loads((output / "manifest.json").read_bytes())
        assert manifest["source"] == {"entries": 3, "residues": 10, "taxa": 2, "fragments": 1}
        assert manifest["cohort"]["taxa"] == manifest["cohort"]["entries"] == 2
        assert manifest["cohort"]["fragments"] == 1
        assert manifest["source_scope"] == "control" and manifest["complete_input"] is False
        assert (
            manifest["algorithm"] == selector.ALGORITHM
            and manifest["seed"] == selector.DEFAULT_SEED
        )
        assert manifest["input_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
        products = {name: (output / name).read_bytes() for name in manifest["outputs"]}
        assert {k: hashlib.sha256(v).hexdigest() for k, v in products.items()} == manifest[
            "outputs"
        ]
        rows = [json.loads(line) for line in products["protein_registry.jsonl"].splitlines()]
        assert [row["protein_id"] for row in rows] == sorted(row["protein_id"] for row in rows)
        assert all(row["reviewed"] and row["uniprot_release"] == "2026_03" for row in rows)
        assert (
            products["targets.fasta"]
            == "".join(f">{row['protein_id']}\n{row['sequence']}\n" for row in rows).encode()
        )
        assert b"UniProtKB:O77206\ttrue\n" in products["fragments.tsv"]
        assert run(source, output).returncode != 0
        outputs.append(products)
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("duplicate", "duplicate primary accession"),
        ("unreviewed", "invalid reviewed"),
        ("isoform", "invalid reviewed"),
        ("digest", "SHA-256"),
        ("counts", "source counts"),
        ("invalid_sequence", "invalid sequence"),
        ("missing_sequence", "invalid sequence"),
        ("oversized", "requested"),
    ],
)
def test_fails_without_partial_output(tmp_path, mutation, message):
    source = tmp_path / "source"
    raw = fasta(SAMPLES)
    if mutation == "duplicate":
        raw += fasta(SAMPLES[:1])
    elif mutation == "unreviewed":
        raw = raw.replace(b">sp|", b">tr|", 1)
    elif mutation == "isoform":
        raw = raw.replace(b"P06733|", b"P06733-2|", 1)
    elif mutation == "invalid_sequence":
        raw = raw.replace(b"MSK", b"M3K")
    elif mutation == "missing_sequence":
        raw = raw.replace(b"MSK\n", b"")
    source.write_bytes(raw)
    out = tmp_path / "output"
    result = run(
        source,
        out,
        entries=4 if mutation == "counts" else 3,
        size=4 if mutation == "oversized" else 2,
        digest="0" * 64 if mutation == "digest" else None,
    )
    assert result.returncode != 0 and message in result.stderr
    assert not out.exists()


def test_complete_projection_is_ordered_and_lossless(tmp_path):
    source = tmp_path / "source"
    source.write_bytes(fasta(list(reversed(SAMPLES))))
    output = tmp_path / "complete"
    result = run(source, output, size=len(SAMPLES))
    assert result.returncode == 0, result.stderr
    rows = [
        json.loads(line) for line in (output / "protein_registry.jsonl").read_bytes().splitlines()
    ]
    assert [(row["protein_id"], row["sequence"]) for row in rows] == sorted(
        ("UniProtKB:" + header.split("|")[1], sequence) for header, sequence in SAMPLES
    )
    manifest = json.loads((output / "manifest.json").read_bytes())
    assert manifest["source"] == {key: manifest["cohort"][key] for key in manifest["source"]}

    assert manifest["source_scope"] == "control" and manifest["complete_input"] is True
    assert manifest["algorithm"] == "all-accessions-sorted-v1" and manifest["seed"] is None


@pytest.mark.parametrize(
    ("release", "scope", "digest", "entries", "residues"),
    [
        ("2026_04", "release", selector.RELEASE_2026_03, 575748, 209017843),
        (
            "2026_04",
            "control",
            "a92b37165ccc002665f75c402d82ea199a6292109fceb371a5a68351cf9f6106",
            1,
            1241,
        ),
        (
            "2026_03",
            "release",
            "a92b37165ccc002665f75c402d82ea199a6292109fceb371a5a68351cf9f6106",
            1,
            1241,
        ),
        ("2026_03", "control", selector.RELEASE_2026_03, 575748, 209017843),
        ("2026_03", "release", selector.RELEASE_2026_03, 575747, 209017843),
    ],
)
def test_cli_rejects_relabeled_or_cross_scope_source(
    tmp_path, release, scope, digest, entries, residues
):
    out = tmp_path / "out"
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--input",
            str(tmp_path / "unopened"),
            "--input-sha256",
            digest,
            "--release",
            release,
            "--source-scope",
            scope,
            "--expected-entries",
            str(entries),
            "--expected-residues",
            str(residues),
            "--size",
            "1",
            "--output-dir",
            str(out),
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode and "registered input pin" in result.stderr
    assert not out.exists()
