"""Check the 25 public yeast registry links from the December 26, 2026 preflight."""

import hashlib
import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
from plant_registry_coverage import sequence_backed  # noqa: E402

# Public trait and carrier identifiers only. The private review ledgers stay offline.
LINKS = {
    "CDD:cd05793": "P38912",
    "CDD:cd05833": "P02400",
    "CDD:cd06090": "P0C2H6",
    "CDD:cd07591": "P25343",
    "CDD:cd09532": "P32790",
    "CDD:cd11287": "P15303",
    "CDD:cd11773": "P32790",
    "CDD:cd11775": "P32790",
    "CDD:cd11805": "P38753",
    "CDD:cd13156": "P05739",
    "CDD:cd14836": "Q99186",
    "CDD:cd15480": "P19524",
    "CDD:cd15490": "P32481",
    "CDD:cd16978": "P38753",
    "CDD:cd16979": "P40343",
    "CDD:cd16988": "P38856",
    "CDD:cd16992": "P47160",
    "CDD:cd19504": "P18759",
    "InterPro:IPR009543": "Q07878",
    "InterPro:IPR012606": "P05756",
    "InterPro:IPR012990": "P15303",
    "InterPro:IPR013000": "P10664",
    "InterPro:IPR013809": "P47160",
    "InterPro:IPR015972": "P0CX82",
    "InterPro:IPR018102": "P06367",
}


def test_public_yeast_links_resolve_on_the_reviewed_carrier():
    assert len(LINKS) == 25 and len(set(LINKS.values())) == 20
    assert sum(key.startswith("CDD:") for key in LINKS) == 18
    assert sum(key.startswith("InterPro:") for key in LINKS) == 7
    proteins = {"UniProtKB:" + accession for accession in LINKS.values()}
    with (ROOT / "data/grounding/protein_registry.jsonl").open() as stream:
        records = [r for r in map(json.loads, stream) if r["protein_id"] in proteins]
    refs = {r["protein_id"]: r for r in records}
    assert refs.keys() == proteins and len(records) == len(proteins)

    folders = ROOT / "data/traits/sequence"
    categories = {
        "InterPro:IPR013000": "conservation",
        "InterPro:IPR018102": "conservation",
        "InterPro:IPR015972": "homologous_superfamily",
    }
    for trait, accession in LINKS.items():
        namespace, key = trait.lower().split(":")
        path, = (folders / categories.get(trait, "domain") / namespace).glob(f"*-{key}.yaml")
        doc = yaml.safe_load(path.read_bytes())
        assert doc["identifier"] == trait
        protein = "UniProtKB:" + accession
        example, = [e for e in doc["canonical_examples"] if e["protein_id"] == protein]
        ref = refs[protein]
        assert example["taxon_id"] == ref["taxon_id"] == "NCBITaxon:559292"
        assert example["uniprot_release"] == ref["uniprot_release"] == "2026_03"
        assert example["sequence_version"] == ref["sequence_version"]
        digest = hashlib.sha256(ref["sequence"].encode("ascii")).hexdigest()
        assert example["sequence_sha256"] == ref["sequence_sha256"] == digest
        # Another example on the same trait must never mask a broken carrier.
        assert sequence_backed({**doc, "canonical_examples": [example]},
                               str(path.relative_to(ROOT)), refs), trait
