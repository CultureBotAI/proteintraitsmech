"""Completeness stamp of the UniProt residue frame (issue #1070). Offline."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "scripts" / "fetch_residue_frame.py"
sys.path.insert(0, str(REPO / "scripts"))
SPEC = importlib.util.spec_from_file_location("fetch_residue_frame", SCRIPT)
assert SPEC and SPEC.loader
R = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = R
SPEC.loader.exec_module(R)
from residue_coordinates import frame_feature  # noqa: E402

ENTRIES = [
    {"primaryAccession": f"P0000{n}", "sequence": {"value": "MAAA"}, "features": []}
    for n in range(3)
]


def _run(tmp_path, monkeypatch, *extra, total=3, fail=False):
    def get(url, tries=4):
        if fail:
            return None, ""
        return {"results": ENTRIES, "total": total}, ""

    out = tmp_path / "residue.json"
    monkeypatch.setattr(R, "_get", get)
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: "2026_03")
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--query", "q", "--out", str(out),
                                    "--apply", *extra])
    return R.main(), out


def _stamp(path):
    return json.loads(path.read_text())["_meta"]["completeness"]


def test_a_query_paginated_to_its_end_is_complete(tmp_path, monkeypatch, capsys):
    status, out = _run(tmp_path, monkeypatch)
    assert status == 0
    stamp = _stamp(out)
    assert stamp["complete"] is True and stamp["queries"] == ["q"]
    assert stamp["truncated_queries"] == [] and stamp["incomplete_queries"] == []
    blob = json.loads(out.read_text())
    assert blob["_meta"]["schema"] == 1
    assert blob["_meta"]["feature_schema_version"] == 2
    assert f"content sha256 {R.sidecar.content_sha256(blob)}" in capsys.readouterr().out


def test_a_limit_canary_is_stamped_incomplete(tmp_path, monkeypatch):
    status, out = _run(tmp_path, monkeypatch, "--limit", "2")
    assert status == 0
    stamp = _stamp(out)
    assert stamp["complete"] is False and stamp["truncated_queries"] == ["q"]
    assert len(json.loads(out.read_text())["proteins"]) == 2


def test_a_cap_equal_to_the_reported_total_is_not_truncation(tmp_path, monkeypatch):
    status, out = _run(tmp_path, monkeypatch, "--limit", "3", total=3)
    assert status == 0 and _stamp(out)["complete"] is True


def test_a_cap_without_a_reported_total_counts_as_truncation(tmp_path, monkeypatch):
    status, out = _run(tmp_path, monkeypatch, "--limit", "3", total=None)
    assert status == 0 and _stamp(out)["complete"] is False


def test_an_aborted_query_written_with_allow_partial_is_incomplete(tmp_path, monkeypatch):
    status, out = _run(tmp_path, monkeypatch, "--allow-partial", fail=True)
    assert status == 0
    stamp = _stamp(out)
    assert stamp["complete"] is False and stamp["incomplete_queries"] == ["q"]


def test_fetch_residue_frame_parser_refuses_abbreviations(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["fetch_residue_frame.py", "--app"])
    with pytest.raises(SystemExit):
        R.main()


# ------------------------------------------------ top-up-only inheritance (#1108)


def test_top_up_dry_run_plans_missing_accessions_offline(tmp_path, monkeypatch, capsys):
    out = tmp_path / "residue.json"
    original = json.dumps(R.sidecar.wrap("proteins", {}, "UniProt", "2026_02"))
    out.write_text(original)
    monkeypatch.setattr(R, "corpus_exemplars_missing", lambda frame, absent: ["P00001"])
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: pytest.fail("dry-run release lookup"))
    monkeypatch.setattr(R, "_get", lambda *args: pytest.fail("dry-run feature lookup"))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--top-up", "--out", str(out)])
    assert R.main() == 0
    assert out.read_text() == original
    assert "top-up would fetch 1 exemplar" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("previous", "expected"),
    [
        (None, None),  # every real frame built before the marker: stays unstamped
        ({"complete": True, "queries": ["q"], "incomplete_queries": [],
          "truncated_queries": []}, True),
        ({"complete": False, "queries": ["q"], "incomplete_queries": [],
          "truncated_queries": ["q"]}, False),
    ],
)
def test_top_up_alone_inherits_the_stamp_and_keeps_unstamped_frames_unstamped(
    tmp_path, monkeypatch, previous, expected
):
    out = tmp_path / "residue.json"
    blob = R.sidecar.wrap("proteins", {"P00000": {"seq": "MAAA", "ft": []}}, "UniProt",
                          "2026_03", previous)
    blob["_meta"]["absent"] = ["Q99999"]
    out.write_text(json.dumps(blob))
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: pytest.fail("no accessions to look up"))
    monkeypatch.setattr(R, "corpus_exemplars_missing", lambda frame, absent=None: [])
    monkeypatch.setattr(R, "_get", lambda *a, **k: pytest.fail("top-up of nothing is offline"))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--top-up", "--out", str(out), "--apply"])
    assert R.main() == 0
    meta = json.loads(out.read_text())["_meta"]
    assert meta["release"] == "2026_03"
    if expected is None:
        assert "completeness" not in meta
    else:
        assert meta["completeness"]["complete"] is expected
        assert meta["completeness"]["queries"] == ["q"]
        assert meta["completeness"]["truncated_queries"] == previous["truncated_queries"]
    assert meta["absent"] == ["Q99999"]


@pytest.mark.parametrize(("cached", "current", "extra", "expected_status", "expected_release"), [
    ("2026_02", "2026_02", [], 0, "2026_02"),
    ("2026_02", "2026_03", [], 2, "2026_02"),
    ("2026_02", "2026_03", ["--allow-stale"], 0, None),
    ("2026_02", None, [], 0, None),
    (None, "2026_03", ["--allow-stale"], 0, None),
])
def test_top_up_preserves_legacy_bond_and_stamps_only_a_shared_release(
    tmp_path, monkeypatch, cached, current, extra, expected_status, expected_release
):
    out = tmp_path / "residue.json"
    legacy = {"seq": "ACAAAC", "ft": [[2, 6, "STRUCT_DISULFIDE"], [1, 6, "SEQ_PROPEPTIDE"]]}
    previous = {"complete": True, "queries": ["q"]}
    blob = R.sidecar.wrap("proteins", {"P00000": legacy}, "UniProt", cached, previous)
    out.write_text(json.dumps(blob))
    entry = {"primaryAccession": "P00001", "sequence": {"value": "ACAAC"}, "features": [
        {"type": "Disulfide bond", "location": {"start": {"value": 2}, "end": {"value": 5}}}
    ]}
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: current)
    monkeypatch.setattr(R, "corpus_exemplars_missing", lambda frame, absent: ["P00001"])

    def fetch_missing(accessions):
        assert expected_status == 0 and accessions == ["P00001"]
        return [entry]

    monkeypatch.setattr(R, "fetch_accessions", fetch_missing)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--top-up", "--out", str(out), "--apply", *extra])
    assert R.main() == expected_status
    saved = json.loads(out.read_text())
    if expected_status != 0:
        assert saved == blob
        return
    assert saved["_meta"]["release"] == expected_release
    assert saved["_meta"]["feature_schema_version"] == 2
    assert saved["_meta"]["completeness"]["queries"] == ["q"]
    assert saved["proteins"]["P00000"] == legacy
    assert saved["proteins"]["P00001"]["ft"] == [
        {"residue_positions": [2, 5], "trait_category": "STRUCT_DISULFIDE"}
    ]
    for accession, expected_pair in (("P00000", [2, 6]), ("P00001", [2, 5])):
        protein = saved["proteins"][accession]
        assert frame_feature(protein["ft"][0], len(protein["seq"])) == {
            "residue_positions": expected_pair, "trait_category": "STRUCT_DISULFIDE",
        }


def test_top_up_refuses_unknown_feature_schema_before_fetching(tmp_path, monkeypatch):
    path = tmp_path / "frame.json"
    blob = R.sidecar.wrap("proteins", {}, "UniProt", "2026_03")
    blob["_meta"]["feature_schema_version"] = 3
    original = json.dumps(blob)
    path.write_text(original)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--top-up", "--out", str(path), "--apply"])
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: pytest.fail("unexpected lookup"))
    assert R.main() == 2
    assert path.read_text() == original
