"""Control comparison and native result replay using only synthetic scan output."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adhoc import verify_pfam_isa_control as verify  # noqa: E402
from test_scan_pfam_isa import ACCESSION, _case  # noqa: E402


def test_expected_case_members_and_intervals():
    _, canary = verify.control("canary")
    assert canary == {("PF00113.29", "UniProtKB:P06733"): [(143, 430, "497.3")]}
    targets, panel = verify.control("panel")
    assert len(targets) == 5 and len(panel) == 10
    assert sum(len(domains) for domains in panel.values()) == 4
    assert sum(not domains for domains in panel.values()) == 6
    targets, luciferase = verify.control("luciferase")
    assert list(targets) == ["UniProtKB:O77206"]
    assert [pair[:2] for pair in luciferase["PF10285.15", "UniProtKB:O77206"]] == [
        (191, 486), (568, 863), (944, 1239),
    ]


def test_control_replays_bounds_score_and_installed_index(tmp_path, monkeypatch):
    output = tmp_path / "test-generation"
    _case(tmp_path, monkeypatch)(output, "--apply")
    pid = "UniProtKB:P00001"
    pins = {pid: (1, hashlib.sha256(b"A" * 20).hexdigest())}
    wanted = {(ACCESSION, pid): [(2, 7, "22.0")]}
    monkeypatch.setattr(verify, "control", lambda _: (pins, wanted))
    summary = verify.verify_control("synthetic", output)
    assert summary["run_id"] == json.loads((output / "manifest.json").read_bytes())["run_id"]
    assert summary["occurrence_ids"] == [verify.rows(output / "index.jsonl.gz")[0]["occurrence_id"]]
    wanted[ACCESSION, pid] = [(2, 7, "20.0")]
    with pytest.raises(ValueError, match="domain bits"):
        verify.verify_control("synthetic", output)
    wanted[ACCESSION, pid] = [(2, 7, "22.0")]
    (output / "index.jsonl.gz").write_bytes(b"bad")
    with pytest.raises(ValueError, match="reconstruction"):
        verify.verify_control("synthetic", output)


def test_zein_control_pins_one_family_pair_and_two_model_spans():
    pins, expected = verify.control("zein")
    pid = "UniProtKB:P02859"
    assert pins == {pid: (1, "71873aff92383572461c6a58978c671f5de9ff32bbbac1b2c0b736c6ecfbc41f")}
    assert expected == {("PF01559.22", pid): [(23, 146, "172.9", 1, 133),
                                               (147, 234, "124.4", 159, 246)]}


def test_zein_control_rejects_different_installed_cohort(tmp_path, monkeypatch):
    output = tmp_path / "other-control"
    _case(tmp_path, monkeypatch)(output, "--apply")
    with pytest.raises(ValueError, match="frozen sequence identity"):
        verify.verify_control("zein", output)
