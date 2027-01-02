"""Check streaming digests used by the release-pinned Pfam audit (#1587)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
from audit_empty_pfam_swissprot_xrefs import source_sha256  # noqa: E402


def test_sha256_across_multiple_reads(tmp_path):
    source = tmp_path / "sha256-vector"
    source.write_bytes(b"a" * 1_000_000)
    assert source_sha256(source) == "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
