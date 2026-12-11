"""Check the terms actually shipped with TIGRFAMs traits, offline (#1521)."""

import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from seed_ncbifam import TIGRFAMS_ATTRIBUTION, TIGRFAMS_LICENSE, is_tigrfams_member  # noqa: E402


def inspect_terms(paths):
    members = 0
    errors = []
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    for path in paths:
        record = yaml.load(path.read_bytes(), Loader=loader)
        namespace, _, accession = record["identifier"].partition(":")
        if namespace != "NCBIfam" or not is_tigrfams_member(accession):
            continue
        members += 1
        if record.get("license") != TIGRFAMS_LICENSE:
            errors.append(f"{path}: expected {TIGRFAMS_LICENSE}")
        credit = record.get("source_attribution")
        if not isinstance(credit, str) or TIGRFAMS_ATTRIBUTION not in " ".join(credit.split()):
            errors.append(f"{path}: missing TIGRFAMs attribution")
    return members, errors


def test_committed_ncbifam_members_retain_published_terms():
    # The historical PGAP table is an ignored download. CI needs only the
    # tracked canonical YAMLs; a record's filename need not contain its accession.
    tracked = subprocess.check_output([
        "git", "ls-files", "-z", "--",
        ":(glob)data/traits/*/*/ncbifam/*.yaml", ":(glob)data/traits/*/*/ncbifam/*.yml",
    ], cwd=ROOT)
    paths = [ROOT / os.fsdecode(name) for name in tracked.split(b"\0") if name]
    members, errors = inspect_terms(paths)
    assert members, "no primary TIGRFAMs records found in the canonical NCBIfam directories"
    assert not errors, "\n".join(errors[:20])


@pytest.mark.parametrize(("license_label", "credit", "expected"), [
    ("US Government public domain", TIGRFAMS_ATTRIBUTION, ["expected CC-BY-SA-4.0"]),
    (TIGRFAMS_LICENSE, "Local curator credit.", ["missing TIGRFAMs attribution"]),
    (TIGRFAMS_LICENSE, None, ["missing TIGRFAMs attribution"]),
    (TIGRFAMS_LICENSE, f"Curator credit. {TIGRFAMS_ATTRIBUTION} Additional credit.", []),
])
def test_check_uses_primary_id_and_preserves_extra_credit(tmp_path, license_label, credit, expected):
    member = tmp_path / "renamed-family.yaml"
    member.write_text(yaml.safe_dump({"identifier": "NCBIfam:TIGR01060", "license": license_label,
                                     "source_attribution": credit}))
    unrelated = tmp_path / "tigr01060.yaml"
    unrelated.write_text("identifier: NCBIfam:NF000001\nxrefs: [NCBIfam:TIGR01060]\n")
    members, errors = inspect_terms([unrelated, member])
    assert members == 1
    assert errors == [f"{member}: {message}" for message in expected]
