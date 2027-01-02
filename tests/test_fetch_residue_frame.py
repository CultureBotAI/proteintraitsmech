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


@pytest.mark.parametrize(("total", "truncated"), [("3", False), ("4", True), ("?", True)])
def test_query_limit_uses_response_header(monkeypatch, total, truncated):
    from io import BytesIO

    response = BytesIO(json.dumps({"results": ENTRIES}).encode())
    response.headers = {"X-Total-Results": total}
    monkeypatch.setattr(R.urllib.request, "urlopen", lambda *a, **kw: response)
    status = {}
    assert list(R.stream("q", limit=3, status=status)) == ENTRIES
    assert status["truncated"] is truncated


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


@pytest.mark.parametrize("mode", ["crawl", "resume", "truncated"])
def test_failed_top_up_is_incomplete_and_retryable(tmp_path, monkeypatch, mode):
    out = tmp_path / "residue.json"
    args = [str(SCRIPT), "--top-up", "--out", str(out), "--apply"]
    if mode != "crawl":
        previous = {"complete": mode != "truncated", "queries": ["q"],
                    "truncated_queries": ["q"] if mode == "truncated" else []}
        out.write_text(json.dumps(R.sidecar.wrap("proteins", {}, "UniProt", "2026_03", previous)))
    else:
        args.extend(["--query", "q"])
    monkeypatch.setattr(sys, "argv", args)
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: "2026_03")
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)
    monkeypatch.setattr(R, "corpus_exemplars_missing",
                        lambda frame, absent: sorted({"P00001", "P00002"} - frame.keys() - absent))

    def get(url):
        # The batch and first singleton fail. The second returns a confirmed absence.
        if "P00001" in url:
            return None, ""
        return {"results": []}, ""

    monkeypatch.setattr(R, "_get", get)
    assert R.main() == 0
    meta = json.loads(out.read_text())["_meta"]
    assert meta["completeness"]["complete"] is False
    assert meta["absent"] == ["P00002"]
    assert meta["completeness"]["failed_accessions"] == ["P00001"]

    def retry(url):
        assert "P00001" in url and "P00002" not in url
        return {"results": [ENTRIES[1]]}, ""

    monkeypatch.setattr(R, "_get", retry)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--top-up", "--out", str(out), "--apply"])
    assert R.main() == 0
    assert _stamp(out)["complete"] is (mode != "truncated")
    assert "P00001" in json.loads(out.read_text())["proteins"]


# ------------------------------------------------ top-up-only inheritance (#1108)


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
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: "2026_03")
    monkeypatch.setattr(R, "corpus_exemplars_missing", lambda frame, absent=None: [])
    monkeypatch.setattr(R, "_get", lambda *a, **k: pytest.fail("top-up of nothing is offline"))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--top-up", "--out", str(out), "--apply"])
    assert R.main() == 0
    meta = json.loads(out.read_text())["_meta"]
    if expected is None:
        assert "completeness" not in meta
    else:
        assert meta["completeness"]["complete"] is expected
        assert meta["completeness"]["queries"] == ["q"]
        assert meta["completeness"]["truncated_queries"] == previous["truncated_queries"]
    assert meta["absent"] == ["Q99999"]


@pytest.mark.parametrize("reply,link", [
    ({}, ""), ({"results": None}, ""), ({"results": [{}]}, ""),
    ({"results": [ENTRIES[2]]}, ""), ({"results": [], "total": 1}, ""),
    ({"results": []}, '<https://example.invalid/p2>; rel="next"'),
])
def test_unconfirmed_accessions_remain_retryable(tmp_path, monkeypatch, reply, link):
    out = tmp_path / "frame.json"
    monkeypatch.setattr(R, "corpus_exemplars_missing", lambda *_: ["P00001"])
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: "2026_03")
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--out", str(out), "--top-up", "--apply",
                                      "--query", "q"])
    monkeypatch.setattr(R, "_get", lambda url: (reply, link) if "accessions?" in url
                        else ({"results": []}, ""))
    assert R.main() == 0
    saved = json.loads(out.read_text())
    assert saved["proteins"] == {} and not saved["_meta"].get("absent")
    assert not _stamp(out)["complete"] and _stamp(out)["failed_accessions"] == ["P00001"]


def test_short_batch_rechecks_each_accession(monkeypatch):
    replies = iter([[ENTRIES[0]], [ENTRIES[0]], [ENTRIES[1]]])
    monkeypatch.setattr(R, "_get", lambda url: ({"results": next(replies)}, ""))
    assert list(R.fetch_accessions(["P00000", "P00001"], sleep=0)) == ENTRIES[:2]


@pytest.mark.parametrize("total,rows,link,complete", [
    (2, ENTRIES[1:2], "", True),
    (3, ENTRIES[1:2], "", False),
    (2, ENTRIES[:1], "", False),
    (2, ENTRIES[1:2], '<https://example.invalid/p3>; rel="next"', False),
    (2, ENTRIES[1:], "", False),
])
def test_exact_limit_requires_distinct_rows_and_consistent_pages(monkeypatch, total, rows, link,
                                                                 complete):
    pages = iter([({"results": ENTRIES[:1], "total": 2}, '<https://example.invalid/p2>; rel="next"'),
                  ({"results": rows, "total": total}, link)])
    monkeypatch.setattr(R, "_get", lambda url: next(pages))
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)
    status = {}
    list(R.stream("q", 2, status=status))
    assert (status["complete"] and not status["truncated"]) is complete
    if total != 2:
        assert not status["complete"] and status["truncated"]


@pytest.mark.parametrize("payload", [{}, {"results": None}, {"results": ENTRIES, "total": 4}])
def test_a_short_or_malformed_page_cannot_finish_a_query(monkeypatch, payload):
    monkeypatch.setattr(R, "_get", lambda url: (payload, ""))
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)
    status = {}
    list(R.stream("q", 10, status=status))
    assert not status["complete"]


def test_top_up_without_a_frame_never_starts_or_certifies_a_query(tmp_path, monkeypatch):
    out = tmp_path / "new.json"
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: "2026_03")
    monkeypatch.setattr(R, "corpus_exemplars_missing", lambda frame, absent: ["Q00001"])
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)

    def get(url):
        assert "accessions?" in url
        return None, ""

    monkeypatch.setattr(R, "_get", get)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--out", str(out), "--apply", "--top-up"])
    assert R.main() == 0
    meta = json.loads(out.read_text())["_meta"]
    assert "completeness" not in meta and "absent" not in meta


@pytest.mark.parametrize("header,body,expected", [
    ("2", None, 2), ("3", None, 3), (None, None, None),
    ("unknown", 2, 2), (None, 2, 2), ("-1", None, None), ("", 3, 3),
    ("2.0", False, None), (None, -1, None), ("bad", 2.5, None),
])
def test_total_header_controls_exact_limit(tmp_path, monkeypatch, header, body, expected):
    import io

    reply = io.BytesIO(json.dumps({"results": ENTRIES[:2], "total": body}).encode())
    reply.headers = {} if header is None else {"X-Total-Results": header}
    monkeypatch.setattr(R.urllib.request, "urlopen", lambda *a, **k: reply)
    status = {}
    assert list(R.stream("sample", 2, status=status)) == ENTRIES[:2]
    assert status == {"complete": True, "expected": expected, "truncated": expected != 2}


@pytest.mark.parametrize("first,last", [("2", None), ("bad", "2")])
def test_total_header_survives_pagination(monkeypatch, first, last):
    import io

    responses = []
    for i, total in enumerate((first, last)):
        response = io.BytesIO(json.dumps({"results": [ENTRIES[i]]}).encode())
        response.headers = {} if total is None else {"X-Total-Results": total}
        if not i:
            response.headers["Link"] = '<file:///next>; rel="next"'
        responses.append(response)
    monkeypatch.setattr(R.urllib.request, "urlopen", lambda *a, **k: responses.pop(0))
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)
    status = {}
    assert list(R.stream("sample", 2, status=status)) == ENTRIES[:2]
    assert status == {"complete": True, "expected": 2, "truncated": False}


@pytest.mark.parametrize("limit", [0, -1])
def test_nonpositive_limit_fails_before_release_lookup_or_write(tmp_path, monkeypatch, limit):
    out = tmp_path / "existing.json"
    out.write_bytes(b"unchanged")
    monkeypatch.setattr(R.sidecar, "uniprot_release", lambda: pytest.fail("release lookup"))
    monkeypatch.setattr(R, "_get", lambda *a: pytest.fail("unexpected search"))
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--query", "q", "--limit", str(limit),
                                     "--out", str(out), "--apply"])
    with pytest.raises(SystemExit) as exc:
        R.main()
    assert exc.value.code == 2 and out.read_bytes() == b"unchanged"
    with pytest.raises(ValueError, match="positive"):
        list(R.stream("q", limit, status={}))


def test_only_the_next_relation_continues_a_crawl(monkeypatch):
    calls = []

    def get(url):
        calls.append(url)
        if len(calls) == 1:
            return {"results": ENTRIES[:1]}, '</p2>; type="application/json"; rel="last next"'
        assert len(calls) == 2
        return {"results": ENTRIES[1:]}, '</other>; rel="next-page"'

    monkeypatch.setattr(R, "_get", get)
    monkeypatch.setattr(R.time, "sleep", lambda *_: None)
    status = {}
    assert list(R.stream("q", 10, status=status)) == ENTRIES
    assert calls[-1].endswith("/p2") and status["complete"]
