"""Check the 25 public yeast registry links from the December 26, 2026 preflight."""

import hashlib
import json
import os
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
from plant_registry_coverage import sequence_backed  # noqa: E402
import m5_yeast_registry_install as rollout  # noqa: E402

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
        assert type(example["sequence_version"]) is int and type(ref["sequence_version"]) is int
        assert example["sequence_version"] == ref["sequence_version"]
        # An intentional later evidence upgrade should revisit this expectation.
        assert example.get("qualification_status", "LEGACY_UNVERIFIED") == "LEGACY_UNVERIFIED"
        assert not {"sequence", "features", "trait_occurrences"}.intersection(example)
        digest = hashlib.sha256(ref["sequence"].encode("ascii")).hexdigest()
        assert example["sequence_sha256"] == ref["sequence_sha256"] == digest
        # Another example on the same trait must never mask a broken carrier.
        assert sequence_backed({**doc, "canonical_examples": [example]},
                               str(path.relative_to(ROOT)), refs), trait


def _archived_stage(files, scope, writes, approved, prior):
    plan = json.loads(files["plan.json"])
    assert files["plan.json"] == rollout.serialized(plan)
    assert plan["scope"] == scope and plan["dry_run"] is True
    assert plan["accepted_control_sha256"] == approved
    count = 1 if scope == "one" else len(LINKS)
    rows = plan["rows"]
    assert len(rows) == count
    assert [r["status"] for r in rows] == ["already_linked"] * (count - writes) + ["eligible"] * writes
    assert rollout.equal_json(plan["projected_new_strict"], writes)
    before = {"eligible": writes}
    if count > writes:
        before["already_linked"] = count - writes
    assert rollout.equal_json(plan["before"], before)
    assert len({r["trait_id"] for r in rows}) == count
    for i, row in enumerate(rows, 1):
        assert rollout.equal_json(row["rank"], i)
        assert row["protein_id"] == "UniProtKB:" + LINKS[row["trait_id"]]
        assert row["record_path"].endswith("-" + row["trait_id"].split(":")[1].lower() + ".yaml")
    assert rollout.equal_json(json.loads(files["readback.json"]), {
        "strict_gains": count, "reversals": count, "examples": count * 5,
        "unchanged_siblings": count * 4, "coordinate_changes": 0, "qualification_changes": 0,
    })
    applied, repeat = (json.loads(files[name]) for name in ("apply.json", "repeat.json"))
    patch = files["identity.patch"]
    # Check evidence within the sealed run. A fresh checkout has different inodes.
    observed = repeat["metadata_after"]
    assert len(observed) == len(LINKS)
    assert rollout.verify_receipt(applied, plan, patch, prior, observed, False) == writes
    assert rollout.verify_receipt(repeat, plan, patch, patch, observed, True) == 0
    return plan, applied["metadata_before"], observed


@pytest.mark.parametrize("scope,writes", [("one", 1), ("batch", 24)])
def test_archived_writer_receipts(scope, writes):
    """Compare the two independently pinned receipts without rerunning the writer."""
    if "PTM_YEAST_RECEIPTS" not in os.environ:
        pytest.skip("optional private replay")
    root = Path(os.environ["PTM_YEAST_RECEIPTS"]).resolve()
    control_sha = os.environ["PTM_YEAST_ONE_SHA256"]
    files = rollout.verify_manifest(root / "one", control_sha, rollout.PROOF)
    one, _, after = _archived_stage(files, "one", 1, None, b"")
    if scope == "batch":
        batch = rollout.verify_manifest(root / scope, os.environ["PTM_YEAST_BATCH_SHA256"], rollout.PROOF)
        full, before, _ = _archived_stage(batch, scope, writes, control_sha, files["identity.patch"])
        assert {r["record_path"] for r in full["rows"]} == set(after)
        assert rollout.equal_json(after, before)
        assert rollout.equal_json(dict(one["rows"][0], status="already_linked"), full["rows"][0])
        changed = {"accepted_control_sha256", "before", "projected_new_strict", "rows", "scope"}
        assert full.keys() == one.keys()
        assert all(rollout.equal_json(one[k], full[k]) for k in one.keys() - changed)
