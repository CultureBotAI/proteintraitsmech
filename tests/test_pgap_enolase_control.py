"""Regression checks for the single-profile and full PGAP enolase inventory."""

import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
from adhoc import run_pgap_enolase_control as control  # noqa: E402

NATIVE = b"Query: eno [M=425]\nAccession: TIGR01060.2\n//\n"


@pytest.mark.parametrize(
    "main",
    [
        NATIVE.replace(b"//\n", b"") + b"[ok]\n",
        NATIVE + NATIVE + b"[ok]\n",
        NATIVE.replace(b"TIGR01060.2", b"OTHER") + b"[ok]\n",
        NATIVE,
        NATIVE + b"[ok]\nextra\n",
    ],
)
def test_native_inventory_rejects_missing_duplicate_or_incomplete_queries(main):
    with pytest.raises(ValueError):
        control.query_inventory(io.BytesIO(main), 1)


def test_one_completed_enolase_profile_cannot_stand_for_the_full_library():
    assert control.query_inventory(io.BytesIO(NATIVE + b"[ok]\n"), 1) == ["TIGR01060.2"]
    with pytest.raises(ValueError, match="18950 complete PGAP"):
        control.query_inventory(io.BytesIO(NATIVE + b"[ok]\n"), 18950)


@pytest.mark.parametrize("mode", ["single", "full"])
def test_process_failure_blocks_publication_even_after_complete_native_inventory(
    tmp_path, monkeypatch, mode
):
    source = tmp_path / "profiles"
    source.write_bytes(b"test model bytes; not a tar archive")
    monkeypatch.setitem(control.SOURCES, mode, (hashlib.sha256(source.read_bytes()).hexdigest(), 1))
    fasta = tmp_path / "targets.fasta"
    fasta.write_bytes(b">test\nPEPTIDE\n")
    monkeypatch.setattr(control, "FASTA_SHA256", hashlib.sha256(fasta.read_bytes()).hexdigest())
    search = tmp_path / "hmmsearch"
    search.write_text(
        f"#!{sys.executable}\nimport sys\nsys.stdin.buffer.read()\n"
        f"sys.stdout.buffer.write({NATIVE + b'[ok]'!r} + bytes([10]))\n"
        f"sys.exit({1 if mode == 'single' else 0})\n"
    )
    search.chmod(0o700)
    with pytest.raises(ValueError, match="stream or hmmsearch failed"):
        control.run(mode, search, source, fasta, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_rejects_partial_archive_even_with_the_right_profile_name(tmp_path):
    source = tmp_path / "hmm_PGAP.HMM.tgz"
    info = tarfile.TarInfo("hmm_PGAP/TIGR01060.2.HMM")
    raw = b"HMMER3/f\nNAME eno\nACC TIGR01060.2\nLENG 425\n//\n"
    info.size = len(raw)
    with tarfile.open(source, "w:gz") as tar:
        tar.addfile(info, io.BytesIO(raw))
    with (REPO / "data/grounding/protein_registry.jsonl").open() as registry:
        row = next(
            json.loads(line) for line in registry if '"protein_id":"UniProtKB:P06733"' in line
        )
    fasta = tmp_path / "targets.fasta"
    fasta.write_bytes(f">{row['protein_id']}\n{row['sequence']}\n".encode("ascii"))
    assert hashlib.sha256(fasta.read_bytes()).hexdigest() == control.FASTA_SHA256
    with pytest.raises(ValueError, match="differs from release SHA-256"):
        control.run("full", tmp_path / "unused-hmmsearch", source, fasta, tmp_path / "output")
    assert not (tmp_path / "output").exists()
