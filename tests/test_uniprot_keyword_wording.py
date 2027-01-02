"""Exercise UniProt keyword copyedits against the original keywlist entries."""

import sys
from pathlib import Path

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import seed_uniprot_keywords as seed  # noqa: E402

SOURCE = Path(__file__).parent / "fixtures" / "uniprot_keyword_wording.txt"


def render(keyword):
    axis, category, _ = seed.route(keyword["cat"], keyword["name"])
    return yaml.safe_load(seed.build_yaml(keyword, axis, category, None))


@pytest.mark.parametrize(("accession", "phrases"), [
    ("KW-0147", [
        "N-acetylated",
        "glycine and cysteine residues",
        "The conserved cysteines form disulfide bonds.",
    ]),
    ("KW-0148", [
        "most green organisms that carry out oxygenic photosynthesis",
    ]),
    ("KW-0373", [
        "binds hyaluronic acid, an acidic glycosaminoglycan",
    ]),
    ("KW-0547", [
        "a nucleotide, a phosphate ester of a nucleoside.",
        "A nucleoside consists of a purine or pyrimidine base linked to ribose or deoxyribose.",
    ]),
    ("KW-0683", [
        "one of the active forms of Vitamin A",
    ]),
    ("KW-0608", [
        "Protein which binds or transports pigments",
    ]),
    ("KW-0846", [
        "equatorial sites occupied by a corrin ring with a cobalt(III) ion",
    ]),
    ("KW-0114", [
        "adenosine 3',5'-cyclic monophosphate",
    ]),
    ("KW-0140", [
        "guanosine 3',5'-cyclic monophosphate",
    ]),
])
def test_keyword_definition(accession, phrases):
    keywords = seed.parse_blocks(SOURCE.read_text(encoding="utf-8"))
    keyword = next(kw for kw in keywords if kw["ac"] == accession)
    original = keyword["defn"]
    record = render(keyword)
    for phrase in phrases:
        assert phrase in record["definition"]
    assert keyword["defn"] == original
    assert render({**keyword, "ac": "KW-9999"})["definition"] == original
    assert render({**keyword, "defn": record["definition"]}) == record

    _, _, subdir = seed.route(keyword["cat"], keyword["name"])
    filename = f"{seed.slug(keyword['name'])}-{accession.lower()}.yaml"
    path = seed.TRAITS / subdir / "uniprot_keywords" / filename
    assert yaml.safe_load(path.read_text(encoding="utf-8"))["definition"] == record["definition"]


def test_reseeding_preserves_verbatim_source_evidence(tmp_path):
    keyword = next(kw for kw in seed.parse_blocks(SOURCE.read_text()) if kw["ac"] == "KW-0147")
    axis, category, _ = seed.route(keyword["cat"], keyword["name"])
    fresh = seed.build_yaml(keyword, axis, category, None)
    original = yaml.safe_load(fresh)
    original["definition"] = keyword["defn"]
    original["evidence"] = [{"reference": original["identifier"], "snippet": keyword["defn"]}]
    path = tmp_path / "chitin-binding.yaml"
    path.write_text(yaml.safe_dump(original, sort_keys=False), encoding="utf-8")

    seed.write_record(path, fresh)
    reseeded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert "N-acetylated" in reseeded["definition"]
    assert reseeded["evidence"] == original["evidence"]
