"""The single-site registry must replay its pinned evidence on every load."""

import csv
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
import pdxk_sifts as provider  # noqa: E402
import stage_pdxk_site_canary as stage  # noqa: E402
from build_ecod_sifts_candidates import canonical_json  # noqa: E402


def write_mapping(path, *rows):
    path.write_text("".join(canonical_json(row) + "\n" for row in rows), encoding="utf-8")


@pytest.fixture
def registry(tmp_path, monkeypatch):
    evidence_dir = tmp_path / "evidence"
    evidence_dir.mkdir()
    source = evidence_dir / "synthetic.json"
    source.write_text(
        json.dumps(
            {
                "site_id": "4en4_2",
                "metal_shells": [
                    {
                        "symbol": "Na",
                        "metal_atom_number": 50,
                        "protein_donors": [
                            {"atom": "O", "atom_number": 10, "distance_angstrom": 2.5}
                        ],
                    }
                ],
            }
        )
    )
    source_digest = hashlib.sha256(source.read_bytes()).hexdigest()

    def build_fixture(directory, reference):
        raw = (directory / source.name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != source_digest:
            raise ValueError("synthetic source digest mismatch")
        row = {
            "kind": "metalpdb_pdxk_sifts_mapping",
            "protein_id": reference["protein_id"],
            "metalpdb_site": json.loads(raw),
        }
        row["mapping_id"] = "metalpdb-sifts-mapping:" + provider.mapping_entry_sha256(row)
        return row

    reference = {"protein_id": "UniProtKB:O00764"}
    monkeypatch.setattr(provider, "read_reference", lambda: reference)
    monkeypatch.setattr(provider, "build_mapping", build_fixture)
    path = tmp_path / "mapping.jsonl"
    (tmp_path / "inputs.json").write_text(json.dumps({"evidence_dir": str(evidence_dir)}))
    row = build_fixture(evidence_dir, reference)
    write_mapping(path, row)
    return path, row, source


def test_registry_replays_one_row(registry):
    path, row, _ = registry
    assert provider.load_mapping_registry(path) == {row["mapping_id"]: row}


@pytest.mark.parametrize(
    ("role", "aliased_input"),
    [
        ("--review", "locator"),
        ("--out", "source"),
        ("--registry-out", "locator-link"),
        ("--evidence-out", "source-directory-link"),
    ],
)
def test_resolver_protects_implicit_mapping_inputs(registry, tmp_path, capsys, role, aliased_input):
    mapping, _, source = registry
    locator = mapping.with_name("inputs.json")
    protected = {path: path.read_bytes() for path in (mapping, locator, source)}
    target = locator if aliased_input.startswith("locator") else source
    if aliased_input == "locator-link":
        target = tmp_path / "locator-alias"
        target.hardlink_to(locator)
    if aliased_input == "source-directory-link":
        alias = tmp_path / "source-alias"
        alias.symlink_to(source.parent, target_is_directory=True)
        target = alias / source.name
    queue = tmp_path / "queue.jsonl"
    queue.touch()
    args = [
        "resolve",
        "--queue", str(queue),
        "--batch", stage.BATCH,
        "--providers", "sifts-mapping",
        "--sifts-registry", str(mapping),
        "--allow-unreceipted-inputs",
    ]
    flags = ("--out", "--review", "--registry-out", "--evidence-out")
    outputs = {flag: tmp_path / flag[2:] for flag in flags}
    for flag, path in outputs.items():
        args.extend([flag, str(target if flag == role else path)])
    assert stage.grounding.main(args) == 2
    assert capsys.readouterr().err.startswith(f"ERROR: {role} staging output")
    assert all(path.read_bytes() == before for path, before in protected.items())
    assert all(not path.exists() for path in outputs.values())


@pytest.mark.parametrize(
    ("field", "change"),
    [
        ("metal_atom_number", 51),
        ("atom", "OG1"),
        ("atom_number", 11),
        ("distance_angstrom", 2.6),
    ],
)
def test_rehashed_metal_or_contact_forgery_is_rejected(registry, field, change):
    path, row, _ = registry
    shell = row["metalpdb_site"]["metal_shells"][0]
    target = shell if field == "metal_atom_number" else shell["protein_donors"][0]
    target[field] = change
    # Even an internally consistent replacement ID must fail comparison with the raw evidence.
    row["mapping_id"] = "metalpdb-sifts-mapping:" + provider.mapping_entry_sha256(row)
    write_mapping(path, row)
    with pytest.raises(ValueError):
        provider.load_mapping_registry(path)


def test_registry_disallows_a_second_row(registry):
    path, row, _ = registry
    write_mapping(path, row, row)
    with pytest.raises(ValueError):
        provider.load_mapping_registry(path)


@pytest.mark.parametrize(
    "failure",
    [
        "absent locator",
        "changed locator",
        "malformed locator",
        "absent source",
        "changed source",
    ],
)
def test_registry_requires_replayable_inputs(registry, failure):
    path, _, source = registry
    locator = path.with_name("inputs.json")
    if failure == "absent locator":
        locator.unlink()
    elif failure == "changed locator":
        locator.write_text(json.dumps({"evidence_dir": str(path.parent / "other-evidence")}))
    elif failure == "malformed locator":
        locator.write_text(json.dumps({"evidence_dir": None}))
    elif failure == "absent source":
        source.unlink()
    else:
        source.write_bytes(source.read_bytes() + b" ")
    with pytest.raises((ValueError, OSError)):
        provider.load_mapping_registry(path)


@pytest.mark.skipif(not os.environ.get("PDXK_EVIDENCE_DIR"), reason="private PDXK inputs required")
def test_current_source_replay_and_complete_metal_shells(tmp_path):
    directory = Path(os.environ["PDXK_EVIDENCE_DIR"]).resolve()
    reference = provider.read_reference()
    mapping = provider.build_mapping(directory, reference)
    assert mapping["uniprot_release"] == mapping["sifts_uniprot_release"] == "2026_04"
    assert mapping["sifts_entry_date"] == "2026-11-30"
    assert mapping["sifts_snapshot"]["pdb_version"] == "48.26"
    site = mapping["metalpdb_site"]
    raw_site_bytes = (directory / "4en4_2.json").read_bytes()
    (raw_site,) = json.loads(raw_site_bytes)
    assert site["site_id"] == raw_site["site"] == "4en4_2"
    assert (
        site["capture_id"]
        == "metalpdb-site-capture:sha256:" + hashlib.sha256(raw_site_bytes).hexdigest()
    )
    assert site["database_update"]["date"] == "2026-09-16"
    assert (
        site["database_update"]["artifact"]["sha256"]
        == hashlib.sha256((directory / "metalpdb-summary.html").read_bytes()).hexdigest()
    )
    assert mapping["structure_id"] == "PDB:4en4"
    assert (
        mapping["sequence_sha256"]
        == "6fad4e956cc75febf127e2928d5feeb27cb236713cbd2355d98510fc96af235b"
    )

    # All protein contacts for chain A in the public wwPDB 4EN4 revision 1.3
    # _struct_conn table (https://files.rcsb.org/download/4EN4.cif, CC0).
    # Compare the private provider's selection with the archive at its own precision.
    archive_contacts = {
        "metalc1": ("A", "ASP", 113, "OD1", "Na", 402, 3.118),
        "metalc2": ("A", "ASP", 118, "OD2", "Mg", 401, 2.293),
        "metalc3": ("A", "THR", 148, "O", "Na", 402, 2.433),
        "metalc4": ("A", "THR", 186, "OG1", "Na", 402, 2.711),
    }
    shells = {shell["symbol"]: shell for shell in site["metal_shells"]}
    assert shells.keys() == {m["symbol"] for m in raw_site["metals"]} == {"Mg", "Na"}
    private_contacts = set()
    expected_residues = set()
    for raw_metal in raw_site["metals"]:
        shell = shells[raw_metal["symbol"]]
        assert shell["metal_atom_number"] == raw_metal["atom_pdb_number"]
        assert shell["metal_residue_number"] == raw_metal["residue_pdb_number"]
        assert shell["geometry"] == raw_metal["geometry"]
        assert shell["coordination_number"] == raw_metal["coordination"]
        protein, nonprotein = [], []
        for ligand in raw_metal["ligands"]:
            residue = ligand["residue"]
            for donor in ligand["donors"]:
                atom = {
                    "chain": ligand["chain"],
                    "author_number": ligand["residue_pdb_number"],
                    "residue": residue,
                    "atom": donor["atom"],
                    "atom_number": donor["atom_pdb_number"],
                    "element": donor["symbol"],
                    "distance_angstrom": donor["distance"],
                }
                if residue in provider.AA3_TO_1:
                    protein.append(atom)
                    private_contacts.add(
                        (
                            atom["chain"],
                            residue,
                            atom["author_number"],
                            atom["atom"],
                            shell["symbol"],
                            shell["metal_residue_number"],
                            round(donor["distance"], 3),
                        )
                    )
                    expected_residues.add(
                        (
                            atom["chain"],
                            atom["author_number"],
                            provider.AA3_TO_1[residue],
                        )
                    )
                else:
                    nonprotein.append(atom)
        assert shell["protein_donors"] == protein
        assert shell["nonprotein_donors"] == nonprotein
        assert len(protein) + len(nonprotein) == shell["coordination_number"]

    assert archive_contacts["metalc3"] in private_contacts < set(archive_contacts.values())
    assert (
        mapping["source_residue_count"] == mapping["mapped_residue_count"] == len(expected_residues)
    )
    assert {
        (r["chain_id"], r["author_residue_number"], r["source_amino_acid"])
        for r in mapping["mapped_residues"]
    } == expected_residues
    for r in mapping["mapped_residues"]:
        assert r["author_insertion_code"] == ""
        assert r["protein_id"] == "UniProtKB:O00764"
        assert r["uniprot_position"] == r["pdbe_sequence_position"] == r["author_residue_number"]
        assert r["uniprot_amino_acid"] == r["pdb_amino_acid"] == r["source_amino_acid"]

    path = tmp_path / "mapping.jsonl"
    path.with_name("inputs.json").write_text(json.dumps({"evidence_dir": str(directory)}))
    write_mapping(path, mapping)
    before = path.read_bytes()
    assert provider.load_mapping_registry(path) == {mapping["mapping_id"]: mapping}
    assert path.read_bytes() == before

    candidate = stage.propose(mapping, path, reference)
    crosswalk = stage.crosswalk(directory, reference, mapping, candidate)
    assert crosswalk["dismech_variant"]["pointer"] == "/genetic/0/variants/4"
    assert crosswalk["identity"]["protein_hgvs"] == "p.Thr148Met"
    assert crosswalk["identity"]["gene_id"] == "HGNC:8819"
    (variant_row,) = [r for r in mapping["mapped_residues"] if r["uniprot_position"] == 148]
    assert crosswalk["mapped_variant_residue"] == variant_row
    (sodium_donor,) = [
        d
        for d in shells["Na"]["protein_donors"]
        if (d["chain"], d["author_number"], d["residue"], d["atom"]) == ("A", 148, "THR", "O")
    ]
    assert crosswalk["reference_contact"] == {
        "metal": "Na",
        "metal_atom_number": shells["Na"]["metal_atom_number"],
        "metal_residue_number": shells["Na"]["metal_residue_number"],
        "donor": sodium_donor,
    }
    assert (
        candidate["source_release"]
        == candidate["grounding_evidence"]["source_release"]
        == site["capture_id"]
    )
    feature = crosswalk["uniprot_binding_feature"]
    assert feature["pointer"] == "/features/9"
    assert feature["ligand"] == {"id": "ChEBI:CHEBI:29101", "name": "Na(+)"}
    assert {"evidenceCode": "ECO:0007744", "id": "4EN4", "source": "PDB"} in feature["evidences"]
    assert crosswalk["mapping_id"] == candidate["sifts_mapping_id"] == mapping["mapping_id"]
    assert crosswalk["candidate_id"] == candidate["candidate_id"]
    assert crosswalk["proposed_evidence_id"] == candidate["grounding_evidence"]["evidence_id"]


def test_incomplete_run_cannot_retain_a_previous_disposition(tmp_path, monkeypatch):
    work = tmp_path / "stage"
    work.mkdir()
    marker = work / "disposition.json"
    marker.write_text('{"qualification_status":"REJECTED"}')
    monkeypatch.setattr(stage, "STAGE", work)
    monkeypatch.setattr(stage, "read_reference", lambda: {})
    monkeypatch.setattr(stage, "build_mapping", lambda *args: {})
    monkeypatch.setattr(stage, "propose", lambda *args: {})
    monkeypatch.setattr(stage, "crosswalk", lambda *args: {})

    def changed_receipt(*args, **kwargs):
        raise ValueError("changed fetch generation")

    monkeypatch.setattr(stage, "resolve", changed_receipt)
    assert stage.main(["--evidence-dir", str(tmp_path), "--apply"]) == 2
    assert not marker.exists()


@pytest.mark.parametrize("stage_exists", [False, True])
def test_linked_staging_directory_leaves_destination_untouched(tmp_path, monkeypatch, stage_exists):
    destination = tmp_path / "destination"
    destination.mkdir()
    marker = destination / "disposition.json"
    original = b"original disposition\n"
    marker.write_bytes(original)
    link = tmp_path / "link"
    link.symlink_to(destination, target_is_directory=True)
    monkeypatch.setattr(stage, "STAGE", link if stage_exists else link / "new-stage")
    assert stage.main(["--evidence-dir", str(tmp_path), "--apply"]) == 2
    assert list(destination.iterdir()) == [marker]
    assert marker.read_bytes() == original


@pytest.fixture
def canary_stage(registry, tmp_path, monkeypatch):
    _, row, source = registry
    work = tmp_path / "stage"
    monkeypatch.setattr(stage, "STAGE", work)
    monkeypatch.setattr(stage, "read_reference", provider.read_reference)
    monkeypatch.setattr(stage, "build_mapping", provider.build_mapping)

    def propose(mapping, *_):
        digest = provider.mapping_entry_sha256(mapping)
        return {"candidate_id": "ug-" + digest, "proposed_evidence_id": "ug-evidence:" + digest}

    def crosswalk(directory, reference, mapping, candidate):
        return {**candidate, "mapping_id": mapping["mapping_id"]}

    def resolve(candidate, mapping):
        resolved = {
            **candidate,
            "qualification_status": "REJECTED",
            "trait_id": "synthetic:METAL_SITE",
            "protein_id": "UniProtKB:P12345",
            "scope": "LOCALIZED",
            "intervals": [{"start": 5, "end": 5}],
        }
        resolved["resolution_digest"] = stage.grounding._resolution_digest(resolved)
        stage._write(work / "resolved.jsonl", resolved)
        (work / "review.tsv").write_bytes(
            stage.grounding.render_review_tsv([resolved], interpro={}).encode("utf-8")
        )
        return {
            **candidate,
            "mapping_id": mapping["mapping_id"],
            "qualification_status": resolved["qualification_status"],
            "resolution_digest": resolved["resolution_digest"],
            "crosswalk_sha256": hashlib.sha256((work / "crosswalk.json").read_bytes()).hexdigest(),
        }

    monkeypatch.setattr(stage, "propose", propose)
    monkeypatch.setattr(stage, "crosswalk", crosswalk)
    monkeypatch.setattr(stage, "resolve", resolve)
    return work, source, propose(row)["candidate_id"]


@pytest.mark.parametrize("failure", ["changed source", "missing source", "path resolution"])
def test_failed_preflight_invalidates_only_an_applied_disposition(
    canary_stage, monkeypatch, failure
):
    work, source, candidate_id = canary_stage
    original = source.read_bytes()
    marker = work / "disposition.json"
    dry_run = ["--evidence-dir", str(source.parent)]
    apply = [*dry_run, "--apply"]
    assert stage.main(dry_run) == 0
    assert not work.exists()
    assert stage.main(apply) == 0
    previous = marker.read_bytes()
    assert json.loads(previous)["candidate_id"] == candidate_id
    assert json.loads(previous)["qualification_status"] == "REJECTED"

    with monkeypatch.context() as scoped:
        applying = False
        if failure == "changed source":
            source.write_bytes(original + b" ")
        elif failure == "missing source":
            source.unlink()
        else:
            resolve = Path.resolve

            def fail_evidence_path(path, *args, **kwargs):
                if path == source.parent:
                    if applying:
                        assert not marker.exists()
                        with (work / ".lock").open() as contender, pytest.raises(BlockingIOError):
                            stage.fcntl.flock(contender, stage.fcntl.LOCK_EX | stage.fcntl.LOCK_NB)
                    raise OSError("evidence directory cannot be resolved")
                return resolve(path, *args, **kwargs)

            scoped.setattr(Path, "resolve", fail_evidence_path)
        assert stage.main(dry_run) == 2
        assert marker.read_bytes() == previous
        applying = True
        assert stage.main(apply) == 2
        assert not marker.exists()

    source.write_bytes(original)
    assert stage.main(apply) == 0
    assert marker.read_bytes() == previous


@pytest.fixture
def relocated_selection(tmp_path, monkeypatch):
    historical, local = tmp_path / "acquisition", tmp_path / "new-checkout"
    candidate = {
        "candidate_id": "synthetic-pdxk",
        "batch": stage.BATCH,
        "protein_id": stage.PROTEIN,
        "trait_id": "proteintraitsmech:METAL_BINDING_SITE",
        "source_namespace": "proteintraitsmech",
        "record_path": "fixtures/metal-site.yaml",
    }
    for checkout in (historical, local):
        checkout.mkdir()
        write_mapping(checkout / "candidates.jsonl", candidate)
    stage._run(
        stage.selector.main,
        "--apply",
        queue=historical / "candidates.jsonl",
        batch=stage.BATCH,
        batch_id=stage.BATCH,
        max_records=1,
        out=historical / "selected.jsonl",
        manifest_json=historical / "selector.json",
        manifest_tsv=historical / "selector.tsv",
    )
    monkeypatch.setattr(stage, "STAGE", local)
    monkeypatch.setattr(stage, "captured_selector", (historical / "selector.json").read_bytes)
    return historical, local, candidate


@pytest.mark.parametrize("filename", ["selector.json", "selected.jsonl"])
def test_selector_relocation_preserves_bound_bytes_and_rejects_local_edits(
    relocated_selection, filename
):
    historical, local, candidate = relocated_selection
    stage.replay_selection(candidate["candidate_id"])
    for name in ["selector.json", "selected.jsonl"]:
        assert (local / name).read_bytes() == (historical / name).read_bytes()
    assert json.loads((local / "selector.json").read_bytes())["queue"] == str(
        historical / "candidates.jsonl"
    )

    installed = local / filename
    changed = installed.read_bytes() + b"\n"
    installed.write_bytes(changed)
    with pytest.raises(ValueError, match="existing input differs from verified replay"):
        stage.replay_selection(candidate["candidate_id"])
    assert installed.read_bytes() == changed


@pytest.mark.parametrize("forgery", ["non-path metadata", "new candidate", "requested candidate"])
def test_selector_relocation_rejects_changed_selection(relocated_selection, forgery):
    historical, local, candidate = relocated_selection
    expected_id = candidate["candidate_id"]
    message = "local selection differs from the captured selector manifest"
    if forgery == "non-path metadata":
        captured = historical / "selector.json"
        manifest = json.loads(captured.read_bytes())
        manifest["queue_total_rows"] += 1
        captured.write_text(json.dumps(manifest))
    elif forgery == "new candidate":
        expected_id = "another-candidate"
        write_mapping(local / "candidates.jsonl", {**candidate, "candidate_id": expected_id})
    else:
        expected_id = "not-the-selected-candidate"
        message = "selector did not retain the unique PDXK candidate"
    with pytest.raises(ValueError, match=message):
        stage.replay_selection(expected_id)
    assert not (local / "selector.json").exists()
    assert not (local / "selected.jsonl").exists()


@pytest.mark.parametrize("verified", [False, True], ids=["original-hold", "verified-receipt"])
def test_cold_offline_resolution_with_only_source_captures(
    tmp_path, monkeypatch, verified, pdxk_preinstallation_record
):
    import socket

    checkout = tmp_path.resolve() / "relocated"
    trait = Path("data/traits/structure/metal_site/metal-binding-site.yaml")
    (checkout / trait.parent).mkdir(parents=True)
    (checkout / trait).write_text(pdxk_preinstallation_record)
    stage_path = checkout / "reports/uniprot-grounding/pdxk-site-canary"
    monkeypatch.setattr(stage, "STAGE", stage_path)
    monkeypatch.setattr(stage.grounding, "REPO_ROOT", checkout)
    monkeypatch.setattr(stage.grounding, "DEFAULT_TRAITS", checkout / "data/traits")
    monkeypatch.setattr(stage.fetch, "REPO_ROOT", checkout)
    monkeypatch.setattr(stage.fetch, "DEFAULT_OUT_DIR", stage_path.parent)

    def offline(*args, **kwargs):
        pytest.fail("historical canary attempted network access")

    monkeypatch.setattr(socket, "getaddrinfo", offline)
    monkeypatch.setattr(socket.socket, "connect", offline)
    env = "PDXK_NATIVE_SOURCE_ROOT" if verified else "PDXK_EVIDENCE_DIR"
    if env not in os.environ:
        pytest.skip(f"{env} private inputs required")
    args = ["--evidence-dir", os.environ[env], "--apply"]
    if verified:
        receipts = checkout / "receipts"
        receipts.mkdir()
        args.extend(["--pdxk-receipt-root", str(receipts)])
    assert not stage_path.exists()
    assert stage.main(args) == 0
    outputs = {p.name: p.read_bytes() for p in stage_path.iterdir() if p.is_file()}
    result = json.loads(outputs["disposition.json"])
    assert (
        result["candidate_id"]
        == "ug-aed514e8cff83b21f487b56727db14064f36ed016c0380967736bd56716fd49f"
    )
    if verified:
        assert result["qualification_status"] == "QUALIFIED"
        assert not result["reasons"]
        assert result["qualified_proteins"] == result["qualified_evidence"] == 1
        digest = result["receipt_sha256"]
        assert hashlib.sha256((receipts / f"{digest}.json").read_bytes()).hexdigest() == digest
    else:
        assert result["qualification_status"] == "REJECTED"
        assert result["reasons"] == [
            "invalid:sifts_grounding_evidence:metalpdb_provider_receipt_required"
        ]
        assert result["qualified_proteins"] == result["qualified_evidence"] == 0
    assert stage.main(args) == 0
    assert {p.name: p.read_bytes() for p in stage_path.iterdir() if p.is_file()} == outputs
    if verified:
        resolve = stage.resolve

        for name in ("review-displayed-fields", "qualified-evidence.jsonl", "review.tsv"):

            def replace_output(*args, **kwargs):
                disposition = resolve(*args, **kwargs)
                if name == "review-displayed-fields":
                    change_review_fields(
                        stage_path / "review.tsv",
                        protein_id="UniProtKB:P12345",
                        trait_id="synthetic:OTHER",
                        intervals='[{"end":9,"start":9}]',
                    )
                elif name == "review.tsv":
                    review = stage_path / name
                    review.write_text(
                        review.read_text().replace(disposition["resolution_digest"], "0" * 64)
                    )
                else:
                    (stage_path / name).write_bytes(b"{}\n")
                return disposition

            monkeypatch.setattr(stage, "resolve", replace_output)
            assert stage.main(args) == 2
            assert not (stage_path / "disposition.json").exists()
        monkeypatch.setattr(stage, "resolve", resolve)
        verify = stage._verify_qualified_stage

        def change_after_native_replay(*args, **kwargs):
            verify(*args, **kwargs)
            change_review_fields(stage_path / "review.tsv", evidence_source="another source")

        with monkeypatch.context() as scoped:
            scoped.setattr(stage, "_verify_qualified_stage", change_after_native_replay)
            assert stage.main(args) == 2
            assert not (stage_path / "disposition.json").exists()
        assert stage.main(args) == 0
        assert (stage_path / "disposition.json").read_bytes() == outputs["disposition.json"]
        assert (stage_path / "review.tsv").read_bytes() == outputs["review.tsv"]


def test_qualified_pdxk_review_requires_private_roots(tmp_path):
    with pytest.raises(ValueError, match="requires both private roots"):
        stage.verified_review_resolution(tmp_path, {"qualification_status": "QUALIFIED"})


def change_review_fields(path, **changes):
    with path.open(newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        fields = reader.fieldnames
        (displayed,) = reader
    displayed.update(changes)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerow(displayed)


@pytest.mark.parametrize(
    "change",
    [
        *stage.grounding._REVIEW_COLUMNS,
        "extra header",
        "reordered header",
        "extra row",
        "extra line",
    ],
)
def test_changed_review_template_blocks_completion_and_recovers(canary_stage, monkeypatch, change):
    work, source, _ = canary_stage
    args = ["--evidence-dir", str(source.parent), "--apply"]
    assert stage.main(args) == 0
    marker = work / "disposition.json"
    review = work / "review.tsv"
    valid_marker, valid_review = marker.read_bytes(), review.read_bytes()
    inputs = {
        p: (work / p).read_bytes()
        for p in ("mapping.jsonl", "candidates.jsonl", "crosswalk.json", "resolved.jsonl")
    }
    resolve = stage.resolve

    def alter_review(*args):
        result = resolve(*args)
        header, row = valid_review.splitlines(keepends=True)
        if change == "extra header":
            review.write_bytes(header.rstrip(b"\n") + b"\tother\n" + row.rstrip(b"\n") + b"\t\n")
        elif change == "reordered header":
            review.write_bytes(
                header.replace(b"trait_id\tprotein_id", b"protein_id\ttrait_id") + row
            )
        elif change == "extra row":
            review.write_bytes(header + row + row)
        elif change == "extra line":
            review.write_bytes(header + row + b"\n")
        else:
            change_review_fields(review, **{change: "changed"})
        return result

    with monkeypatch.context() as scoped:
        scoped.setattr(stage, "resolve", alter_review)
        assert stage.main(args) == 2
        assert not marker.exists()
        assert inputs == {p: (work / p).read_bytes() for p in inputs}
    assert stage.main(args) == 0
    assert (marker.read_bytes(), review.read_bytes()) == (valid_marker, valid_review)


@pytest.mark.parametrize(
    "change",
    [
        "replaced crosswalk",
        "crosswalk whitespace",
        "missing crosswalk",
        "changed source",
        "candidate_id",
        "mapping_id",
        "proposed_evidence_id",
        "crosswalk_sha256",
    ],
)
def test_disposition_requires_exact_crosswalk_replay_after_resolution(
    canary_stage, monkeypatch, change
):
    work, source, _ = canary_stage
    path = work / "crosswalk.json"
    marker = work / "disposition.json"
    args = ["--evidence-dir", str(source.parent), "--apply"]
    assert stage.main(args) == 0
    assert marker.exists()
    resolve = stage.resolve

    def changed_resolution(candidate, mapping):
        # A digest derived from a substituted but valid JSON object can be internally consistent.
        if change == "replaced crosswalk":
            path.write_bytes(b"{}\n")
        elif change == "crosswalk whitespace":
            path.write_bytes(path.read_bytes() + b"\n")
        result = resolve(candidate, mapping)
        if change == "missing crosswalk":
            path.unlink()
        elif change == "changed source":
            source.write_bytes(source.read_bytes() + b" ")
        elif change in result:
            result[change] = "altered"
        return result

    monkeypatch.setattr(stage, "resolve", changed_resolution)
    assert stage.main(args) == 2
    assert not marker.exists()
