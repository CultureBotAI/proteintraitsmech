#!/usr/bin/env python3
"""Fetch the eight original PDXK v1 receipt inputs for a temporary, private CI replay.

Issue #1401, 2026-12-06. The caller owns and cleans the destination after replay.
Only the success count or a fixed diagnostic is safe to send to CI logs.
"""

from __future__ import annotations

import argparse
import base64
from collections import Counter
import gzip
import hashlib
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import xml.etree.ElementTree as ET
import zlib

from build_ecod_sifts_candidates import EcodSiftsError, SIFTS_XML_ROOT, parse_sifts_xml
from fetch_source import FetchError, validate_download
from pdxk_metalpdb import SITE_SHA256, SITE_URL, SUMMARY_SHA256, SUMMARY_URL
from pdxk_sifts import HISTORICAL_SIFTS, SIFTS_SHA256
from pdxk_variant import DISMECH_SHA256, DISMECH_URL, HEADERS_SHA256, UNIPROT_SHA256, UNIPROT_URL
from pdxk_verified_receipt import ARCHIVE_URL, CIF_SHA256, PDB_SHA256, SOURCE_FILES

MAX_BYTES = 4 * 1024 * 1024
SIFTS_URLS = (
    f"{SIFTS_XML_ROOT}/4en4.xml.gz",
    "https://www.ebi.ac.uk/pdbe/files/sifts/4en4.xml.gz",
    "https://ftp.ebi.ac.uk/pub/databases/msd/sifts/split_xml/en/4en4.xml.gz",
)
VERIFIED_SOURCES = "Verified eight pinned PDXK source files"
SIFTS_EXACT = "SIFTS provider returned the exact historical capture."
SIFTS_CORROBORATED = "Live SIFTS residue mappings corroborated the pinned historical capture."
# DNS, connect, partial transfer, empty reply, send and receive errors from curl.
TRANSIENT_CONNECTION_ERRORS = {6, 7, 18, 52, 55, 56}
SOURCES = {
    "4en4_2.json": (SITE_SHA256, (SITE_URL,)),
    "metalpdb-summary.html": (SUMMARY_SHA256, (SUMMARY_URL,)),
    "4en4.xml.gz": (SIFTS_SHA256, SIFTS_URLS),
    "O00764.json": (UNIPROT_SHA256, (UNIPROT_URL,)),
    "dismech.yaml": (DISMECH_SHA256, (DISMECH_URL,)),
    "4EN4.cif": (
        CIF_SHA256,
        (
            ARCHIVE_URL + "cif",
            "https://files-versioned.wwpdb.org/pdb_versioned/data/entries/en/"
            "pdb_00004en4/pdb_00004en4_xyz_v1-3.cif.gz",
        ),
    ),
    "4EN4.pdb": (
        PDB_SHA256,
        (
            ARCHIVE_URL + "pdb",
            "https://pdbsnapshots.s3.amazonaws.com/20260101/pub/pdb/data/structures/"
            "divided/pdb/en/pdb4en4.ent.gz",
        ),
    ),
}

# Verbatim public UniProt Consortium response metadata for GET O00764.json, release
# 2026_04, 2026-12-06T02:32:01Z (https://www.uniprot.org/help/license, CC BY 4.0).
# Base64 preserves the original CRLF, trailing space and blank line. This is the
# historical capture that accompanied the pinned JSON response; its HTTP date varies.
UNIPROT_HEADERS = base64.b64decode(
    b"SFRUUC8yIDIwMCANCnZhcnk6IGFjY2VwdCxhY2NlcHQtZW5jb2RpbmcseC11bmlwcm90LXJlbGVhc2UseC1hcGkt"
    b"ZGVwbG95bWVudC1kYXRlLCBVc2VyLUFnZW50DQpjYWNoZS1jb250cm9sOiBwdWJsaWMsIG1heC1hZ2U9NDMyMDAN"
    b"CngtY2FjaGU6IG1pc3MgY2FjaGVkDQpjb250ZW50LXR5cGU6IGFwcGxpY2F0aW9uL2pzb24NCmFjY2Vzcy1jb250"
    b"cm9sLWFsbG93LWNyZWRlbnRpYWxzOiB0cnVlDQphY2Nlc3MtY29udHJvbC1leHBvc2UtaGVhZGVyczogTGluaywg"
    b"WC1Ub3RhbC1SZXN1bHRzLCBYLVVuaVByb3QtUmVsZWFzZSwgWC1VbmlQcm90LVJlbGVhc2UtRGF0ZSwgWC1BUEkt"
    b"RGVwbG95bWVudC1EYXRlDQp4LWFwaS1kZXBsb3ltZW50LWRhdGU6IDEwLU5vdmVtYmVyLTIwMjYNCnN0cmljdC10"
    b"cmFuc3BvcnQtc2VjdXJpdHk6IG1heC1hZ2U9MzE1MzYwMDA7IGluY2x1ZGVTdWJEb21haW5zOyBwcmVsb2FkDQpk"
    b"YXRlOiBTdW4sIDA2IERlYyAyMDI2IDAyOjMyOjAxIEdNVA0KYWNjZXNzLWNvbnRyb2wtbWF4LWFnZTogMTcyODAw"
    b"MA0KeC11bmlwcm90LXJlbGVhc2U6IDIwMjZfMDQNCmFjY2Vzcy1jb250cm9sLWFsbG93LW9yaWdpbjogKg0KYWNj"
    b"ZXB0LXJhbmdlczogYnl0ZXMNCmFjY2Vzcy1jb250cm9sLWFsbG93LW1ldGhvZHM6IEdFVCwgUFVULCBQT1NULCBE"
    b"RUxFVEUsIFBBVENILCBPUFRJT05TDQphY2Nlc3MtY29udHJvbC1hbGxvdy1oZWFkZXJzOiBETlQsS2VlcC1BbGl2"
    b"ZSxVc2VyLUFnZW50LFgtUmVxdWVzdGVkLVdpdGgsSWYtTW9kaWZpZWQtU2luY2UsQ2FjaGUtQ29udHJvbCxDb250"
    b"ZW50LVR5cGUsUmFuZ2UsQXV0aG9yaXphdGlvbg0KeC11bmlwcm90LXJlbGVhc2UtZGF0ZTogMDQtTm92ZW1iZXIt"
    b"MjAyNg0KY29udGVudC1sZW5ndGg6IDYyNTU1DQoNCg=="
)


class ReceiptFetchError(FetchError):
    """Only fixed failure classes and known input names may reach the CI wrapper."""

    def __init__(self, category: str, source: str = "setup"):
        super().__init__(category)
        self.category = category
        self.source = source if source in SOURCE_FILES else "setup"


def _download(url: str, wire: Path) -> None:
    # Only internal, fixed URLs reach curl. No user curlrc, redirects or HTTP bodies in logs.
    command = [
        "curl",
        "--disable",
        "--silent",
        "--proto",
        "=https",
        "--fail",
        "--connect-timeout",
        "12",
        "--max-time",
        "45",
        "--max-filesize",
        str(MAX_BYTES),
        "--output",
        str(wire),
        "--write-out",
        "%{http_code}",
    ]
    streams = {"stdout": subprocess.PIPE, "stderr": subprocess.DEVNULL}
    deadline = time.monotonic() + 100
    result = subprocess.run(
        [*command, "--retry", "1", "--retry-max-time", "50", "--", url],
        timeout=100,
        **streams,
    )
    # curl's ordinary retry handles transient HTTP failures. Give a transient
    # connection error one additional attempt within the original 100-second
    # deadline. The second curl has no internal retry loop.
    if result.returncode in TRANSIENT_CONNECTION_ERRORS and result.stdout in {b"000", b"200"}:
        if deadline - time.monotonic() > 2:
            time.sleep(1)
            remaining = deadline - time.monotonic()
            if remaining > 0:
                result = subprocess.run([*command, "--", url], timeout=remaining, **streams)
    http_code = result.stdout
    if result.returncode == 23:  # curl could not write its local output file
        raise ReceiptFetchError("local-io")
    if (
        len(http_code) == 3
        and http_code.isdigit()
        and 100 <= int(http_code) <= 599
        and http_code != b"200"
    ):
        raise ReceiptFetchError(f"http-{int(http_code)}")
    if result.returncode == 63:
        raise ReceiptFetchError("size-limit")
    if result.returncode == 28:
        raise ReceiptFetchError("timeout")
    if result.returncode or http_code != b"200":
        raise ReceiptFetchError("transport")
    if wire.stat().st_size > MAX_BYTES:
        raise ReceiptFetchError("size-limit")


class _SiftsTreeBuilder(ET.TreeBuilder):
    def doctype(self, name, pubid, system):
        raise EcodSiftsError("SIFTS XML must not declare a document type")


def _sifts_entry(raw: bytes):
    with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
        xml = stream.read(MAX_BYTES + 1)
    if len(xml) > MAX_BYTES:
        raise ReceiptFetchError("size-limit")
    return parse_sifts_xml(
        xml,
        path=Path("4en4.xml.gz"),
        raw_sha256=hashlib.sha256(raw).hexdigest(),
        parser=ET.XMLParser(target=_SiftsTreeBuilder()),
    )


def _corroborated_sifts(live: bytes, capture: Path) -> bytes:
    """Return the original bytes only when a complete provider response corroborates them."""
    try:
        current = _sifts_entry(live)
    except (OSError, EOFError, zlib.error, EcodSiftsError):
        raise ReceiptFetchError("archive") from None
    try:
        with capture.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES or hashlib.sha256(raw).hexdigest() != SIFTS_SHA256:
            raise ValueError("historical capture checksum mismatch")
        original = _sifts_entry(raw)
    except (OSError, EOFError, zlib.error, ValueError):
        raise ReceiptFetchError("historical-capture") from None

    # The parser retains every chain, PDBe and author coordinates, insertion
    # codes, UniProt assignments, and observation status. Multiplicity matters.
    if (
        original.pdb_id != "4en4"
        or current.pdb_id != original.pdb_id
        or not current.pdb_version
        or current.entry_date < original.entry_date
        or not original.residues
        or any(residue.ambiguous for residue in original.residues)
        or Counter(current.residues) != Counter(original.residues)
    ):
        raise ReceiptFetchError("mapping-changed")
    return raw


def _fetch_file(target: Path, digest: str, urls: tuple[str, ...], wire: Path) -> bool:
    """Fetch a pinned file and return whether its historical SIFTS bytes needed corroboration."""
    failure = "transport"
    for url in urls:
        try:
            _download(url, wire)
            if url.endswith(".gz") and not target.name.endswith(".gz"):
                # The wwPDB fallback archives gzip the originally uncompressed PDB and CIF.
                with gzip.open(wire) as stream:
                    data = stream.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise ReceiptFetchError("size-limit")
                target.write_bytes(data)
            else:
                target.write_bytes(wire.read_bytes())
            try:
                validate_download(target, expected_sha256=digest)
            except FetchError:
                if target.name != "4en4.xml.gz" or digest != SIFTS_SHA256 or url not in SIFTS_URLS:
                    raise
                target.write_bytes(_corroborated_sifts(target.read_bytes(), HISTORICAL_SIFTS))
                validate_download(target, expected_sha256=digest)
                return True
            return False
        except ReceiptFetchError as exc:
            if exc.category in {"local-io", "historical-capture", "mapping-changed"}:
                raise ReceiptFetchError(exc.category, target.name) from None
            failure = exc.category
        except FetchError:
            # The completed response failed validate_download's byte/identity check.
            failure = "checksum"
        except (gzip.BadGzipFile, EOFError, zlib.error):
            failure = "archive"
        except subprocess.TimeoutExpired:
            failure = "timeout"
        except OSError:
            raise ReceiptFetchError("local-io", target.name) from None
    raise ReceiptFetchError(failure, target.name)


def _destination(path: Path) -> Path:
    configured = os.environ.get("RUNNER_TEMP")
    if not configured or not Path(configured).is_absolute() or not path.is_absolute():
        raise FetchError("absolute RUNNER_TEMP and destination paths are required")
    declared = Path(configured)
    if ".." in path.parts or ".." in declared.parts:
        raise FetchError("destination must be a direct path under RUNNER_TEMP")
    root = declared.resolve(strict=True)
    parent = path.parent.resolve(strict=True)
    if not parent.is_relative_to(root) or not parent.is_dir():
        raise FetchError("destination parent must be a directory under RUNNER_TEMP")
    for ancestor in (path.parent, *path.parent.parents):
        if ancestor in (root, declared):
            break
        if ancestor.is_symlink():
            raise FetchError("destination parent must not contain symlinks")
    destination = parent / path.name
    if destination.is_relative_to(Path(__file__).resolve().parents[1]):
        raise FetchError("destination must be outside the repository")
    if destination.exists() or destination.is_symlink():
        raise FetchError("destination already exists")
    return destination


def fetch_native_receipts(path: Path) -> str:
    """Install one complete private bundle in a new directory under RUNNER_TEMP."""
    destination = _destination(path)
    with TemporaryDirectory(prefix=".pdxk-", dir=destination.parent) as temporary:
        staging = Path(temporary)
        bundle = staging / "sources"
        bundle.mkdir(mode=0o700)
        wire = staging / "download"
        wire.touch(mode=0o600)
        sifts_mode = SIFTS_EXACT
        for name, (digest, urls) in SOURCES.items():
            target = bundle / name
            target.touch(mode=0o600)
            if _fetch_file(target, digest, urls, wire):
                sifts_mode = SIFTS_CORROBORATED
        headers = bundle / "uniprot.headers"
        headers.touch(mode=0o600)
        headers.write_bytes(UNIPROT_HEADERS)
        try:
            validate_download(headers, expected_sha256=HEADERS_SHA256)
        except FetchError:
            raise ReceiptFetchError("checksum", "uniprot.headers") from None
        # Reserve the name exclusively, including against a concurrent empty directory.
        destination.mkdir(mode=0o700)
        try:
            bundle.replace(destination)
        except OSError:
            destination.rmdir()
            raise
    return sifts_mode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new directory below RUNNER_TEMP")
    parser.add_argument(
        "--runner-temp",
        action="store_true",
        required=True,
        help="fetch private native receipts for a temporary runner replay",
    )
    args = parser.parse_args()
    try:
        sifts_mode = fetch_native_receipts(args.destination)
    except ReceiptFetchError as exc:
        print(f"PDXK_FETCH {exc.source} {exc.category}", file=sys.stderr)
        return 1
    except FetchError:
        print("PDXK_FETCH setup destination", file=sys.stderr)
        return 1
    except OSError:
        print("PDXK_FETCH setup local-io", file=sys.stderr)
        return 1
    except Exception:
        print("PDXK_FETCH setup unexpected-exit", file=sys.stderr)
        return 1
    print(VERIFIED_SOURCES)
    print(sifts_mode)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
