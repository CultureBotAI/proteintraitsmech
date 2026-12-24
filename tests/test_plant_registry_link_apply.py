"""Boundaries of the #1569 batch identity-only writer."""

import csv
import hashlib
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from plant_registry_link_apply import (  # noqa: E402
    PIN_FIELDS, apply_dated_api_link, apply_eligible, render_dated_api_link, render_link,
)
from record_io import RecordChangedError  # noqa: E402


def original_row(tmp_path):
    manifest = ROOT / "data/methods/plant-photosynthesis-registry-cohort.tsv"
    with manifest.open() as stream:
        row = next(csv.DictReader(stream, delimiter="\t"))
    path = tmp_path / row["record_path"]
    path.parent.mkdir(parents=True, exist_ok=True)
    original = (ROOT / row["record_path"]).read_bytes()
    # Keep this fixture usable after the actual cohort has landed.
    lines = original.decode().splitlines(keepends=True)
    marker = lines.index(f"  - protein_id: {row['protein_id']}\n")
    while any(lines[marker + 1].startswith(f"    {key}:") for key in PIN_FIELDS):
        del lines[marker + 1]
    before = "".join(lines).encode()
    path.write_bytes(before)
    row.update(status="eligible", record_sha256=hashlib.sha256(before).hexdigest(),
               pins={"uniprot_release": "2026_03", "sequence_version": 1, "sequence_sha256": "a" * 64})
    return row, path, before


def test_write_adds_only_identity_and_skips_held_or_complete(tmp_path):
    row, path, before = original_row(tmp_path)
    receipt = apply_eligible([{"status": "held"}, row, {"status": "already_linked"}], tmp_path)
    after = yaml.safe_load(path.read_bytes())
    example, = [item for item in after["canonical_examples"] if item["protein_id"] == row["protein_id"]]
    assert {k: example.pop(k) for k in PIN_FIELDS} == row["pins"]
    assert after == yaml.safe_load(before)
    assert receipt["count"] == 1
    assert receipt["rows"][0]["record_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_stale_record_or_duplicate_prevents_earlier_writes(tmp_path):
    row, path, before = original_row(tmp_path)
    with pytest.raises(ValueError, match="repeated record"):
        apply_eligible([row, row], tmp_path)
    assert path.read_bytes() == before
    path.write_bytes(before + b"\n")
    with pytest.raises(ValueError, match="changed after verification"):
        apply_eligible([row], tmp_path)
    assert path.read_bytes() == before + b"\n"


def test_registry_writer_refuses_alias_and_noninteger_pin(tmp_path):
    row, path, before = original_row(tmp_path)
    alias = path.with_name("alias.yaml")
    alias.symlink_to(path)
    with pytest.raises(ValueError, match="record path"):
        apply_eligible([dict(row, record_path=str(alias.relative_to(tmp_path)))], tmp_path)
    assert alias.is_symlink()
    row["pins"]["sequence_version"] = True
    with pytest.raises(ValueError, match="typed sequence pins"):
        apply_eligible([row], tmp_path)
    assert path.read_bytes() == before


TRAIT = "Pfam:PF02672"
PROTEIN = "UniProtKB:O22914"
REFERENCE = "https://api.github.com/repos/CultureBotAI/proteintraitsmech/git/blobs/" + "1" * 40
PINS = {"uniprot_release": "2026_03", "sequence_version": 1, "sequence_sha256": "a" * 64}


def api_record():
    return b"""identifier: Pfam:PF02672
label: CP12 domain
definition: CP12 family.
definition_source: Pfam
trait_axis: SEQUENCE
trait_category: SEQ_FAMILY
term_kind: CLASS
mapping_status: SEEDED
canonical_examples:
- protein_id: UniProtKB:P25857
  protein_label: Sibling
- protein_id: UniProtKB:O22914
  protein_label: 'CP12-1'
  family_classifications:
  - Pfam:PF02672
  source: UNIPROTKB_API
  fetched_at: '2026-07-03'
"""


@pytest.mark.parametrize("indent", ["", "  "])
@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_dated_reference_adds_four_fields_and_preserves_all_original_bytes(indent, newline):
    header, examples = api_record().decode().split("canonical_examples:\n")
    before = (header + "canonical_examples:\n" + "".join(indent + line for line in examples.splitlines(True)))
    before = before.replace("\n", newline).encode()
    result = render_dated_api_link(before, TRAIT, PROTEIN, PINS, REFERENCE)
    installed = yaml.safe_load(result)["canonical_examples"][1]
    assert {key: installed[key] for key in PINS} == PINS
    assert installed["reference"] == REFERENCE
    inserted = newline.join((
        indent + '  uniprot_release: "2026_03"',
        indent + "  sequence_version: 1",
        indent + f'  sequence_sha256: "{PINS["sequence_sha256"]}"',
        indent + f'  reference: "{REFERENCE}"', "",
    )).encode()
    assert result.encode().count(inserted) == 1
    assert result.encode().replace(inserted, b"") == before


def test_dated_api_write_compares_original_bytes_and_verifies_postimage(tmp_path):
    path = tmp_path / "data/traits/sequence/family/pfam/cp12-pf02672.yaml"
    path.parent.mkdir(parents=True)
    before = api_record()
    path.write_bytes(before + b"# concurrent edit\n")
    with pytest.raises(RecordChangedError):
        apply_dated_api_link(path, before, TRAIT, PROTEIN, PINS, REFERENCE)
    assert path.read_bytes() == before + b"# concurrent edit\n"
    path.write_bytes(before)
    digest = apply_dated_api_link(path, before, TRAIT, PROTEIN, PINS, REFERENCE)
    assert path.read_bytes() == render_dated_api_link(before, TRAIT, PROTEIN, PINS, REFERENCE).encode()
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("extra", [b"  reference: original\n", b"  sequence_version: 1\n",
                                   b"  qualification_status: QUALIFIED\n", b"  trait_occurrences: []\n"])
def test_dated_api_refuses_existing_citation_identity_or_occurrence(extra):
    with pytest.raises(ValueError):
        render_dated_api_link(api_record() + extra, TRAIT, PROTEIN, PINS, REFERENCE)


def test_dated_api_refuses_ambiguous_or_unverified_input():
    before = api_record()
    with pytest.raises(ValueError, match="ambiguous YAML"):
        render_dated_api_link(before.replace(b"- protein_id: UniProtKB:O22914", b'- protein_id: "UniProtKB:O22914"'),
                              TRAIT, PROTEIN, PINS, REFERENCE)
    with pytest.raises(ValueError, match="typed sequence pins"):
        render_dated_api_link(before, TRAIT, PROTEIN, dict(PINS, sequence_version=True), REFERENCE)
    with pytest.raises(ValueError, match="immutable PTM receipt"):
        render_dated_api_link(before, TRAIT, PROTEIN, PINS, "https://example.invalid/moving")
    with pytest.raises(ValueError, match="uncited legacy API"):
        render_dated_api_link(before.replace(b"UNIPROTKB_API", b"SWISSPROT_PROFILE"), TRAIT, PROTEIN, PINS, REFERENCE)
    with pytest.raises(ValueError, match="uncited legacy API"):
        render_dated_api_link(before.replace(b"- Pfam:PF02672", b"- Pfam:PF00001"), TRAIT, PROTEIN, PINS, REFERENCE)
    with pytest.raises(ValueError, match="uncited legacy API"):
        render_dated_api_link(before.replace(b"\n  - Pfam:PF02672", b" Pfam:PF026720"), TRAIT, PROTEIN, PINS, REFERENCE)
    with pytest.raises(ValueError, match="identity fields"):
        render_link(before, TRAIT, PROTEIN, dict(PINS, reference=REFERENCE))
