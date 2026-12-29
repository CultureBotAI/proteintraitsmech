"""PTM M5 #1966 EXP1, 2026-12-28. Synthetic and pinned contract tests only.

No private evidence, source download, HMMER executable, registry write or ISA
generation is required. Only pytest's temporary directory receives test data.
"""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import m5_pfam_1966_exp1 as audit  # noqa: E402


def hit():
    return dict(model=audit.ACC, protein_id=audit.PID, alignment_from=1, alignment_to=19, hmm_from=1,
                hmm_to=17, sequence_bits="36.1", domain_bits="35.3", domain_number=1, table_line=4)


@pytest.fixture(autouse=True)
def synthetic_control(monkeypatch):
    monkeypatch.setattr(audit, "EXP1_HIT", audit.digest(audit.prior.encode(hit())))


def test_pre_admission_snapshot_requires_parity_and_excludes_control():
    # The historical verifier operates before the five additions in this PR.
    models = {f"PF{i:05}.1" for i in range(1, 420)}
    enum = {"Pfam:" + acc.split(".")[0]: None for acc in models}
    assert audit.admission(models, enum)["in_scope_admitted"] == 0
    with pytest.raises(ValueError, match="pilot parity"):
        audit.admission(models, {**enum, audit.TRAIT: None})
    with pytest.raises(ValueError, match="admission drift"):
        audit.admission(models - {"PF00001.1"} | {audit.ACC},
                        {key: None for key in (enum.keys() - {"Pfam:PF00001"}) | {audit.TRAIT}})


def test_gate_failure_must_be_exact():
    def missing():
        raise ValueError(audit.BLOCK)

    assert audit.expect_rejection(missing, audit.BLOCK) == audit.BLOCK
    with pytest.raises(ValueError, match="unexpected gate failure"):
        audit.expect_rejection(missing, "wrong reason")
    with pytest.raises(ValueError, match="expected production hold"):
        audit.expect_rejection(lambda: True, audit.BLOCK)


def test_inventory_cannot_change_or_replace_the_control():
    models = [dict(key=k, name=name, targets=[{"protein_id": "UniProtKB:" + pid} for pid in sorted(group)])
              for k, (name, _, group) in audit.prior.SCOPE.items()]
    models[0].update(accession=audit.ACC, trait_id=audit.TRAIT, category="SEQ_FAMILY", ga=["27", "27"], length=144)
    plan = dict(base=audit.scope.BASE, canary=audit.KEY, models=models, model_count=5, pairs=8,
                distinct_proteins=8, published_isa=False)
    assert audit.frozen_scope(plan) == models[0]
    for bad in (models[::-1], models[1:], models + models[:1]):
        with pytest.raises(ValueError, match="frozen scope"):
            audit.frozen_scope(dict(plan, models=bad))
    changed = deepcopy(plan)
    changed["models"][0]["ga"][1] = "26"
    with pytest.raises(ValueError, match="control identity"):
        audit.frozen_scope(changed)


@pytest.mark.parametrize("change", [
    {"alignment_from": 2}, {"alignment_to": 18}, {"hmm_from": 2}, {"hmm_to": 16},
    {"sequence_bits": "36.2"}, {"domain_bits": "35.4"}, {"domain_number": 2}, {"table_line": 5},
    {"protein_id": audit.PID + "-2"}, {"model": "PF30011.2"},
])
def test_coordinate_score_and_identity_tampering(change):
    with pytest.raises(ValueError, match="EXP1 measurements"):
        audit.check_hit([hit() | change])


@pytest.mark.parametrize("count", [0, 2])
def test_complete_single_hit_required(count):
    with pytest.raises(ValueError, match="one EXP1 alignment"):
        audit.check_hit([hit()] * count)


@pytest.mark.parametrize("change", [
    {"exploratory": False}, {"profile_match_only": False}, {"published_isa": True},
    {"grounding_eligible": True}, {"exit_code": 1},
])
def test_unapproved_status_or_failure(change):
    flags = dict(exploratory=True, profile_match_only=True, published_isa=False, grounding_eligible=False, exit_code=0)
    audit.check_private(flags)
    with pytest.raises(ValueError, match="private status"):
        audit.check_private(flags | change)


def test_terms_are_bound_to_source():
    entries = [{"local_name": "pfam/38.2/Pfam-A.hmm.gz", "license": "CC0-1.0", "status": "candidate"},
               {"source": "uniprot_proteome_panel", "url": "/uniprot_sprot.fasta.gz", "name": "2026_04",
                "license": "CC BY 4.0 (UniProt Consortium)", "status": "candidate"}]
    assert audit.terms(entries)["source_status"] == "candidate"
    entries[1]["license"] = "unknown"
    with pytest.raises(ValueError, match="terms"):
        audit.terms(entries)


def test_partition_rejects_unlisted_files_changed_bytes_and_symlinks(tmp_path):
    stage = tmp_path.resolve() / audit.ACC
    (stage / audit.ACC).mkdir(parents=True)
    manifest = {}
    for name in audit.FILES:
        (stage / name).write_bytes(b"synthetic")
        manifest[f"runs/{audit.ACC}/{name}"] = audit.digest(b"synthetic")
    assert set(audit.partition(stage, manifest)) == set(audit.FILES)
    item = stage / "receipt.json"
    item.write_bytes(b"changed")
    with pytest.raises(ValueError, match="drift"):
        audit.partition(stage, manifest)
    item.unlink()
    item.symlink_to(stage / "targets.fasta")
    with pytest.raises(ValueError, match="unsafe input"):
        audit.partition(stage, manifest)
    (stage / "extra").touch()
    with pytest.raises(ValueError, match="inventory"):
        audit.partition(stage, manifest)


def test_aggregate_has_no_native_or_target_identifiers():
    r = dict(production="HOLD", qualification="HOLD", state="PRIVATE_REPLAY_VERIFIED", isa_rows=0, hit=hit())
    summary = audit.aggregate(r)
    assert summary["verified_pairs"] == 1 and summary["remaining_pairs"] == 7
    assert summary["production_eligible"] == summary["canonical_gains"] == summary["published_isa_rows"] == 0
    assert all(x not in str(summary) for x in (audit.PID, audit.ACC, "sequence_bits", "alignment_from", "sha256"))
    with pytest.raises(ValueError, match="control status"):
        audit.aggregate(r | {"isa_rows": 1})
