"""ChEBI wording corrections apply to a specific ID and source text on reseed."""

from pathlib import Path
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import seed_chebi_cofactor as chebi
import seed_cofactor_alignment as alignment
from record_io import merge_on_reseed


@pytest.mark.parametrize("chid, imported, corrected", [
    ("17489",
     "A 3',5'-cyclic purine nucleotide having having adenine as the nucleobase.",
     "A 3',5'-cyclic purine nucleotide having adenine as the nucleobase."),
    ("17996",
     "A halide anion formed when chlorine picks up an electron to form an an anion.",
     "A halide anion formed when chlorine picks up an electron to form an anion."),
    ("18408",
     "It is one of the two metabolically active form of vitamin B12.",
     "It is one of the two metabolically active forms of vitamin B12."),
    ("61345",
     "Dickeya dadantii (previously known as Erwinia chrysanthem).",
     "Dickeya dadantii (previously known as Erwinia chrysanthemi)."),
    ("15346",
     "A thiol comprising a panthothenate unit",
     "A thiol comprising a pantothenate unit"),
    ("90132",
     "A homodetic cyclic peptide composed from two units of three glycyl and three "
     "N5-acetyl-N5-hydroxy-L-ornithyl residues.",
     "A homodetic cyclic peptide composed of three glycyl and three "
     "N5-acetyl-N5-hydroxy-L-ornithyl residues."),
    ("73113",
     "the carboxy group of divinyl chlorophyll a with the hydroxy group",
     "the carboxy group of divinyl chlorophyllide a with the hydroxy group"),
    ("58210",
     "The trianion arising from deprotonation of the diphosphate hydroxy groups and the imide "
     "nitrogen of flavin mononucleotide (FMN). Major species at pH 7.3.",
     "The trianion arising from deprotonation of the phosphate hydroxy groups and the imide "
     "nitrogen of flavin mononucleotide (FMN). Major species at pH 7.3."),
    ("30409",
     "a {Mo:7Fe:9S:C]:homocitrate cluster",
     "a [Mo:7Fe:9S:C]:homocitrate cluster"),
    ("60357",
     "A 7Fe-V-9S-X-homocitryl cluster, the structure of which is assumed to be analogous to the "
     "7Fe-Mo-9S-X-homocitryl cluster. The identity of the X atom is not known, possibly carbon "
     "or oxygen.",
     "In the Azotobacter vinelandii structure reported by Sippel and Einsle (PMID:28692069), the "
     "FeV cofactor contains a central carbide and eight sulfides. The authors tentatively "
     "assigned the bridging ligand as carbonate."),
    ("16356",
     "A 3',5'-cyclic purine nucleotide in which the purine nucleobase is specified as guanidine.",
     "A 3',5'-cyclic purine nucleotide in which the purine nucleobase is specified as guanine."),
])
def test_cofactor_wording(chid, imported, corrected):
    path, = chebi.OUT_DIR.glob(f"*-chebi{chid}.yaml")
    current = path.read_text()
    record = yaml.safe_load(current)
    name = record["label"].removeprefix("requires ")

    def emit(key, text):
        if chid in {"17489", "16356"}:
            return alignment.build_aligned(key, name, {key: text}, {"category": "energy_cofactors"})
        return chebi.build(key, name, {key: text}, [], is_role=False)

    fresh = emit(chid, imported)
    assert yaml.safe_load(fresh)["definition"].endswith(corrected)
    assert corrected in record["definition"]
    assert yaml.safe_load(emit("1", imported))["definition"].endswith(imported)
    assert yaml.safe_load(emit(chid, "Updated source."))["definition"].endswith("Updated source.")
    if chid == "60357":
        revised = imported + " Updated source."
        assert yaml.safe_load(emit(chid, revised))["definition"].endswith(revised)
    # A verbatim source quotation is evidence, even if it contains the original typo.
    quoted = current + yaml.safe_dump({"evidence": [{"snippet": imported}]})
    merged = yaml.safe_load(merge_on_reseed(quoted, fresh))
    assert merged["definition"].endswith(corrected)
    if "curation_history" in record:
        assert merged["definition"] == record["definition"]
        assert merged["curation_history"] == record["curation_history"]
    assert merged["evidence"] == [{"snippet": imported}]


def test_root_cofactor_label():
    root = chebi.COFACTOR_ROOT
    fresh = chebi.build(root, "cofactor", {}, [], is_role=True)
    record = yaml.safe_load(fresh)
    assert record["label"] == "cofactor requirement"
    assert record["identifier"] == "proteintraitsmech:COFACTOR_REQ_CHEBI_23357"
    assert record["xrefs"] == ["CHEBI:23357"]
    current = (chebi.OUT_DIR / "cofactor-chebi23357.yaml").read_text()
    assert yaml.safe_load(current)["label"] == record["label"]
    child = chebi.build("23354", "coenzyme", {}, [record["identifier"]], is_role=True)
    assert yaml.safe_load(child)["label"] == "coenzyme cofactor class"
