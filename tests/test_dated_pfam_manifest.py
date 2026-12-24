"""Check the reviewed capture/target manifest and its historical record bindings (#1630)."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
from dated_pfam_manifest import MANIFEST, load_manifest  # noqa: E402
from reconcile_cp12_api_example import historical_bytes  # noqa: E402


def test_public_baselines_match_the_migrated_manifest():
    captures, targets = load_manifest()
    # Independent receipt digests predate the manifest and must survive the migration.
    for trait, receipt_sha in {
        "Pfam:PF02672": "2e3d2256cfb791e2e03bff311fb192551f8461c1950deaf628c9a28ab94e10f4",
        "Pfam:PF13692": "510fcd0cffabd43887645857df6627dec2621d4901967e222ea4b036f92698a8",
        "Pfam:PF16760": "9caafb7bf215b2f70930c59449c31703cbe137d0eb1c2b550d9fc5fef01b0d83",
    }.items():
        raw = (ROOT / f"data/provenance/sequence_observations/{receipt_sha}.json").read_bytes()
        assert hashlib.sha256(raw).hexdigest() == receipt_sha
        receipt = json.loads(raw)
        target = targets[trait]
        capture = captures[target.accession]
        source = receipt["source"]
        assert capture.protein_id == receipt["observation"]["protein_id"]
        assert capture.length == source["sequence_length"]
        for field in ("body_sha256", "headers_sha256", "sequence_sha256", "entry_version", "sequence_version",
                      "retrieved_at"):
            assert getattr(capture, field) == source[field]
        history = receipt["historical_example"]
        assert (target.base, target.path, target.sha256) == (
            history["base_commit"], history["record_path"], history["record_sha256"])


@pytest.mark.parametrize(("section", "key", "new_value"), [
    ((), "version", True),
    ((), "unknown", 1),
    (("captures",), "O22914-2", {}),
    (("captures", "O22914"), "entry_version", False),
    (("captures", "O22914"), "length", 0),
    (("captures", "O22914"), "sequence_version", "1"),
    (("captures", "O22914"), "sequence_sha256", "x" * 64),
    (("captures", "O22914"), "retrieved_at", "2026-02-30T00:00:00Z"),
    (("captures", "O22914"), "http_date", "Fri, 13 Dec 2026 08:50:31 GMT"),
    (("targets",), "Pfam:PF1234", {}),
    (("targets", "Pfam:PF02672"), "accession", "no-capture-in-this-manifest"),
    (("targets", "Pfam:PF02672"), "blob", "1234"),
    (("targets", "Pfam:PF02672"), "sha256", 1),
    (("targets", "Pfam:PF02672"), "path", "/data/traits/sequence/family/pfam/cp12-pf02672.yaml"),
    (("targets", "Pfam:PF02672"), "path", "data/traits/sequence/../pfam/cp12-pf02672.yaml"),
    (("targets", "Pfam:PF02672"), "path", "data/traits/sequence/family/pfam/cp12-pf02671.yaml"),
])
def test_rejects_invalid_specification(tmp_path, section, key, new_value):
    data = json.loads(MANIFEST.read_bytes())
    where = data
    for name in section:
        where = where[name]
    where[key] = new_value
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_manifest(path)


def test_rejects_duplicate_fields_anywhere_in_json(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(MANIFEST.read_text().replace('"length": 124', '"length": 123, "length": 124'))
    with pytest.raises(ValueError, match="duplicate manifest key 'length'"):
        load_manifest(path)


def test_rejects_mismatched_path_in_an_available_historical_commit(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), "-c", "user.name=PTM test",
                                        "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false",
                                        "-c", "core.hooksPath=/dev/null", *args]).decode().strip()

    _, targets = load_manifest()
    target = targets["Pfam:PF02672"]
    record = tmp_path / target.path
    record.parent.mkdir(parents=True)
    record.write_text("first version")
    git("init", "-q")
    git("add", "--", target.path)
    git("commit", "-qm", "original")
    original = replace(target, base=git("rev-parse", "HEAD"), blob=git("rev-parse", f"HEAD:{target.path}"),
                       sha256=hashlib.sha256(record.read_bytes()).hexdigest())
    assert historical_bytes(tmp_path, original) == record.read_bytes()
    record.write_text("second version")
    git("add", "--", target.path)
    git("commit", "-qm", "changed")
    with pytest.raises(ValueError, match="historical commit and blob differ"):
        historical_bytes(tmp_path, replace(original, base=git("rev-parse", "HEAD")))
