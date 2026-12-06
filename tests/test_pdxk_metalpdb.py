"""Synthetic MetalPDB inputs for the one-site PDXK receipt."""

import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pdxk_metalpdb as metalpdb  # noqa: E402


def ligand(residue, number, atoms):
    return {
        "chain": "A",
        "residue_pdb_number": number,
        "residue": residue,
        "donors": [
            {"atom": name, "atom_pdb_number": serial, "distance": 2.5, "symbol": "O"}
            for name, serial in atoms
        ],
    }


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    def create(*, update="Last database update: <b>2010-01-02</b>", sodium_count=5, mutate=None):
        site = {
            "pdb": "4en4",
            "site": "4en4_2",
            "organism": "Homo sapiens",
            "uniprot": "O00764",
            "site_type": "Dinuclear",
            "metals": [
                {
                    "symbol": "Na",
                    "residue_pdb_number": 11,
                    "atom_pdb_number": 50,
                    "geometry": "irregular",
                    "coordination": sodium_count,
                    "ligands": [
                        ligand("SER", 7, [("OG", 10)]),
                        ligand("GLU", 19, [("OE1", 15)]),
                        ligand("ATP", 6, [("O1", 20), ("O2", 21)]),
                        ligand("HOH", 9, [("O", 52)]),
                    ],
                },
                {
                    "symbol": "Mg",
                    "residue_pdb_number": 12,
                    "atom_pdb_number": 51,
                    "geometry": "irregular",
                    "coordination": 2,
                    "ligands": [
                        ligand("ASP", 17, [("OD2", 13)]),
                        ligand("MPD", 8, [("O3", 25)]),
                    ],
                },
            ],
        }
        if mutate:
            mutate(site)
        site_path, summary_path = tmp_path / "site.json", tmp_path / "summary.html"
        site_path.write_bytes(json.dumps([site]).encode())
        summary_path.write_bytes(update.encode())
        for key, path in (("SITE_SHA256", site_path), ("SUMMARY_SHA256", summary_path)):
            monkeypatch.setattr(metalpdb, key, hashlib.sha256(path.read_bytes()).hexdigest())
        return site_path, summary_path

    return create


def test_source_date_and_separate_coordination_shells(inputs):
    paths = inputs()
    receipt = metalpdb.read_metalpdb(*paths)
    assert receipt["capture_id"] == "metalpdb-site-capture:sha256:" + hashlib.sha256(
        paths[0].read_bytes()
    ).hexdigest()
    assert receipt["database_update"]["date"] == "2010-01-02"
    for artifact, url, path in zip(
        (receipt["artifact"], receipt["database_update"]["artifact"]),
        (metalpdb.SITE_URL, metalpdb.SUMMARY_URL),
        paths,
    ):
        assert artifact == {
            "method": "GET",
            "url": url,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size_bytes": path.stat().st_size,
        }
    sodium, magnesium = receipt["metal_shells"]
    assert sodium["protein_donors"][0] == {
        "chain": "A",
        "author_number": 7,
        "residue": "SER",
        "atom": "OG",
        "atom_number": 10,
        "element": "O",
        "distance_angstrom": 2.5,
    }
    assert sodium["protein_donors"][1]["atom"] == "OE1"
    assert [d["residue"] for d in sodium["nonprotein_donors"]] == ["ATP", "ATP", "HOH"]
    assert [d["atom"] for d in magnesium["protein_donors"]] == ["OD2"]
    assert [d["residue"] for d in magnesium["nonprotein_donors"]] == ["MPD"]


@pytest.mark.parametrize("index", [0, 1])
def test_digest_drift_on_either_response_is_rejected(inputs, index):
    paths = inputs()
    paths[index].write_bytes(paths[index].read_bytes() + b" ")
    with pytest.raises(ValueError, match="sha256"):
        metalpdb.read_metalpdb(*paths)


def test_missing_provider_update_or_partial_coordination_is_rejected(inputs):
    with pytest.raises(ValueError, match="Last database update"):
        metalpdb.read_metalpdb(*inputs(update="Retrieval date: <b>2010-01-02</b>"))
    with pytest.raises(ValueError, match="incomplete Na coordination"):
        metalpdb.read_metalpdb(*inputs(sodium_count=6))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"atom": ""}, "donor atom"),
        ({"distance": -2.0}, "donor atom"),
        ({"atom_pdb_number": 0}, "donor atom"),
    ],
)
def test_invalid_donor_fails_closed(inputs, change, message):
    def mutate(site):
        site["metals"][0]["ligands"][0]["donors"][0].update(change)

    with pytest.raises(ValueError, match=message):
        metalpdb.read_metalpdb(*inputs(mutate=mutate))


def test_summary_change_does_not_create_a_different_site_capture(inputs):
    first = metalpdb.read_metalpdb(*inputs())
    other = metalpdb.read_metalpdb(*inputs(update="Last database update: <b>2011-02-03</b>"))
    assert first["capture_id"] == other["capture_id"]
    assert first["database_update"]["artifact"]["sha256"] != other["database_update"]["artifact"]["sha256"]


def test_site_change_on_same_provider_update_identifies_a_different_capture(inputs):
    first = metalpdb.read_metalpdb(*inputs())
    def change_donor(site):
        site["metals"][0]["ligands"][1]["donors"][0]["atom"] = "OE2"

    other = metalpdb.read_metalpdb(*inputs(mutate=change_donor))
    assert first["database_update"] == other["database_update"]
    assert first["capture_id"] != other["capture_id"]
    assert other["metal_shells"][0]["protein_donors"][1]["atom"] == "OE2"
