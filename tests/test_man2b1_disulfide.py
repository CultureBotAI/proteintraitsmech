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
    with (ROOT / "data/grounding/protein_registry.jsonl").open(encoding="utf-8") as records:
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


EMA_COVER = "EMA/205473/2018\nLamzede\nInternational non-proprietary name: velmanase alfa\n"
EMA_DETAIL = (
    "Characterisation\nThe recombinant velmanase alfa product has 4 disulphide bridges.\n"
    "Disulphide bridges have been investigated by LC/MS-MS.\nEMA/205473/2018\n"
)


def pdf_with_page_text(pages):
    """Generate a small PDF with a real page tree, font, content stream and xref table."""
    page_number = max(pages)
    page_ids = list(range(4, 4 + page_number))
    kids = " ".join(f"{page} 0 R" for page in page_ids)
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {page_number} >>".encode("ascii"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
    ]
    streams = []
    for number, page in enumerate(page_ids, 1):
        contents = ""
        if number in pages:
            operations = ["BT /F1 9 Tf 16 TL 25 750 Td"]
            for line in pages[number].splitlines():
                escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                operations.append(f"({escaped}) Tj T*")
            stream = ("\n".join([*operations, "ET"]) + "\n").encode("ascii")
            streams.append(f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"endstream")
            contents = f" /Contents {page_ids[-1] + len(streams)} 0 R"
        objects.append(("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                        f"/Resources << /Font << /F1 3 0 R >> >>{contents} >>").encode("ascii"))
    objects.extend(streams)
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        pdf.extend(f"{offset:010} 00000 n \n".encode())
    pdf.extend(f"trailer\n<< /Root 1 0 R /Size {len(objects) + 1} >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)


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
    sequence = reference["sequence"]
    who.write_bytes(pdf_with_page_text({72: product_page(sequence[49:])}))
    ema.write_bytes(pdf_with_page_text({1: EMA_COVER, 14: EMA_DETAIL}))
    archive.write_bytes(archive_entry(sequence).encode("ascii"))
    for path, name in ((who, "WHO_SHA256"), (ema, "EMA_SHA256"), (archive, "UNISAVE_SHA256")):
        monkeypatch.setattr(provider, name, hashlib.sha256(path.read_bytes()).hexdigest())
    return who, ema, archive


def test_public_review_packet_matches_reference_and_record(reference):
    published_bytes = (ROOT / "data/curation/man2b1_disulfide_candidate.json").read_bytes()
    # The same projection runs after verification of the two PDFs and UniSave original.
    # Public CI can check every projected field using the recorded pair and protein registry.
    precursor = provider._reference(provider.REGISTRY)
    projected = provider.project_candidate(precursor, [268, 273])
    packet = {"candidate": projected, "decision_template": provider.decision_template(projected)}
    expected = json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    assert published_bytes == expected.encode("utf-8")
    published = json.loads(published_bytes.decode("utf-8"))
    row = published["candidate"]
    assert row["trait_id"] == "proteintraitsmech:DISULFIDE_BOND"
    assert row["protein_id"] == reference["protein_id"]
    assert row["sequence_version"] == reference["sequence_version"] == 3
    assert row["taxon_id"] == reference["taxon_id"] == "NCBITaxon:9606"
    assert row["uniprot_release"] == reference["uniprot_release"] == "2026_03"
    assert row["sequence_sha256"] == hashlib.sha256(reference["sequence"].encode()).hexdigest()
    record = ROOT / "data/traits/structure/disulfide/disulfide-bond.yaml"
    assert row["record_path"] == str(record.relative_to(ROOT).as_posix())
    assert row["record_sha256"] == hashlib.sha256(record.read_bytes()).hexdigest()
    assert row["residue_positions"] == [268, 273]
    assert not row.get("intervals")
    assert row["scope"] == "LOCALIZED" and row["coordinate_frame"] == "UNIPROT_CANONICAL"
    assert row["evidence_source"] == "WHO Recommended INN" and row["source_release"] == "List 75 (2016)"
    assert "mapping_method" not in row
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
    assert annotation["mapping_method"] == "UNIPROT_FEATURE"
    assert annotation["sha256"] == provider.UNISAVE_SHA256
    assert annotation["evidence_code"] == "ECO:0000250" and annotation["by_similarity_to"] == "UniProtKB:Q29451"
    projection = row["coordinate_projection"]
    assert projection["method"] == "FULL_MATURE_SEQUENCE_IDENTITY"
    assert projection["source_positions"] == [219, 224] and projection["target_positions"] == [268, 273]
    assert projection["source_start"] == 1 and projection["source_end"] == 962
    assert projection["target_start"] == 50 and projection["target_end"] == 1011
    assert projection["target_sequence_sha256"] == row["sequence_sha256"]
    assert projection["source_sequence_sha256"] == assignment["mature_sequence_sha256"]
    assert characterisation["bridge_count"] == 4
    assert set(row["scope_exclusions"]) == {
        "endogenous human-tissue bond occupancy", "bond-specific folding or catalytic mechanism",
        "disease-variant effects",
    }
    assertion = grounding._value_digest({
        "material": material, "sources": row["sources"], "coordinate_projection": projection,
        "scope_exclusions": row["scope_exclusions"],
    })
    assert row["source_trait_id"].endswith(":" + assertion)
    assert published["decision_template"] == provider.decision_template(row)
    for field in ("decision", "reviewer", "reviewed_at", "review_notes"):
        assert published["decision_template"][field] is None


@pytest.mark.parametrize(("index", "pin"), [
    (0, "WHO_SHA256"), (1, "EMA_SHA256"), (2, "UNISAVE_SHA256"),
])
def test_generated_candidate_is_repeatable_and_binds_document(sources, monkeypatch, index, pin):
    first = provider.build_candidate(*sources)
    assert provider.build_candidate(*sources) == first
    assert first["residue_positions"] == [268, 273]
    path = sources[index]
    source = path.read_bytes()
    if index == 2:
        path.write_bytes(source.replace(b"SQ   SEQUENCE", b"CC   Synthetic record revision.\nSQ   SEQUENCE"))
    else:
        path.write_bytes(source + b"\n% revised fixture\n")
    monkeypatch.setattr(provider, pin, hashlib.sha256(path.read_bytes()).hexdigest())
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


def test_who_bridge_table_accepts_wrapping_and_rejects_conflicting_partners(reference):
    precursor = reference["sequence"]
    wrapped = product_page(precursor[49:]).replace("6-309 219-224", "\n6-309\n\n219-224")
    assert provider.project_who(wrapped, precursor) == [268, 273]
    for extra in ("219-224", "219-309", "224-309", "55-224"):
        with pytest.raises(ValueError):
            provider.project_who(wrapped + "\n" + extra, precursor)
    misplaced_host = "previous product (CHO)\n" + wrapped.replace("velmanase alfa (CHO)", "velmanase alfa")
    with pytest.raises(ValueError):
        provider.project_who(misplaced_host, precursor)


def test_wrong_extraction_page_and_invalid_pdf_fail_with_diagnostic():
    pdf = pdf_with_page_text({1: "synthetic cover"})
    assert "synthetic cover" in provider._pdf_page(pdf, 1)
    with pytest.raises(ValueError, match="pdftotext page 72 failed"):
        provider._pdf_page(pdf, 72)
    with pytest.raises(ValueError, match="pdftotext page 1 failed"):
        provider._pdf_page(b"invalid PDF fixture", 1)


@pytest.mark.parametrize(("page", "target"), [
    (1, "Lamzede"), (1, "EMA/205473/2018"), (1, "velmanase alfa"),
    (14, "Characterisation"), (14, "EMA/205473/2018"), (14, "4 disulphide bridges"),
    (14, "LC/MS-MS"),
])
def test_staging_requires_named_ema_product_and_assay(sources, monkeypatch, page, target):
    pages = {1: EMA_COVER, 14: EMA_DETAIL}
    pages[page] = pages[page].replace(target, "missing")
    ema = sources[1]
    ema.write_bytes(pdf_with_page_text(pages))
    monkeypatch.setattr(provider, "EMA_SHA256", hashlib.sha256(ema.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="EMA"):
        provider.build_candidate(*sources)


def test_unisave_similarity_cannot_be_replaced_with_experimental_annotation(sources, monkeypatch):
    _, _, archive = sources
    altered = archive.read_bytes().replace(b"ECO:0000250|UniProtKB:Q29451", b"ECO:0000269|PubMed:19722277")
    archive.write_bytes(altered)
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


def test_cli_emits_utf8_bytes_under_cp1252(sources, tmp_path):
    # The subprocess uses synthetic file pins and the normal verification, extraction and CLI.
    setup = """
import hashlib
from pathlib import Path
import stage_man2b1_disulfide as staging

for name, file in (("WHO_SHA256", "who.pdf"), ("EMA_SHA256", "ema.pdf"), ("UNISAVE_SHA256", "unisave.txt")):
    setattr(staging, name, hashlib.sha256(Path(file).read_bytes()).hexdigest())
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


def test_rejects_invalid_decision_fields(sources):
    row = provider.build_candidate(*sources)
    decision = provider.decision_template(row)
    decision.update(decision="APPROVED", reviewer="test-curator", reviewed_at="2026-12-12",
                    review_notes="Inspected both documents.")
    for changes in ({"decision": "MAYBE"}, {"review_notes": "  "}, {"promoted": True},
                    {"reviewed_at": "20261212"}, {"reviewed_at": "2026-02-30"}):
        with pytest.raises(ValueError):
            provider.validate_decision(row, {**decision, **changes})
    without_notes = {field: value for field, value in decision.items() if field != "review_notes"}
    with pytest.raises(ValueError):
        provider.validate_decision(row, without_notes)
