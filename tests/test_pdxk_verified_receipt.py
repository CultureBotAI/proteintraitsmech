"""Content-addressed WT verification with invented coordinates and explicit private roots."""

from copy import deepcopy
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from xml.etree import ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pdxk_verified_receipt as verify  # noqa: E402
import pdxk_metalpdb  # noqa: E402
import pdxk_sifts  # noqa: E402
from build_ecod_sifts_candidates import NAMESPACE, DC_NAMESPACE, RDF_NAMESPACE  # noqa: E402
from validate_uniprot_grounding import compute_evidence_id  # noqa: E402
import test_pdxk_variant  # noqa: E402

# Reuse the pinned synthetic disease/UniProt captures in the complete native replay.
variant_sources = test_pdxk_variant.captures


def _write_synthetic_sifts(directory, sequence):
    root = ET.Element(
        NAMESPACE + "entry",
        dbSource="PDBe",
        dbCoordSys="PDBe",
        dbAccessionId="4en4",
        date="2026-11-30",
    )
    versions = ET.SubElement(root, NAMESPACE + "listDB")
    for database, version in [("PDB", "1.0"), ("UniProt", "2026.04")]:
        ET.SubElement(versions, NAMESPACE + "db", dbSource=database, dbVersion=version)
    ET.SubElement(
        root, DC_NAMESPACE + "rights", {RDF_NAMESPACE + "resource": "http://pdbe.org/sifts"}
    ).text = "synthetic fixture"
    for i, aa in enumerate(sequence, 1):
        res = ET.SubElement(
            root, NAMESPACE + "residue", dbSource="PDBe", dbCoordSys="PDBe", dbResNum=str(i)
        )
        author = {148: "17B", 149: "18", 150: "19"}.get(i, str(i + 1000))
        ET.SubElement(
            res,
            NAMESPACE + "crossRefDb",
            dbSource="PDB",
            dbCoordSys="PDBresnum",
            dbAccessionId="4en4",
            dbChainId="A",
            dbResNum=author,
            dbResName={"A": "ALA", "T": "THR"}[aa],
        )
        ET.SubElement(
            res,
            NAMESPACE + "crossRefDb",
            dbSource="UniProt",
            dbCoordSys="UniProt",
            dbAccessionId="O00764",
            dbResNum=str(i),
            dbResName=aa,
        )
    (directory / "4en4.xml.gz").write_bytes(gzip.compress(ET.tostring(root), mtime=0))


def _write_synthetic_deposition(directory):
    from Bio.PDB.mmcifio import MMCIFIO

    # Unlike atom_site IDs, legacy PDB serials include TER records. Our two
    # serial namespaces intentionally differ. All distances/positions are invented.
    atoms = [
        (71, "NA", "NA", "NA", 901, "", 1, 1, 1),
        (72, "MG", "MG", "MG", 902, "", 5, 1, 1),
        (41, "O", "O", "THR", 17, "B", 1, 1, 3),
        (43, "O", "O", "ALA", 18, "", 5, 3, 1),
        (75, "O", "O", "HOH", 903, "", 1, 3, 1),
        (44, "O", "O", "ALA", 19, "", 1, 1, 4),
    ]
    cif = {"data_": "4EN4", "_entry.id": ["4EN4"]}
    lines = ["HEADER".ljust(62) + "4EN4"]
    for i, (serial, element, atom, residue, number, ins, x, y, z) in enumerate(atoms):
        group = "ATOM" if residue in {"ALA", "THR"} else "HETATM"
        lines.append(
            f"{group:<6}{serial:5} {atom:>4} {residue:>3} A{number:4}{ins:1}   {x:8.3f}{y:8.3f}{z:8.3f}{1.0:6.2f}{0.0:6.2f}          {element:>2}"
        )
        fields = dict(
            id=str(300 + i),
            type_symbol=element,
            auth_asym_id="A",
            auth_seq_id=str(number),
            pdbx_PDB_ins_code=ins or "?",
            auth_comp_id=residue,
            auth_atom_id=atom,
            label_atom_id=atom,
            label_alt_id=".",
            pdbx_PDB_model_num="1",
            Cartn_x=str(x),
            Cartn_y=str(y),
            Cartn_z=str(z),
        )
        for key, value in fields.items():
            cif.setdefault("_atom_site." + key, []).append(value)
    for i, (one, two, dist) in enumerate([(2, 0, 2), (0, 4, 2), (3, 1, 2), (5, 0, 3)]):
        fields = dict(id=f"fixture{i}", conn_type_id="metalc", pdbx_dist_value=f"{dist:.3f}")
        for side, index in (("ptnr1", one), ("ptnr2", two)):
            _, _, atom, residue, number, ins, *_ = atoms[index]
            fields.update(
                {
                    side + "_auth_asym_id": "A",
                    side + "_auth_seq_id": str(number),
                    side + "_auth_comp_id": residue,
                    side + "_label_atom_id": atom,
                    "pdbx_" + side + "_PDB_ins_code": ins or "?",
                    side + "_symmetry": "1_555",
                    "pdbx_" + side + "_label_alt_id": "?",
                }
            )
        for key, value in fields.items():
            cif.setdefault("_struct_conn." + key, []).append(value)
    writer = MMCIFIO()
    writer.set_dict(cif)
    writer.save(str(directory / "4EN4.cif"))
    (directory / "4EN4.pdb").write_text("\n".join(lines) + "\n")


@pytest.fixture
def example(variant_sources, monkeypatch):
    directory, reference = variant_sources()
    directory = directory.resolve()
    reference["uniprot_release"] = "2026_04"
    entry = json.loads((directory / "O00764.json").read_bytes())
    reference["protein_label"] = entry["proteinDescription"]["recommendedName"]["fullName"]["value"]
    _write_synthetic_sifts(directory, reference["sequence"])
    _write_synthetic_deposition(directory)

    def ligand(residue, number, serial):
        return {
            "residue": residue,
            "residue_pdb_number": number,
            "chain": "A",
            "donors": [{"symbol": "O", "distance": 2.0, "atom_pdb_number": serial, "atom": "O"}],
        }

    site = {
        "site": "4en4_2",
        "uniprot": "O00764",
        "site_type": "Dinuclear",
        "organism": "Homo sapiens",
        "pdb": "4en4",
        "metals": [
            {
                "symbol": "Na",
                "atom_pdb_number": 71,
                "residue_pdb_number": 901,
                "geometry": "synthetic",
                "coordination": 2,
                "ligands": [ligand("THR", 17, 41), ligand("HOH", 903, 75)],
            },
            {
                "symbol": "Mg",
                "atom_pdb_number": 72,
                "residue_pdb_number": 902,
                "geometry": "synthetic",
                "coordination": 1,
                "ligands": [ligand("ALA", 18, 43)],
            },
        ],
    }
    (directory / "4en4_2.json").write_text(json.dumps([site]))
    (directory / "metalpdb-summary.html").write_text("Last database update: <b>2001-02-03</b>")
    for module, name, filename in [
        (pdxk_sifts, "SIFTS_SHA256", "4en4.xml.gz"),
        (pdxk_metalpdb, "SITE_SHA256", "4en4_2.json"),
        (pdxk_metalpdb, "SUMMARY_SHA256", "metalpdb-summary.html"),
        (verify, "PDB_SHA256", "4EN4.pdb"),
        (verify, "CIF_SHA256", "4EN4.cif"),
        (verify, "UNIPROT_SHA256", "O00764.json"),
    ]:
        monkeypatch.setattr(
            module, name, hashlib.sha256((directory / filename).read_bytes()).hexdigest()
        )
    return directory, reference


def store(receipt, root):
    path = verify.receipt_path(root, verify.receipt_digest(receipt))
    path.write_bytes(verify.receipt_bytes(receipt))
    return path


def test_standalone_cli_reconstructs_only_the_supplied_synthetic_captures(
    example, tmp_path, pdxk_preinstallation_record
):
    import validate_uniprot_grounding as validator

    sources, reference = example
    root = tmp_path.resolve() / "standalone"
    root.mkdir()
    receipt, mapping = verify.build_verified_receipt(sources, reference)
    private = store(receipt, root)
    evidence = verify.expected_evidence(receipt, mapping)
    (root / "evidence.jsonl").write_text(json.dumps(evidence) + "\n")
    (root / "protein.jsonl").write_text(json.dumps(reference) + "\n")
    out = root / "findings.tsv"
    record = root / "metal-binding-site.yaml"
    record.write_text(pdxk_preinstallation_record)
    args = [
        str(record),
        "--registry",
        str(root / "protein.jsonl"),
        "--evidence-registry",
        str(root / "evidence.jsonl"),
        "--out",
        str(out),
        "--quiet",
    ]
    paired = [*args, "--pdxk-receipt-root", str(root), "--pdxk-source-root", str(sources)]
    assert validator.main(args) == 1
    assert "metalpdb_provider_receipt_required" in out.read_text()
    assert validator.main(paired) == 0, out.read_text()
    clean = out.read_bytes()
    receipt_image = private.read_bytes()
    private.write_bytes(b"{}\n")
    assert validator.main(paired) == 1
    assert "receipt digest mismatch" in out.read_text()
    private.write_bytes(receipt_image)
    assert validator.main(paired) == 0 and out.read_bytes() == clean


def test_missing_molecular_extra_is_a_replay_finding(example, monkeypatch):
    directory, reference = example
    monkeypatch.setitem(sys.modules, "Bio.PDB.MMCIF2Dict", None)
    with pytest.raises(ValueError, match="molecular extra"):
        verify.build_verified_receipt(directory, reference)


def test_receipt_never_written_to_a_public_project_path(example, monkeypatch):
    import stage_pdxk_site_canary as stage

    directory, reference = example
    monkeypatch.setattr(stage, "ROOT", directory)
    for public in (directory / "data/grounding", directory / "data/raw/arbitrary"):
        public.mkdir(parents=True)
        with pytest.raises(ValueError, match="private receipt root"):
            stage._reference_site_evidence(directory, public, reference, install=True)
        assert not list(public.iterdir())


def test_reference_receipt_and_evidence_replay_outside_staging(example):
    directory, reference = example
    receipt, mapping = verify.build_verified_receipt(directory, reference)
    root = directory / "private-receipts"
    root.mkdir()
    path = store(receipt, root)
    assert path.stem == hashlib.sha256(path.read_bytes()).hexdigest()
    assert receipt["observation_scope"] == "CANONICAL_REFERENCE_PROTEIN"
    shells = receipt["deposition"]["metal_centres"]
    assert {contact["struct_conn_id"] for sh in shells for contact in sh["contacts"]} == {
        "fixture0",
        "fixture1",
        "fixture2",
    }
    bound_thr = shells[0]["contacts"][0]["atom"]
    assert bound_thr["insertion_code"] == "B" and bound_thr["chain"] == "A"
    assert bound_thr["legacy_pdb_serial"] == 41 and bound_thr["mmcif_atom_site_id"] == "302"
    assert mapping["residue_positions"] == [148, 149]
    evidence = verify.expected_evidence(receipt, mapping)
    assert evidence["provider_entry_sha256"] == path.stem
    assert evidence["source_release"] == mapping["metalpdb_site"]["capture_id"]
    relocated = directory / "relocated-native"
    relocated.mkdir()
    for filename in verify.SOURCE_FILES:
        (directory / filename).rename(relocated / filename)
    verify.verify_evidence(
        evidence,
        source_root=relocated,
        receipt_root=root,
        reference={**reference, "fragment": False},
    )


@pytest.mark.parametrize(
    "change", ["alternate sequence", "release", "label", "fragment", "version", "isoform"]
)
def test_reference_substitution_is_rejected(example, change):
    directory, reference = example
    if change == "alternate sequence":
        seq = reference["sequence"]
        reference["sequence"] = seq[:147] + "M" + seq[148:]
        reference["sequence_sha256"] = hashlib.sha256(reference["sequence"].encode()).hexdigest()
    else:
        key, value = {
            "release": ("uniprot_release", "2026_03"),
            "label": ("protein_label", "Wrong label"),
            "fragment": ("fragment", True),
            "version": ("sequence_version", 9),
            "isoform": ("isoform", 9),
        }[change]
        reference[key] = value
    with pytest.raises(ValueError):
        verify.build_verified_receipt(directory, reference)


@pytest.mark.parametrize(
    "change",
    [
        "ion serial",
        "ligand serial",
        "ligand atom",
        "donor distance",
        "water serial",
        "insertion code",
        "archive link",
    ],
)
def test_archive_and_assignment_must_agree_even_with_new_fixture_pins(example, monkeypatch, change):
    directory, reference = example
    path = directory / "4en4_2.json"
    site = json.loads(path.read_bytes())
    metal = site[0]["metals"][0]
    if change == "ion serial":
        metal["atom_pdb_number"] = 72
    elif change == "water serial":
        metal["ligands"][1]["donors"][0]["atom_pdb_number"] = 41
    elif change == "ligand atom":
        metal["ligands"][0]["donors"][0]["atom"] = "OG1"
    elif change == "ligand serial":
        metal["ligands"][0]["donors"][0]["atom_pdb_number"] = 44
    elif change == "donor distance":
        metal["ligands"][0]["donors"][0]["distance"] = 2.3
    elif change == "insertion code":
        xml = directory / "4en4.xml.gz"
        xml.write_bytes(
            gzip.compress(gzip.decompress(xml.read_bytes()).replace(b"17B", b"17C"), mtime=0)
        )
        monkeypatch.setattr(
            pdxk_sifts, "SIFTS_SHA256", hashlib.sha256(xml.read_bytes()).hexdigest()
        )
    elif change == "archive link":
        cif = directory / "4EN4.cif"
        cif.write_bytes(cif.read_bytes().replace(b"2.000", b"2.300"))
        monkeypatch.setattr(verify, "CIF_SHA256", hashlib.sha256(cif.read_bytes()).hexdigest())
    path.write_text(json.dumps(site))
    monkeypatch.setattr(pdxk_metalpdb, "SITE_SHA256", hashlib.sha256(path.read_bytes()).hexdigest())
    with pytest.raises(ValueError):
        verify.build_verified_receipt(directory, reference)


@pytest.mark.parametrize("filename", verify.SOURCE_FILES)
def test_every_private_input_is_required_and_pinned(example, filename):
    directory, reference = example
    path = directory / filename
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="digest|sha256"):
        verify.build_verified_receipt(directory, reference)
    path.unlink()
    with pytest.raises(ValueError, match="missing or indirect"):
        verify.build_verified_receipt(directory, reference)


@pytest.mark.parametrize(
    "change",
    ["receipt", "alternate residue", "provider", "extra field", "structure", "reference context"],
)
def test_self_consistent_forgeries_do_not_replay(example, change):
    directory, reference = example
    receipt, mapping = verify.build_verified_receipt(directory, reference)
    if change == "receipt":
        receipt["deposition"]["metal_centres"][0]["contacts"].pop()
    if change == "reference context":
        receipt["observation_scope"] = "MUTANT_PROTEIN"
    store(receipt, directory)
    evidence = verify.expected_evidence(receipt, mapping)
    if change == "alternate residue":
        evidence["expected_residues"] = "MA"
    elif change == "provider":
        evidence["evidence_source"] = "UniProtKB"
    elif change == "extra field":
        evidence["variant_effect"] = "changes sodium binding"
    elif change == "structure":
        evidence["chain_id"] = "B"
    evidence["evidence_id"] = compute_evidence_id(evidence)
    with pytest.raises(ValueError, match="differs"):
        verify.verify_evidence(
            evidence, source_root=directory, receipt_root=directory, reference=reference
        )


def test_unpinned_public_files_cannot_supply_a_production_receipt(tmp_path):
    directory = tmp_path.resolve()
    for filename in verify.SOURCE_FILES:
        (directory / filename).write_bytes(b"public demonstration bytes")
    reference = json.loads(
        (
            ROOT
            / "data/grounding_snapshots/pdxk-4en4/site-capture-uniprot-2026_04/fetched-protein.jsonl"
        ).read_bytes()
    )
    with pytest.raises(ValueError, match="sha256"):
        verify.build_verified_receipt(directory, reference)


def test_receipt_locator_rejects_symlinks_and_traversal(tmp_path):
    root = tmp_path.resolve()
    direct = root / "direct"
    direct.mkdir()
    link = root / "redirect"
    link.symlink_to(direct, target_is_directory=True)
    digest = "a" * 64
    with pytest.raises(ValueError):
        verify.receipt_path(link, digest)
    with pytest.raises(ValueError):
        verify.receipt_path(root, "../" + digest)
    verify.receipt_path(root, digest).symlink_to(direct / "other.json")
    with pytest.raises(ValueError):
        verify.receipt_path(root, digest)


@pytest.mark.skipif(
    not os.environ.get("PDXK_NATIVE_SOURCE_ROOT"), reason="private PDXK sources required"
)
def test_verified_production_receipt_relocates_without_staging(tmp_path):
    directory = Path(os.environ["PDXK_NATIVE_SOURCE_ROOT"]).resolve()
    reference = json.loads(
        (
            ROOT
            / "data/grounding_snapshots/pdxk-4en4/site-capture-uniprot-2026_04/fetched-protein.jsonl"
        ).read_bytes()
    )
    receipt, mapping = verify.build_verified_receipt(directory, reference)
    evidence = verify.expected_evidence(receipt, mapping)
    dest = tmp_path.resolve()
    store(receipt, dest)
    for filename in verify.SOURCE_FILES:
        shutil.copyfile(directory / filename, dest / filename)
    verify.verify_evidence(evidence, source_root=dest, receipt_root=dest, reference=reference)
    forged = deepcopy(receipt)
    forged["mapping"]["metalpdb_site"]["metal_shells"][0]["nonprotein_donors"].pop()
    store(forged, dest)
    with pytest.raises(ValueError, match="differs from native replay"):
        verify.verify_evidence(
            verify.expected_evidence(forged, forged["mapping"]),
            source_root=dest,
            receipt_root=dest,
            reference=reference,
        )
