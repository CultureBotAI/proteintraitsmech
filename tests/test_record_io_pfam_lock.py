"""Regressions for competing Pfam and InterPro writes (#1627, #1876)."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import os
from pathlib import Path
import sys
from threading import Event

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import record_io  # noqa: E402


def probe_lock(directory):
    """Try to take the actual inode lock on an independent open descriptor."""
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(descriptor)


@pytest.fixture(params=["pfam", "interpro"])
def target(tmp_path, request):
    filename = "cp12-pf02672.yaml" if request.param == "pfam" else "pilot-ipr024680.yaml"
    target = tmp_path / request.param / filename
    target.parent.mkdir()
    return target


def test_competing_checked_writes_install_once(target, monkeypatch):
    original = b"original\n"
    target.write_bytes(original)
    first_publishing = Event()
    second_validated = Event()
    replace = os.replace

    def pause_first_before_replace(candidate, destination):
        if candidate.read_bytes() == b"first\n":
            first_publishing.set()
            assert second_validated.wait(10)
        replace(candidate, destination)

    def validate(candidate):
        if candidate.read_bytes() == b"second\n":
            try:
                # The first writer has already compared its preimage and has
                # not yet replaced it. The lock must span this exact window.
                assert target.read_bytes() == original
                with pytest.raises(BlockingIOError):
                    probe_lock(target.parent)
            finally:
                second_validated.set()
        return []

    monkeypatch.setattr(record_io.os, "replace", pause_first_before_replace)
    monkeypatch.setattr(record_io, "_strict_validation_errors", validate)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(record_io.write_validated_record, target, "first\n", expected_bytes=original)
        assert first_publishing.wait(10)
        second = pool.submit(record_io.write_validated_record, target, "second\n", expected_bytes=original)
        with pytest.raises(record_io.RecordChangedError):
            second.result(timeout=15)
        first.result(timeout=15)
    assert target.read_bytes() == b"first\n"
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize("validate", [False, True])
def test_seeder_locks_merge_and_supports_nested_validated_write(target, monkeypatch, validate):
    target.write_text("old\n")

    def merge(old, fresh, *, owned_sources):
        assert owned_sources is None
        assert (old, fresh) == ("old\n", "fresh\n")
        with pytest.raises(BlockingIOError):
            probe_lock(target.parent)
        return fresh

    monkeypatch.setattr(record_io, "merge_on_reseed", merge)
    monkeypatch.setattr(record_io, "_strict_validation_errors", lambda path: [])
    record_io.write_record(target, "fresh\n", validate=validate)
    assert target.read_text() == "fresh\n"
    with record_io.ncbifam_writer_lock(target.parent):
        probe_lock(target.parent)  # The public NCBIfam-only context stays a no-op here.
