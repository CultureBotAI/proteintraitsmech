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
        (b"200", 23, "local-io"),
        (b"200", 63, "size-limit"),
    ],
)
def test_transport_reports_fixed_categories_without_following_redirects(
    tmp_path, monkeypatch, status, exit_code, category
):
    def run(command, **kwargs):
        assert command[:2] == ["curl", "--disable"]
        assert "--location" not in command
        assert command[command.index("--proto") + 1] == "=https"
        assert kwargs["stderr"] == subprocess.DEVNULL
        return subprocess.CompletedProcess(command, exit_code, status)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(native.ReceiptFetchError) as failure:
        native._download(native.SITE_URL, tmp_path / "unused")
    assert failure.value.category == category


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
        assert result.stdout.strip() == "Verified eight pinned PDXK source files"
        assert result.stderr == ""
        assert {p.name for p in destination.iterdir()} == set(SOURCE_FILES)
        digests = {name: digest for name, (digest, _) in native.SOURCES.items()}
        digests["uniprot.headers"] = native.HEADERS_SHA256
        for name, digest in digests.items():
            actual_digest = sha((destination / name).read_bytes())
            assert actual_digest == digest, name
