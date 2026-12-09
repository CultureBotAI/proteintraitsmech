"""Test the isolated PDXK native fetch and its original receipt pins (#1401, 2026-12-06)."""

import gzip
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_pdxk_native_receipts as native  # noqa: E402
from pdxk_verified_receipt import SOURCE_FILES  # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest()


def test_native_input_contract_and_historical_header():
    assert set(native.SOURCES) | {"uniprot.headers"} == set(SOURCE_FILES)
    assert sha(native.UNIPROT_HEADERS) == native.HEADERS_SHA256
    assert native.UNIPROT_HEADERS.startswith(b"HTTP/2 200 \r\n")
    assert b"date: Sun, 06 Dec 2026 02:32:01 GMT\r\n" in native.UNIPROT_HEADERS
    assert b"x-uniprot-release: 2026_04\r\n" in native.UNIPROT_HEADERS
    digest, urls = native.SOURCES["4en4.xml.gz"]
    assert digest == "b2aa96ac07335ba0858f2ba344ec0881e4b5be0fdc4b61edd635e4a9c47238a9"
    assert urls[1] == "https://www.ebi.ac.uk/pdbe/files/sifts/4en4.xml.gz"


def test_local_write_failure_keeps_source_label_and_skips_mirror(tmp_path, monkeypatch):
    requested = []

    def write_error(url, wire):
        requested.append(url)
        raise native.ReceiptFetchError("local-io")

    monkeypatch.setattr(native, "_download", write_error)
    urls = ("https://example.test/cif", "https://example.test/cif.gz")
    with pytest.raises(native.ReceiptFetchError) as failure:
        native._fetch_file(tmp_path / "4EN4.cif", sha(b"expected"), urls, tmp_path / "wire")
    assert (failure.value.source, failure.value.category) == ("4EN4.cif", "local-io")
    assert requested == [urls[0]]


def test_fallback_installs_only_verified_bytes(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    parent = tmp_path / "job"
    parent.mkdir()
    destination = parent / "receipts"
    entry = b"example coordinates"
    mapping = gzip.compress(b"example SIFTS mapping")
    sources = {
        "4EN4.cif": (sha(entry), ("https://example.test/cif", "https://example.test/cif.gz")),
        "4en4.xml.gz": (sha(mapping), ("https://example.test/sifts.gz",)),
    }
    bodies = {
        "https://example.test/cif": b"other revision",
        "https://example.test/cif.gz": gzip.compress(entry),
        "https://example.test/sifts.gz": mapping,
    }
    monkeypatch.setattr(native, "SOURCES", sources)
    monkeypatch.setattr(native, "_download", lambda url, output: output.write_bytes(bodies[url]))
    native.fetch_native_receipts(destination)
    assert {path.name for path in parent.iterdir()} == {"receipts"}
    assert set(p.name for p in destination.iterdir()) == {"uniprot.headers", *sources}
    assert (destination / "4EN4.cif").read_bytes() == entry
    assert (destination / "4en4.xml.gz").read_bytes() == mapping
    assert (destination / "uniprot.headers").read_bytes() == native.UNIPROT_HEADERS
    assert stat.S_IMODE(destination.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in destination.iterdir())


@pytest.mark.parametrize(
    "failure,expected",
    [("wrong-digest", "checksum"), ("transfer-error", "local-io"), ("bad-archive", "archive")],
)
def test_failed_fetch_is_private_and_atomic(tmp_path, monkeypatch, capsys, failure, expected):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    prefix = "https://example.test/"
    sources = {
        "4EN4.cif": (sha(b"first"), (prefix + "ok",)),
        "4EN4.pdb": (
            sha(b"second"),
            (prefix + "bad.gz" if failure == "bad-archive" else prefix + "bad",),
        ),
    }

    def download(url, wire):
        if url == prefix + "ok":
            wire.write_bytes(b"first")
        elif failure == "transfer-error":
            raise OSError("sensitive upstream text")
        else:
            wire.write_bytes(b"sensitive upstream text")

    monkeypatch.setattr(native, "SOURCES", sources)
    monkeypatch.setattr(native, "_download", download)
    monkeypatch.setattr(sys, "argv", ["fetch", str(tmp_path / "receipts"), "--runner-temp"])
    assert native.main() == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err == f"PDXK_FETCH 4EN4.pdb {expected}\n"
    assert list(tmp_path.iterdir()) == []


def test_destination_is_fresh_and_confined(tmp_path, monkeypatch):
    root = tmp_path / "runner"
    root.mkdir()
    monkeypatch.setenv("RUNNER_TEMP", str(root))
    existing = root / "existing"
    existing.mkdir()
    sentinel = existing / "preserved"
    sentinel.write_text("untouched")
    (root / "inside-link").symlink_to(existing)
    (root / "outside-link").symlink_to(tmp_path)
    (root / "dangling").symlink_to(root / "absent")
    for destination in (
        existing,
        root / "dangling",
        root / "inside-link" / "x",
        root / "outside-link" / "x",
        root / "existing" / ".." / "x",
        tmp_path / "elsewhere",
        Path("relative"),
    ):
        with pytest.raises(native.FetchError):
            native.fetch_native_receipts(destination)
    assert sentinel.read_text() == "untouched"


@pytest.mark.parametrize(
    "status,exit_code,category",
    [
        (b"302", 0, "http-302"),
        (b"403", 22, "http-403"),
        (b"503", 22, "http-503"),
        (b"000", 28, "timeout"),
        (b"000", 6, "transport"),
        (b"000", 60, "transport"),
        (b"200", 23, "local-io"),
        (b"200", 63, "size-limit"),
    ],
)
def test_transport_reports_fixed_categories_without_following_redirects(
    tmp_path, monkeypatch, status, exit_code, category
):
    calls = []
    monkeypatch.setattr(native.time, "sleep", lambda seconds: None)

    def run(command, **kwargs):
        calls.append(command)
        assert command[:2] == ["curl", "--disable"]
        assert "--location" not in command
        assert command[command.index("--proto") + 1] == "=https"
        assert kwargs["stderr"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(command, exit_code, status)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(native.ReceiptFetchError) as failure:
        native._download(native.SITE_URL, tmp_path / "unused")
    assert failure.value.category == category
    assert len(calls) == (2 if exit_code == 6 else 1)


@pytest.mark.parametrize("valid", [True, False])
def test_transient_connection_retry_verifies_the_actual_response(
    tmp_path, monkeypatch, capsys, valid
):
    expected_bytes = b"pinned original response"
    wire, output = tmp_path / "wire", tmp_path / "4en4.xml.gz"
    calls, pauses = [], []

    def run(command, **kwargs):
        calls.append(command)
        assert kwargs["stderr"] == subprocess.DEVNULL
        if len(calls) == 1:
            wire.write_bytes(b"partial response containing private marker")
            return subprocess.CompletedProcess(command, 56, b"200")
        assert command[-1] == calls[0][-1]
        assert "--retry" not in command and 0 < kwargs["timeout"] < 100
        wire.write_bytes(expected_bytes if valid else b"different revision")
        return subprocess.CompletedProcess(command, 0, b"200")

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(native.time, "sleep", pauses.append)
    args = (output, sha(expected_bytes), ("https://example.test/4en4.xml.gz",), wire)
    if valid:
        native._fetch_file(*args)
        assert output.read_bytes() == expected_bytes
    else:
        with pytest.raises(native.ReceiptFetchError) as failure:
            native._fetch_file(*args)
        assert failure.value.category == "checksum"
    assert len(calls) == 2 and pauses == [1]
    assert capsys.readouterr() == ("", "")


def test_transient_error_exhausting_deadline_is_not_retried(tmp_path, monkeypatch):
    clock = iter([0, 99])
    calls = []

    def unavailable(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 7, b"000")

    monkeypatch.setattr(subprocess, "run", unavailable)
    monkeypatch.setattr(native.time, "monotonic", lambda: next(clock))
    with pytest.raises(native.ReceiptFetchError, match="transport"):
        native._download(native.SITE_URL, tmp_path / "wire")
    assert len(calls) == 1


@pytest.mark.skipif(
    os.environ.get("PDXK_LIVE_NATIVE") != "1", reason="explicit live SIFTS mirror verification"
)
def test_live_pdbe_fallback_recovers_the_pinned_compressed_sifts(tmp_path, monkeypatch):
    digest, urls = native.SOURCES["4en4.xml.gz"]
    download = native._download
    attempts = []

    def primary_unavailable(url, wire):
        attempts.append(url)
        if url == urls[0]:
            raise native.ReceiptFetchError("transport")
        assert url == "https://www.ebi.ac.uk/pdbe/files/sifts/4en4.xml.gz"
        download(url, wire)

    monkeypatch.setattr(native, "_download", primary_unavailable)
    with TemporaryDirectory(dir=tmp_path) as area:
        target = Path(area) / "4en4.xml.gz"
        wire = Path(area) / "wire"
        corroborated = native._fetch_file(target, digest, urls, wire)
        assert corroborated == (sha(wire.read_bytes()) != digest)
        assert sha(target.read_bytes()) == digest
        assert target.stat().st_size == 37_879
    assert attempts == list(urls[:2])


def test_late_destination_collision_preserves_empty_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    destination = tmp_path / "claimed"
    monkeypatch.setattr(native, "SOURCES", {"test": (sha(b"valid"), ("https://example.test",))})

    def download(url, wire):
        destination.mkdir()
        wire.write_bytes(b"valid")

    monkeypatch.setattr(native, "_download", download)
    with pytest.raises(FileExistsError):
        native.fetch_native_receipts(destination)
    assert list(destination.iterdir()) == []
    assert list(tmp_path.iterdir()) == [destination]


@pytest.mark.skipif(
    os.environ.get("PDXK_LIVE_NATIVE") != "1",
    reason="explicit live native-receipt integration check",
)
def test_live_native_receipts():
    # Exercise the production CLI and check real file digests before the private tree is removed.
    with TemporaryDirectory(dir=os.environ.get("RUNNER_TEMP")) as work:
        root = Path(work).resolve()
        destination = root / "receipts"
        result = subprocess.run(
            [sys.executable, native.__file__, str(destination), "--runner-temp"],
            env={**os.environ, "RUNNER_TEMP": str(root)},
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        verified, sifts_mode = result.stdout.splitlines()
        assert verified == native.VERIFIED_SOURCES
        assert sifts_mode in {native.SIFTS_EXACT, native.SIFTS_CORROBORATED}
        assert result.stderr == ""
        assert {p.name for p in destination.iterdir()} == set(SOURCE_FILES)
        digests = {name: digest for name, (digest, _) in native.SOURCES.items()}
        digests["uniprot.headers"] = native.HEADERS_SHA256
        for name, digest in digests.items():
            actual_digest = sha((destination / name).read_bytes())
            assert actual_digest == digest, name
