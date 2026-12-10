"""Enolase registry merging uses protein IDs and retains the hashed JSONL bytes."""

from pathlib import Path
import subprocess
import sys

import pytest

ADHOC = Path(__file__).resolve().parents[1] / "scripts" / "adhoc"
sys.path.insert(0, str(ADHOC))
from merge_enolase_control_registry import merged_registry  # noqa: E402

ENO1 = b'{"protein_id":"UniProtKB:P06733"}\n'
ENO2 = b'{"protein_id":"UniProtKB:P09104","protein_label":"Gamma-enolase"}\n'
ISOFORM = b'{"isoform":"2","protein_id":"UniProtKB:Q7L5Y1-2"}\n'


@pytest.mark.parametrize("existing_eno2", [False, True])
def test_merge_orders_by_id_and_keeps_original_rows(tmp_path, existing_eno2):
    registry, reference = tmp_path / "registry.jsonl", tmp_path / "reference.jsonl"
    registry.write_bytes(ENO1 + (ENO2 if existing_eno2 else b"") + ISOFORM)
    reference.write_bytes(ENO2)

    assert merged_registry(registry, reference) == ENO1 + ENO2 + ISOFORM


@pytest.mark.parametrize(
    ("primary", "extra", "message"),
    [
        (ISOFORM + ENO1, ENO2, "out-of-order"),
        (ENO1, ISOFORM + ENO2, "out-of-order"),
        (ENO2 + ENO2, ENO2, "duplicate"),
        (ENO1, ENO2 + ENO2, "duplicate"),
        (ENO1, ENO2.rstrip(), "noncanonical"),
    ],
)
def test_invalid_inputs_are_rejected(tmp_path, primary, extra, message):
    registry, reference = tmp_path / "registry.jsonl", tmp_path / "reference.jsonl"
    registry.write_bytes(primary)
    reference.write_bytes(extra)
    with pytest.raises(ValueError, match=message):
        merged_registry(registry, reference)


def test_cli_reports_conflicting_eno2_without_partial_output(tmp_path):
    registry, reference = tmp_path / "registry.jsonl", tmp_path / "reference.jsonl"
    registry.write_bytes(ENO1 + ENO2 + ISOFORM)
    reference.write_bytes(ENO2.replace(b"Gamma-enolase", b"Different label"))
    result = subprocess.run(
        [
            sys.executable,
            ADHOC / "merge_enolase_control_registry.py",
            "--registry",
            registry,
            "--reference",
            reference,
        ],
        capture_output=True,
    )
    assert result.returncode == 1
    assert result.stdout == b""
    assert b"conflicting registry rows for UniProtKB:P09104" in result.stderr
