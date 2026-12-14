"""Strict file-reading checks for the independent #1603 plant-carbon verifier."""

import gzip
from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import verify_plant_carbon_evidence as qa  # noqa: E402
from verify_plant_carbon_evidence import canonical_fasta, dat_entries  # noqa: E402


def test_result_hashes_identify_parsed_snapshots_after_replacement(tmp_path, monkeypatch):
    manifest, receipt = tmp_path / "manifest.tsv", tmp_path / "receipt.json"
    original_manifest = b"trait_id\nInterPro:IPR003823\n"
    original_receipt = b'{"original":true}\n'
    manifest.write_bytes(original_manifest)
    receipt.write_bytes(original_receipt)
    monkeypatch.setitem(qa.COHORTS, "plant-carbon", replace(qa.COHORTS["plant-carbon"], manifest=manifest))

    def replace_after_parse(report, members, manifest_hash, trait, pfam):
        assert report == {"original": True}
        assert members == [{"trait_id": "InterPro:IPR003823"}]
        assert manifest_hash == qa.digest(original_manifest)
        manifest.write_bytes(b"trait_id\nunknown\n")
        receipt.write_bytes(b"{}\n")
        return []

    monkeypatch.setattr(qa, "checked_rows", replace_after_parse)
    monkeypatch.setattr(qa, "ROOT", tmp_path)
    for reader in ("canonical_fasta", "dat_entries", "indexed_lines"):
        monkeypatch.setattr(qa, reader, lambda *args: {})
    args = SimpleNamespace(receipt=receipt, profiles=tmp_path / "profiles", dat=tmp_path / "dat",
                           fasta=tmp_path / "fasta", trait=None, cohort="plant-carbon",
                           include_historical_examples=False)
    result = qa.audit(args)
    assert result["cohort_sha256"] == qa.digest(original_manifest)
    assert result["dry_run_sha256"] == qa.digest(original_receipt)


def test_consume_only_primary_accession_and_keep_native_stanza(tmp_path):
    stanza = b"ID   PLANT Reviewed;\nAC   P00001; P00002;\nAC   P00003;\n//\n"
    other = b"ID   OTHER Reviewed;\nAC   P00004;\n//\n"
    dat = tmp_path / "release.dat.gz"
    dat.write_bytes(gzip.compress(stanza + other))
    requested = {"UniProtKB:P00001", "UniProtKB:P00002", "UniProtKB:P00003"}
    assert dat_entries(dat, requested, qa.digest(dat.read_bytes())) == {"UniProtKB:P00001": stanza}
    dat.write_bytes(gzip.compress(stanza + other + stanza))
    with pytest.raises(ValueError, match="ambiguous primary"):
        dat_entries(dat, requested, qa.digest(dat.read_bytes()))


def test_fasta_checks_full_canonical_sequence_taxon_and_version(tmp_path):
    first = b">sp|P00001|LIGHT_ARATH plant protein OS=Arabidopsis thaliana OX=3702 SV=2\nMA\nPQ\n"
    other = b">sp|P00002|OTHER example OX=1234 SV=3\nVLM\n"
    fasta = tmp_path / "release.fasta.gz"
    fasta.write_bytes(gzip.compress(first + other))
    assert canonical_fasta(fasta, {"UniProtKB:P00001"}, qa.digest(fasta.read_bytes())) == {"UniProtKB:P00001": ("MAPQ", 2)}
    with pytest.raises(ValueError, match="taxonomy"):
        canonical_fasta(fasta, {"UniProtKB:P00002"}, qa.digest(fasta.read_bytes()))
    fasta.write_bytes(gzip.compress(first + first))
    with pytest.raises(ValueError, match="nonunique"):
        canonical_fasta(fasta, {"UniProtKB:P00001"}, qa.digest(fasta.read_bytes()))


@pytest.mark.parametrize("kind", ["registry", "profiles", "dat", "fasta"])
def test_native_parsers_hash_the_single_open_snapshot_including_unselected_bytes(tmp_path, monkeypatch, kind):
    pid = "UniProtKB:P00001"
    if kind == "fasta":
        data = b">sp|P00001|LIGHT plant OX=3702 SV=2\nMA\n"
        original, replacement = (gzip.compress(data, mtime=t) for t in (1, 2))
        read, arguments = canonical_fasta, ({pid},)
    elif kind == "dat":
        data = b"ID   PLANT Reviewed;\nAC   P00001;\n//\n"
        original, replacement = (gzip.compress(data, mtime=t) for t in (1, 2))
        read, arguments = dat_entries, ({pid},)
    else:
        key = "protein_id" if kind == "registry" else "accession"
        original = f'{{"{key}":"{pid}"}}\n{{"{key}":"other"}}\n'.encode()
        replacement = original.replace(b"other", b"absent")
        read, arguments = qa.indexed_lines, (key, {pid})
    path = tmp_path / kind
    path.write_bytes(original)
    substitute = tmp_path / "other"
    substitute.write_bytes(replacement)
    opened = []
    open_path = Path.open

    def replace_after_open(candidate, *args, **kwargs):
        handle = open_path(candidate, *args, **kwargs)
        if candidate == path:
            opened.append(candidate)
            if len(opened) == 1:
                substitute.replace(path)
        return handle

    monkeypatch.setattr(Path, "open", replace_after_open)
    assert set(read(path, *arguments, qa.digest(original))) == {pid}
    assert opened == [path]
    with pytest.raises(ValueError, match="input hash differs"):
        read(path, *arguments, qa.digest(original))
    assert opened == [path, path]


@pytest.mark.parametrize("change", ["mode", "registry_sha256", "summary", "manifest", "held", "applied"])
def test_run_identity_and_zero_hold_boundary(change):
    member = {"trait_id": "InterPro:IPR003823", "protein_id": "UniProtKB:O22914", "record_path": "one.yaml"}
    row = dict(member, status="eligible")
    summary = dict(eligible=1, held=0, already_linked=0, selected_pairs=1, selected_traits=1,
                   newly_sequence_backed_traits_if_linked=1)
    report = dict(rows=[row], summary=summary, mode="cohort", release=qa.RELEASE, cohort_sha256=qa.MANIFEST_SHA256,
                  registry_sha256=qa.HASHES["registry"], dat_gz_sha256=qa.HASHES["dat"],
                  profile_matrix_sha256=qa.HASHES["profiles"])
    assert qa.checked_rows(report, [member], qa.MANIFEST_SHA256, None) == [row]
    actual_digest = qa.MANIFEST_SHA256
    if change == "summary":
        report["summary"]["eligible"] = True
    elif change == "manifest":
        actual_digest = report["cohort_sha256"] = "0" * 64
    elif change == "held":
        row.update(status="held", reason="unexplained")
        summary.update(held=1, eligible=0, newly_sequence_backed_traits_if_linked=0)
    else:
        report[change] = "changed"
    with pytest.raises(ValueError):
        qa.checked_rows(report, [member], actual_digest, None)


def synthetic_source():
    pid, trait = "UniProtKB:O22914", "InterPro:IPR003823"
    raw = (b"ID   CP12 Reviewed;\nAC   O22914;\nDT   01-JAN-1998, sequence version 1.\n"
           b"OX   NCBI_TaxID=3702 {ECO:0000312};\nDR   InterPro; IPR003823; CP12.\nSQ   SEQUENCE 2 AA;\n   MA\n//\n")
    seq = "MA"
    digest = qa.digest(seq.encode("ascii"))
    pins = dict(uniprot_release=qa.RELEASE, sequence_version=1, sequence_sha256=digest)
    ref = dict(sequence=seq, sequence_length=2, taxon_id="NCBITaxon:3702", reviewed=True,
               protein_label="CP12", taxon_label="Arabidopsis", **pins)
    profile = dict(length=2, taxon="NCBITaxon:3702", reviewed=True, traits=[trait],
                   name="CP12", taxon_label="Arabidopsis")
    example = dict(fetched_at="2026-07-27", protein_label="CP12", taxon_label="Arabidopsis")
    receipt = dict(protein_id=pid, release=qa.RELEASE, sequence_sha256=digest, sequence_version=1,
                   sequence_length=2, taxon="NCBITaxon:3702", release_date="2026-09-02",
                   sequence_version_date="1998-01-01", dat_gz_sha256=qa.HASHES["dat"],
                   profile_matrix_sha256=qa.HASHES["profiles"], profile_row_sha256="prof", registry_row_sha256="ref",
                   records=[dict(trait=trait, profile_source_date="2026-07-27", coordinate_claims=0,
                                 qualification="LEGACY_UNVERIFIED", state="unlinked")])
    row = dict(trait_id=trait, protein_id=pid, record_path="one.yaml", record_sha256="before", pins=pins,
               registry_line=10, profile_line=20, legacy_receipt=receipt, dat_row_sha256=qa.digest(raw),
               status="eligible", sequence_backed_before=False, source="SWISSPROT_PROFILE",
               coordinate_disposition="no_asserted_coordinates")
    evidence = (raw, (ref, 10, "ref"), (profile, 20, "prof"), (seq, 1), example)
    return row, evidence


@pytest.mark.parametrize("change", ["source", "coordinate_disposition", "records", "dat_gz_sha256",
                                    "taxon_prefix", "taxon_list"])
def test_native_metadata_and_original_association_are_checked(change):
    row, evidence = synthetic_source()
    raw = evidence[0]
    receipt = row["legacy_receipt"]
    assert qa.check_source(row, *evidence)[1] == row["pins"]
    if change.startswith("taxon_"):
        taxon = b"37020" if change == "taxon_prefix" else b"3702, 1234"
        with pytest.raises(ValueError, match="taxonomy"):
            qa.check_source(row, raw.replace(b"TaxID=3702", b"TaxID=" + taxon), *evidence[1:])
        return
    if change == "records":
        receipt["records"][0]["coordinate_claims"] = False
    elif change == "dat_gz_sha256":
        receipt[change] = "unknown"
    else:
        row[change] = "unknown"
    with pytest.raises(ValueError, match="scientific receipt"):
        qa.check_source(row, *evidence)


@pytest.mark.parametrize("change", ["legacy_listed", "profile_missing", "dat_missing", "reason_changed", "apply"])
def test_pfam_hold_requires_correct_family_in_both_sources_and_omission_from_legacy_example(change):
    row, evidence = synthetic_source()
    raw, registry, profile, fasta, example = evidence
    trait, pid = qa.PFAM_HOLD
    raw = raw.replace(b"AC   O22914;", b"AC   Q93WU4;")
    raw = raw.replace(b"InterPro; IPR003823; CP12.", b"Pfam; PF08472; S6PP_C; 1.")
    profile[0]["traits"] = [trait]
    example.update(family_classifications=["Pfam:PF05116"], note=f"observed carrier of {trait}")
    held = {k: row[k] for k in ("record_path", "record_sha256")}
    held.update(trait_id=trait, protein_id=pid, status="held", sequence_backed_before=False,
                reason=f"{trait}: membership missing from a source")
    qa.check_source(held, raw, registry, profile, fasta, example)
    if change == "legacy_listed":
        example["family_classifications"].append(trait)
    elif change == "profile_missing":
        profile[0]["traits"] = []
    elif change == "dat_missing":
        raw = raw.replace(b"Pfam; PF08472;", b"InterPro; PF08472;")
    elif change == "apply":
        held["status"] = "eligible"
    else:
        held["reason"] = "unknown"
    with pytest.raises(ValueError):
        qa.check_source(held, raw, registry, profile, fasta, example)
