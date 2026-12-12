"""Review staging for the WHO velmanase alfa disulfide assignment (#1546)."""

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ground_uniprot_examples as grounding  # noqa: E402
import stage_man2b1_disulfide as provider  # noqa: E402


@pytest.fixture(scope="module")
def reference():
    with (ROOT / "data/grounding/protein_registry.jsonl").open() as records:
        return next(row for row in map(json.loads, records) if row["protein_id"] == "UniProtKB:O00754")


def product_page(sequence):
    """Render original test text from the public reference in the table's layout."""
    lines = ["velmanase alfa (CHO)"]
    for offset in range(0, len(sequence), 50):
        row = sequence[offset:offset + 50]
        groups = [row[i:i + 10] for i in range(0, len(row), 10)]
        lines.append("    " + "  ".join(groups) + f"  {offset + len(row)}")
    lines.extend(["Disulfide bridges location", "6-309 219-224 363-423 444-452"])
    return "\n".join(lines)


def archive_entry(sequence):
    """Minimal synthetic flat file with a source feature and its own attribution."""
    return (
        "ID   MA2B1_HUMAN             Reviewed;        1011 AA.\n"
        "AC   O00754;\n"
        "DT   31-OCT-2006, sequence version 3.\n"
        "DT   02-SEP-2026, entry version 235.\n"
        "OX   NCBI_TaxID=9606;\n"
        "FT   SIGNAL          1..49\n"
        'FT                   /evidence="ECO:0000269|PubMed:19722277"\n'
        "FT   DISULFID        268..273\n"
        'FT                   /evidence="ECO:0000250|UniProtKB:Q29451"\n'
        "SQ   SEQUENCE   1011 AA;  113744 MW;  E11C77C19D8BD88C CRC64;\n"
        + "\n".join("     " + sequence[i:i + 60] for i in range(0, len(sequence), 60))
        + "\n//\n"
    )


@pytest.fixture
def sources(tmp_path, monkeypatch, reference):
    """Test source pins deliberately differ from all production pins."""
    who = tmp_path / "who.pdf"
    ema = tmp_path / "ema.pdf"
    archive = tmp_path / "unisave.txt"
    who.write_bytes(b"%PDF-1.7\nsynthetic WHO test input\n")
    ema.write_bytes(b"%PDF-1.7\nsynthetic EMA test input\n")
    sequence = reference["sequence"]
    archive.write_text(archive_entry(sequence))
    for path, name in ((who, "WHO_SHA256"), (ema, "EMA_SHA256"), (archive, "UNISAVE_SHA256")):
        monkeypatch.setattr(provider, name, hashlib.sha256(path.read_bytes()).hexdigest())
    monkeypatch.setattr(provider, "_who_page", lambda _: product_page(sequence[49:]))
    return who, ema, archive


def test_public_review_packet_matches_reference_and_record(reference):
    published = json.loads((ROOT / "data/curation/man2b1_disulfide_candidate.json").read_text())
    # The same projection runs after verification of the two PDFs and UniSave original.
    # Public CI can check every projected field using the recorded pair and protein registry.
    precursor = provider._reference(provider.REGISTRY)
    projected = provider.project_candidate(precursor, [268, 273])
    assert published == {"candidate": projected, "decision_template": provider.decision_template(projected)}
    row = published["candidate"]
    assert row["trait_id"] == "proteintraitsmech:DISULFIDE_BOND"
    assert row["protein_id"] == reference["protein_id"]
    assert row["uniprot_release"] == reference["uniprot_release"] == "2026_03"
    assert row["sequence_sha256"] == hashlib.sha256(reference["sequence"].encode()).hexdigest()
    record = ROOT / "data/traits/structure/disulfide/disulfide-bond.yaml"
    assert row["record_sha256"] == hashlib.sha256(record.read_bytes()).hexdigest()
    assert row["residue_positions"] == [268, 273]
    assert not row.get("intervals")
    assert row["scope"] == "LOCALIZED" and row["coordinate_frame"] == "UNIPROT_CANONICAL"
    assert row["mapping_method"] == "UNIPROT_FEATURE" and row["evidence_source"] == "UniProtKB"
    assert [pos in row["residue_positions"] for pos in range(268, 274)] == [
        True, False, False, False, False, True,
    ]
    assert row["candidate_id"] == grounding.derive_candidate_id(row)
    assert row["resolution_digest"] == grounding._resolution_digest(row)
    assignment = row["sources"]["product_assignment"]
    assert assignment["sha256"] == provider.WHO_SHA256
    assert assignment["mature_positions"] == [219, 224]
    assert assignment["mature_sequence_sha256"] == hashlib.sha256(reference["sequence"][49:].encode()).hexdigest()
    material = row["material"]
    assert material["product"] == "velmanase alfa" and "CHO" in material["expression_host"]
    characterisation = row["sources"]["product_characterisation"]
    assert characterisation["sha256"] == provider.EMA_SHA256 and "aggregate" in characterisation["scope"]
    annotation = row["sources"]["uniprot_feature"]
    assert annotation["sha256"] == provider.UNISAVE_SHA256
    assert annotation["evidence_code"] == "ECO:0000250" and annotation["by_similarity_to"] == "UniProtKB:Q29451"
    assertion = grounding._value_digest({"material": material, "sources": row["sources"]})
    assert row["source_trait_id"].endswith(":" + assertion)
    assert published["decision_template"] == provider.decision_template(row)
    for field in ("decision", "reviewer", "reviewed_at", "review_notes"):
        assert published["decision_template"][field] is None


def test_generated_candidate_is_repeatable_and_binds_document(sources, monkeypatch):
    first = provider.build_candidate(*sources)
    assert provider.build_candidate(*sources) == first
    assert first["residue_positions"] == [268, 273]
    who, _, _ = sources
    who.write_bytes(who.read_bytes() + b"revised fixture")
    monkeypatch.setattr(provider, "WHO_SHA256", hashlib.sha256(who.read_bytes()).hexdigest())
    revised = provider.build_candidate(*sources)
    assert first["candidate_id"] != revised["candidate_id"]
    assert first["resolution_digest"] != revised["resolution_digest"]
    stale = provider.decision_template(first)
    stale.update(decision="APPROVED", reviewer="test-curator", reviewed_at="2026-12-12",
                 review_notes="Reviewed the prior test document.")
    with pytest.raises(ValueError):
        provider.validate_decision(revised, stale)


@pytest.mark.parametrize("index", [0, 1, 2], ids=["who", "ema", "unisave"])
def test_unpinned_source_bytes_rejected(sources, index):
    changed = sources[index]
    changed.write_bytes(changed.read_bytes() + b"\nchanged\n")
    with pytest.raises(ValueError):
        provider.build_candidate(*sources)


@pytest.mark.parametrize(("old", "new"), [
    ("219-224", "219-225"),
    ("GGYETCPTVQ", "GAYETCPTVQ"),
    ("  100\n", "  101\n"),
])
def test_source_projection_rejects_wrong_pair_sequence_and_numbering(reference, old, new):
    page = product_page(reference["sequence"][49:])
    assert old in page
    with pytest.raises(ValueError):
        provider.project_who(page.replace(old, new), reference["sequence"])


def test_unisave_similarity_cannot_be_replaced_with_experimental_annotation(sources, monkeypatch):
    _, _, archive = sources
    altered = archive.read_text().replace("ECO:0000250|UniProtKB:Q29451", "ECO:0000269|PubMed:19722277")
    archive.write_text(altered)
    monkeypatch.setattr(provider, "UNISAVE_SHA256", hashlib.sha256(archive.read_bytes()).hexdigest())
    with pytest.raises(ValueError):
        provider.build_candidate(*sources)


def test_trait_revision_invalidates_review_even_with_same_source_assignment(sources, tmp_path):
    initial = provider.build_candidate(*sources)
    trait = ROOT / "data/traits/structure/disulfide/disulfide-bond.yaml"
    changed = tmp_path / trait.name
    changed.write_bytes(trait.read_bytes() + b"\n# an unrelated record revision\n")
    revised = provider.build_candidate(*sources, trait_record=changed)
    assert revised["candidate_id"] == initial["candidate_id"]
    assert revised["resolution_digest"] != initial["resolution_digest"]
    decision = provider.decision_template(initial)
    decision.update(decision="REJECTED", reviewer="test-curator", reviewed_at="2026-12-12",
                    review_notes="Decision on the earlier record revision.")
    with pytest.raises(ValueError):
        provider.validate_decision(revised, decision)


def test_duplicate_trait_identifier_rejected_even_when_expected_identifier_is_last(sources, tmp_path):
    original = (ROOT / provider.TRAIT_PATH).read_bytes()
    record = tmp_path / "ambiguous.yaml"
    record.write_bytes(b"identifier: proteintraitsmech:OTHER_TRAIT\n" + original)
    with pytest.raises(ValueError, match="(?i)duplicate") as failure:
        provider.build_candidate(*sources, trait_record=record)
    assert str(record) in str(failure.value)


@pytest.mark.parametrize(("field", "value"), [
    ("uniprot_release", "2026_04"), ("taxon_id", "NCBITaxon:9913"), ("sequence_version", 4),
])
def test_reference_identity_is_release_and_organism_specific(sources, reference, tmp_path, field, value):
    path = tmp_path / "reference.jsonl"
    path.write_text(json.dumps({**reference, field: value}) + "\n")
    with pytest.raises(ValueError):
        provider.build_candidate(*sources, registry=path)


def test_cli_stages_blank_worksheet_and_checks_completed_decision(sources, tmp_path, capsys):
    who, ema, archive = sources
    argv = ["--who-pdf", str(who), "--ema-pdf", str(ema), "--uniprot-entry", str(archive)]
    assert provider.main(argv) == 0
    packet = json.loads(capsys.readouterr().out)
    decision = packet["decision_template"]
    assert decision["decision"] is None
    decision.update(decision="DEFERRED", reviewer="test-curator", reviewed_at="2026-12-12",
                    review_notes="Awaiting a second source.")
    path = tmp_path / "decision.json"
    path.write_text(json.dumps(decision))
    assert provider.main([*argv, "--decision", str(path)]) == 0
    assert json.loads(capsys.readouterr().out) == decision
    duplicate = path.read_text()[:-1] + ', "decision": "APPROVED"}'
    path.write_text(duplicate)
    with pytest.raises(SystemExit) as stopped:
        provider.main([*argv, "--decision", str(path)])
    assert stopped.value.code != 0 and capsys.readouterr().out == ""
    decision["resolution_digest"] = "0" * 64
    path.write_text(json.dumps(decision))
    with pytest.raises(SystemExit) as stopped:
        provider.main([*argv, "--decision", str(path)])
    assert stopped.value.code != 0 and capsys.readouterr().out == ""


def test_cli_emits_utf8_bytes_under_cp1252(sources, reference, tmp_path):
    # Give the child process the same synthetic source pins and WHO extraction used
    # by the in-process fixture. Verification, staging, argv and stdout are real.
    (tmp_path / "who-page.txt").write_text(product_page(reference["sequence"][49:]), encoding="ascii")
    setup = """
import hashlib
from pathlib import Path
import stage_man2b1_disulfide as staging

for name, file in (("WHO_SHA256", "who.pdf"), ("EMA_SHA256", "ema.pdf"), ("UNISAVE_SHA256", "unisave.txt")):
    setattr(staging, name, hashlib.sha256(Path(file).read_bytes()).hexdigest())
staging._who_page = lambda _: Path("who-page.txt").read_text(encoding="ascii")
raise SystemExit(staging.main())
"""
    who, ema, archive = sources
    result = subprocess.run(
        [sys.executable, "-c", setup, "--who-pdf", str(who), "--ema-pdf", str(ema),
         "--uniprot-entry", str(archive)],
        cwd=tmp_path, check=True, capture_output=True,
        env={**os.environ, "PYTHONPATH": str(ROOT / "scripts"), "PYTHONIOENCODING": "cp1252"},
    )
    candidate = provider.build_candidate(*sources)
    packet = {"candidate": candidate, "decision_template": provider.decision_template(candidate)}
    expected = json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    assert "\u2013" in expected
    assert result.stdout == expected.encode("utf-8")


@pytest.mark.parametrize("verdict", ["APPROVED", "DEFERRED", "REJECTED"])
def test_curator_can_record_a_decision_only_on_identified_candidate(sources, verdict):
    row = provider.build_candidate(*sources)
    decision = provider.decision_template(row)
    with pytest.raises(ValueError):
        provider.validate_decision(row, decision)
    decision.update(decision=verdict, reviewer="test-curator", reviewed_at="2026-12-12",
                    review_notes="Reviewed test evidence and scope.")
    provider.validate_decision(row, decision)
    for field in ("candidate_id", "resolution_digest", "reviewer", "reviewed_at"):
        with pytest.raises(ValueError):
            provider.validate_decision(row, {**decision, field: ""})
