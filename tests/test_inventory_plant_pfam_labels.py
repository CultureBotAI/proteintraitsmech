"""Verify the named-label selector and its exact primary accession joins."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import inventory_plant_pfam_labels as inventory  # noqa: E402


TRAIT = "Pfam:PF01277"
PROTEIN = "UniProtKB:P29525"
REF = {"protein_id": PROTEIN, "taxon_id": "NCBITaxon:3702", "reviewed": True, "sequence_length": 173,
       "taxon_label": "Arabidopsis thaliana", "protein_label": "Oleosin", "uniprot_release": "2026_03",
       "sequence_version": 1, "sequence_sha256": "a" * 64}
EXAMPLE = {k: REF[k] for k in ("protein_id", "protein_label", "taxon_id", "taxon_label", "reviewed", "sequence_length")}
EXAMPLE.update(source="SWISSPROT_PROFILE", fetched_at="2026-07-27", family_classifications=[TRAIT])
PROFILE = {"accession": PROTEIN, "length": 173, "name": "Oleosin", "taxon": REF["taxon_id"],
           "taxon_label": REF["taxon_label"], "reviewed": True, "traits": [TRAIT]}


def disposition(examples, ref=REF, profile=PROFILE):
    return inventory.classify(TRAIT, "oleosin.yaml", {"identifier": TRAIT, "label": "Oleosin",
                             "canonical_examples": examples}, "record hash", "record blob",
                              {PROTEIN: ref}, {PROTEIN: (profile, 1, "hash")})


def test_exact_profile_api_and_alternative_coverage():
    assert disposition([EXAMPLE])["disposition"] == "SWISSPROT_PROFILE"
    api = {**EXAMPLE, "source": "UNIPROTKB_API", "fetched_at": "2026-07-03", "note": "UniProt REST search: xref:pfam-PF01277"}
    assert disposition([api])["disposition"] == "UNIPROTKB_API"
    assert disposition([api, {"sequence": "ACDE"}])["disposition"] == "already_sequence_backed"
    assert disposition([api, EXAMPLE])["matches"][0]["hold"] == "multiple historical examples for the same accession"
    assert disposition([{"protein_id": "UniProtKB:P29525-2"}])["matches"] == []
    assert disposition([api], {**REF, "taxon_id": "NCBITaxon:9606"})["matches"] == []


@pytest.mark.parametrize(("example", "profile"), [
    ({**EXAMPLE, "reviewed": 1}, PROFILE),
    ({**EXAMPLE, "sequence_length": 170}, PROFILE),
    ({**EXAMPLE, "family_classifications": []}, PROFILE),
    ({**EXAMPLE, "features": []}, PROFILE),
    ({**EXAMPLE, "source": "UNIPROTKB_API", "fetched_at": "2026-07-03", "note": "unrelated"}, PROFILE),
    (EXAMPLE, {**PROFILE, "traits": []}),
    (EXAMPLE, {**PROFILE, "reviewed": 1}),
])
def test_unconfirmed_joins_have_explicit_reasons(example, profile):
    result = disposition([example], profile=profile)
    assert result["disposition"] == "held_registry_match"
    assert result["matches"][0]["hold"]


@pytest.mark.parametrize("rows", [{}, False, None, [{}], [None], [{"protein_id": " "}],
                                 [{**EXAMPLE, "sequence_version": True}], [{**EXAMPLE, "sequence_version": 1.0}],
                                 [{**EXAMPLE, "sequence": "A", "sequence_length": True}],
                                 [{**EXAMPLE, "sequence": "AC", "sequence_length": 2.0}]])
def test_invalid_canonical_input_fails_before_coverage(rows):
    with pytest.raises(ValueError, match="example"):
        inventory.validate_examples({"canonical_examples": rows}, "broken.yaml")


def test_name_scope_uses_parsed_label_at_exact_revision(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", tmp_path, "-c", "user.name=Inventory test", "-c",
                                        "user.email=test@example.invalid", "-c", "core.hooksPath=/dev/null",
                                        "-c", "commit.gpgsign=false", *args]).decode().strip()

    directory = tmp_path / "data/traits/sequence/family/pfam"
    directory.mkdir(parents=True)
    for number, text in (("01277", "label: >-\n  Seed storage oil body protein"),
                         ("22222", 'label: "other"\ndefinition: Oleosin')):
        (directory / f"named-pf{number}.yaml").write_text(
            f"identifier: Pfam:PF{number}\ntrait_axis: SEQUENCE\n{text}\n")
    git("init", "-q")
    git("add", "data")
    git("commit", "-qm", "two records")
    original = git("rev-parse", "HEAD")
    (directory / "named-pf22222.yaml").write_text("label: photosystem\n")
    count, all_rows = inventory.select_records(tmp_path, original, None)
    one_count, one_row = inventory.select_records(tmp_path, original, TRAIT)
    assert count == one_count == 2
    assert all_rows == one_row and list(all_rows) == [TRAIT]
    assert all_rows[TRAIT][1]["label"] == "Seed storage oil body protein"

    # Even a record that would be excluded from the label filter must have
    # its real blob bytes. Git archive substitutes the commit hash in this note.
    (tmp_path / ".gitattributes").write_text("*.yaml export-subst\n")
    (directory / "named-pf22222.yaml").write_text(
        "identifier: Pfam:PF22222\ntrait_axis: SEQUENCE\nlabel: other\nnote: '$Format:%H$'\n")
    git("add", ".gitattributes", "data")
    git("commit", "-qm", "export changes one unselected record")
    with pytest.raises(ValueError, match="archive bytes differ from the source Git blob"):
        inventory.select_records(tmp_path, git("rev-parse", "HEAD"), None)


def test_published_native_snapshot():
    path = Path(__file__).resolve().parents[1] / "research/plant-pfam-label-inventory.json"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == "20b8d25b392c2de1f216eb43d9712908ddffee540bce691c98b27da240feb075"
    result = json.loads(raw)
    rows = result["traits"]
    assert len(rows) == len({row["trait_id"] for row in rows}) == result["summary"]["selected_traits"]
    assert sum(not row["sequence_backed"] for row in rows) == result["summary"]["strict_gaps"]
    assert len({row["path"] for row in rows}) == len(rows)
