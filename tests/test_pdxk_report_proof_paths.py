"""Keep the validator's findings separate from retained PDXK replay inputs (#1419)."""

import os
from pathlib import Path
import shutil
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import pdxk_fetch_generation as generation  # noqa: E402
import pdxk_fixture_content_gate as gate  # noqa: E402
from pdxk_fixture_promotion import TARGET_RECORDS  # noqa: E402
import pdxk_public_site as public  # noqa: E402
import pdxk_registered_approvals as approvals  # noqa: E402
import pdxk_sifts as sifts  # noqa: E402
import qualifying_resolution as resolutions  # noqa: E402
from uniprot_record_content_gate import SourceConfig  # noqa: E402
import validate_uniprot_grounding as validator  # noqa: E402

PUBLIC_FILES = ("manifest.json", "O00764.json.gz", "resolved.jsonl", "legacy-content.json")
FETCH_FILES = ("manifest.json", "selector.json", generation.PLAN, *generation.OUTPUTS.values())
REGISTRATION = "pdxk_registered_approvals.py"


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    # Only the disposable copies can ever be named as --out, even on the regressed version.
    for source, folder, names in (
        (public.PINS_DIR, "public", PUBLIC_FILES),
        (generation.CAPTURE_DIR, "fetch", FETCH_FILES),
        (resolutions.RELEASED_NATIVE_RESOLUTION.parent, "reviewed-native", ("resolved.jsonl",)),
        (sifts.HISTORICAL_SIFTS.parent, "historical-sifts", ("4en4.xml.gz",)),
        (ROOT / "scripts", "scripts", (REGISTRATION,)),
    ):
        directory = tmp_path / folder
        directory.mkdir()
        for name in names:
            shutil.copyfile(source / name, directory / name)
    monkeypatch.setattr(public, "PINS_DIR", tmp_path / "public")
    monkeypatch.setattr(sifts, "HISTORICAL_SIFTS", tmp_path / "historical-sifts/4en4.xml.gz")
    monkeypatch.setattr(gate, "PROJECTION", tmp_path / "public/legacy-content.json")
    monkeypatch.setattr(generation, "CAPTURE_DIR", tmp_path / "fetch")
    monkeypatch.setattr(
        resolutions, "RELEASED_NATIVE_RESOLUTION", tmp_path / "reviewed-native/resolved.jsonl"
    )
    monkeypatch.setattr(approvals, "__file__", str(tmp_path / "scripts" / REGISTRATION))
    return tmp_path


@pytest.mark.parametrize(
    "relative",
    [
        *(f"public/{name}" for name in PUBLIC_FILES),
        "reviewed-native/resolved.jsonl",
        "historical-sifts/4en4.xml.gz",
        *(f"fetch/{name}" for name in FETCH_FILES),
        f"scripts/{REGISTRATION}",
    ],
)
@pytest.mark.parametrize("alias", ["direct", "symlink", "hardlink"])
def test_report_cannot_replace_retained_proof(checkout, relative, alias):
    original = checkout / relative
    before = original.read_bytes()
    output = checkout / "report.tsv"
    if alias == "direct":
        output = original
    elif alias == "symlink":
        output.symlink_to(original)
    else:
        output.hardlink_to(original)
    # Allow-missing normally returns success before validation. Output preflight must run first.
    assert (
        validator.main([str(checkout / "absent.yaml"), "--allow-missing", "--out", str(output)])
        == 2
    )
    assert output.samefile(original)
    assert original.read_bytes() == before


def test_legacy_projection_survives_report_and_later_validation(checkout):
    proof = gate.PROJECTION
    before = proof.read_bytes()
    trait = checkout / "trait.yaml"
    trait.write_text("identifier: example:trait\n")
    registry = checkout / "empty.jsonl"
    registry.touch()
    args = [
        str(trait),
        "--registry",
        str(registry),
        "--evidence-registry",
        str(registry),
        "--membership-registry",
        str(registry),
        "--quiet",
        "--out",
    ]
    assert validator.main([*args, str(proof)]) == 2
    assert proof.read_bytes() == before
    report = proof.with_name("findings.tsv")
    assert validator.main([*args, str(report)]) == 0
    assert report.read_bytes().startswith(b"file\ttrait_id\t")
    assert proof.read_bytes() == before
    records = [yaml.safe_load((ROOT / path).read_bytes()) for path in sorted(TARGET_RECORDS)]
    replay = gate.PdxkContentGate(records, SourceConfig())
    assert replay.snapshot["interpro"]["source_sha256"] == gate.INTERPRO_109_XML_SHA256


@pytest.mark.parametrize("directory", ["public", "fetch", "reviewed-native", "historical-sifts"])
def test_report_rejects_snapshot_directory_alias_before_validation(checkout, directory):
    alias = checkout / "output"
    alias.symlink_to(checkout / directory, target_is_directory=True)
    assert (
        validator.main([str(checkout / "absent.yaml"), "--allow-missing", "--out", str(alias)]) == 2
    )
    assert alias.is_dir()


@pytest.mark.parametrize(
    "relative", ["public/legacy-content.json", "fetch/selector.json", f"scripts/{REGISTRATION}"]
)
def test_default_report_rechecks_opened_file_before_truncation(checkout, monkeypatch, relative):
    original = checkout / relative
    before = original.read_bytes()
    report = checkout / "late.tsv"
    open_file = os.open

    def alias_at_open(path, flags, *args, **kwargs):
        if path == report:
            report.hardlink_to(original)
        return open_file(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", alias_at_open)
    with pytest.raises(ValueError, match="protected PDXK"):
        validator._write_findings(report, [])
    assert report.samefile(original)
    assert original.read_bytes() == before
