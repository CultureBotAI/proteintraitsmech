"""Check that the #1569 RuBisCO replay refuses mismatched historical examples."""

from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "adhoc"))
import verify_plant_sequence_links as pilot  # noqa: E402
import plant_registry_source_index as index  # noqa: E402


@pytest.mark.parametrize("change", [
    {"taxon_id": "NCBITaxon:9606"},
    {"fetched_at": "2000-01-01"},
    {"fetched_at": "2026-12-13"},
    {"qualification_status": "QUALIFIED"},
    {"features": [{"start": 1, "end": 2}]},
    {"sequence_version": 3},
])
@pytest.mark.parametrize("trait", ["InterPro:IPR024680", "InterPro:IPR036099"])
def test_unlinked_checks_reject_changed_example(change, trait):
    protein, path = pilot.PILOTS[trait]
    record = yaml.safe_load(path.read_text())
    example = next(item for item in record["canonical_examples"] if item["protein_id"] == protein)
    for field in ("uniprot_release", "sequence_sha256", "sequence_version"):
        example.pop(field, None)
    reference = example.copy()
    profile = {"traits": example["family_classifications"], "length": example["sequence_length"],
               "name": example["protein_label"], "taxon": example["taxon_id"],
               "taxon_label": example["taxon_label"], "reviewed": example["reviewed"]}
    entry = SimpleNamespace(family_curies=profile["traits"])
    date_of_version = date(2003, 1, 10)
    assert pilot.verify(record, path, "unlinked", reference, profile, entry, date_of_version)["state"] == "unlinked"
    example.update(change)
    with pytest.raises(ValueError):
        pilot.verify(record, path, "unlinked", reference, profile, entry, date_of_version)


@pytest.fixture
def pilot_cli(tmp_path, monkeypatch):
    """Recreate one pre-link pilot in an isolated checkout for #1879 and #1881."""
    trait = "InterPro:IPR036099"
    protein, installed = pilot.PILOTS[trait]
    path = tmp_path / installed.relative_to(pilot.ROOT)
    path.parent.mkdir(parents=True)
    raw = installed.read_bytes()
    example, = [e for e in yaml.safe_load(raw)["canonical_examples"] if e["protein_id"] == protein]
    before = b"".join(line for line in raw.splitlines(keepends=True)
                      if not line.startswith(tuple(f"    {field}:".encode() for field in pilot.PIN_FIELDS)))
    path.write_bytes(before)
    monkeypatch.setattr(pilot, "ROOT", tmp_path)
    monkeypatch.setattr(pilot, "PILOTS", {trait: (protein, path)})
    monkeypatch.setattr(sys, "argv", [
        "pilot", "--profiles", "profiles.jsonl", "--dat-gz", "release.dat.gz",
        "--expect", "unlinked", "--link", str(path),
    ])
    profile = {"traits": [trait], "length": example["sequence_length"], "name": example["protein_label"],
               "taxon": example["taxon_id"], "taxon_label": example["taxon_label"], "reviewed": True}
    source = SimpleNamespace(reference=example, profile=profile, entry=SimpleNamespace(family_curies=[trait]),
                             version_date=date(2003, 1, 10), profile_row_sha256="a" * 64, registry_row_sha256="b" * 64)
    return path, raw, protein, source


def test_pilot_cli_reads_only_indexed_sources_and_uses_registered_writer(pilot_cli, monkeypatch, capsys):
    path, installed, protein, source = pilot_cli
    calls = []

    def load(targets, profiles, dat, registry):
        calls.append((targets, profiles, dat, registry))
        return {protein: source}, {}

    apply = pilot.apply_eligible

    def checked_writer(rows, root):
        calls.append((rows[0]["record_path"], root))
        return apply(rows, root)

    monkeypatch.setattr(index, "load_sources", load)
    monkeypatch.setattr(pilot, "apply_eligible", checked_writer)
    pilot.main()
    assert calls == [({protein}, Path("profiles.jsonl"), Path("release.dat.gz"), pilot.REGISTRY),
                     (str(path.relative_to(pilot.ROOT)), pilot.ROOT)]
    assert path.read_bytes() == installed
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["records"][0]["state"] == "linked"
    assert receipt["registry_row_sha256"] == source.registry_row_sha256
    assert receipt["profile_row_sha256"] == source.profile_row_sha256


def test_pilot_cli_refuses_held_source_before_writing(pilot_cli, monkeypatch):
    path, _, protein, _ = pilot_cli
    before = path.read_bytes()
    monkeypatch.setattr(index, "load_sources", lambda *args: ({protein: "ambiguous accession"}, {}))
    with pytest.raises(ValueError, match="ambiguous accession"):
        pilot.main()
    assert path.read_bytes() == before


@pytest.mark.parametrize("directory", [False, True])
def test_pilot_cli_rejects_alias_without_replacing_it(pilot_cli, directory):
    path, _, _, _ = pilot_cli
    before = path.read_bytes()
    alias = pilot.ROOT / "alias"
    alias.symlink_to(path.parent if directory else path)
    sys.argv[-1] = str(alias / path.name if directory else alias)
    with pytest.raises(ValueError, match="regular pilot path"):
        pilot.main()
    assert alias.is_symlink() and path.read_bytes() == before
