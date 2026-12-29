"""PTM M5 #1966, 2026-12-28. Offline contract tests for the fixed private replay.

Use synthetic metadata and a temporary partition. These tests need no private
release data, native search, generated ISA rows or production configuration edits.
"""
from copy import deepcopy
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import m5_pfam_1966_replay as replay  # noqa: E402


def model(key):
    name, _, group = replay.prior.SCOPE[key]
    category = "domain" if key == "PF28697" else "family"
    slug = name.lower().replace("_", "-") + "-" + key.lower()
    return dict(key=key, name=name, accession=key + ".1", trait_id="Pfam:" + key, targets=sorted(group),
                trait_path=f"data/traits/sequence/{category}/pfam/{slug}.yaml", category="SEQ_" + category.upper(),
                git_blob="1" * 40, trait_sha256="a" * 64, length=144, ga=["27", "27"])


def inputs(key):
    m = model(key)
    record = dict(identifier=m["trait_id"], trait_category=m["category"], trait_axis="SEQUENCE",
                  mapping_status="SEEDED", term_kind="CLASS", license="public domain (Pfam / InterPro)",
                  synonyms=[dict(synonym_text=m["name"], synonym_type="EXACT_SYNONYM")])
    header = dict(ACC=m["accession"], NAME=m["name"], ALPH="amino", LENG="144", GA="27 27;")
    return m, record, header


def test_phase_order_and_counts():
    inventory = [model(k) for k in replay.prior.KEYS]
    first, rest, repeat = (replay.selected(inventory, mode) for mode in ("exp1", "seven", "repeat"))
    assert first[0]["key"] == "PF30011" and first + rest == repeat
    assert [(len(ms), sum(len(m["targets"]) for m in ms)) for ms in (first, rest, repeat)] == [
        (1, 1), (4, 7), (5, 8)]
    for stale in (inventory[::-1], inventory[:-1], inventory + first):
        with pytest.raises(ValueError, match="scope or order"):
            replay.selected(stale, "seven")


@pytest.mark.parametrize("key", replay.prior.KEYS)
def test_case_sensitive_mapping(key):
    m, r, h = inputs(key)
    checked = replay.mapping(m, r, h)
    assert checked["slug"] == Path(m["trait_path"]).stem
    assert checked["category"] == ("domain" if key == "PF28697" else "family")
    assert checked["exact_synonym"] == h["NAME"]
    for synonym in ({"synonym_text": h["NAME"].swapcase(), "synonym_type": "EXACT_SYNONYM"},
                    {"synonym_text": h["NAME"], "synonym_type": "BROAD_SYNONYM"}):
        with pytest.raises(ValueError, match="exact synonym"):
            replay.mapping(m, dict(r, synonyms=[synonym]), h)


@pytest.mark.parametrize("section,field,value", [
    (0, "trait_path", "data/traits/sequence/family/pfam/EXP1-pf30011.yaml"),
    (0, "trait_path", "data/traits/sequence/family/pfam/exp1-pf30011.yaml"),
    (0, "category", "SEQ_FAMILY"), (1, "trait_category", "SEQ_FAMILY"),
    (1, "term_kind", "INSTANCE"), (1, "mapping_status", "DEPRECATED"),
    (1, "canonical_examples", [{}]), (1, "license", "unclear"),
    (2, "ALPH", "DNA"), (2, "GA", "27 26;"), (2, "ACC", "PF28697.2"), (2, "NAME", "DGAT3-N"),
])
def test_identity_and_term_drift(section, field, value):
    args = inputs("PF28697")
    args[section][field] = value
    with pytest.raises(ValueError):
        replay.mapping(*args)


def test_duplicate_or_incomplete_coverage():
    hits = [dict(protein_id=pid, model="PF28735.1", table_line=line, domain_number=1)
            for line, pid in enumerate(("P48505", "Q94K78"), 4)]
    ids = ["P48505", "Q94K78"]
    replay.coverage(hits, "PF28735.1", ids)
    for bad in (hits[:1], hits + hits[:1], [hits[0], hits[0]], [hits[0], dict(hits[1], table_line=4)],
                [hits[0], dict(hits[1], domain_number=2)], [hits[0], dict(hits[1], model="PF28735.2")]):
        with pytest.raises(ValueError):
            replay.coverage(bad, "PF28735.1", ids)


def test_accepted_exp1_comparison_binds_input_and_native_hashes(monkeypatch):
    hit = dict(model="PF30011.1", protein_id="UniProtKB:Q07541", alignment_from=1, alignment_to=19,
               hmm_from=1, hmm_to=17, sequence_bits="36.1", domain_bits="35.3", domain_number=1, table_line=4)
    monkeypatch.setattr(replay.one, "EXP1_HIT", replay.digest(replay.prior.encode(hit)))
    accepted = dict(hit=hit, sha256={"receipt.json": "a" * 64},
                    source_checks=dict(residues_sha256="b" * 64, dat_entry_sha256="c" * 64))
    result = dict(hits=[hit], sha256=accepted["sha256"],
                  targets=[dict(sequence_sha256="b" * 64, dat_entry_sha256="c" * 64)])
    replay.compare_control(result, accepted)
    for field in ("sequence_sha256", "dat_entry_sha256"):
        bad = deepcopy(result)
        bad["targets"][0][field] = "x" * 64
        with pytest.raises(ValueError, match="accepted EXP1"):
            replay.compare_control(bad, accepted)
    with pytest.raises(ValueError, match="accepted EXP1"):
        replay.compare_control(dict(result, sha256={}), accepted)


def test_partition_requires_exact_inventory(tmp_path):
    acc = "PF30011.1"
    stage = tmp_path.resolve() / acc
    (stage / acc).mkdir(parents=True)
    expected = {}
    for name in ("receipt.json", "targets.fasta", *[acc + "/" + n for n in replay.NATIVE_FILES]):
        (stage / name).write_bytes(b"synthetic")
        expected[f"runs/{acc}/{name}"] = replay.digest(b"synthetic")
    assert len(replay.saved_partition(stage, acc, expected)) == 6
    (stage / acc / "main.out").write_bytes(b"changed")
    with pytest.raises(ValueError, match="drift"):
        replay.saved_partition(stage, acc, expected)
    (stage / acc / "main.out").unlink()
    with pytest.raises(ValueError, match="inventory"):
        replay.saved_partition(stage, acc, expected)


def test_aggregate_excludes_ids_and_never_credits_production():
    results = []
    for key in replay.prior.KEYS:
        m = model(key)
        hits = [dict(model=m["accession"], protein_id=pid) for pid in m["targets"]]
        targets = [dict(taxon_id=t, sequence_length=1, by_similarity=False)
                   for t in replay.prior.SCOPE[key][2].values()]
        results.append(dict(hits=hits, targets=targets, mapping=dict(category=Path(m["trait_path"]).parts[-3])))
    counts = replay.summary(results)
    assert [counts[k] for k in ("profiles", "pairs", "proteins", "intervals", "taxa")] == [5, 8, 8, 8, 4]
    assert counts["family_profiles"] == 4 and counts["domain_profiles"] == 1
    assert counts["production"] == counts["qualification"] == "HOLD"
    assert counts["new_searches"] == counts["published_isa_rows"] == counts["canonical_gains"] == 0
    assert "Q07541" not in str(counts) and "PF30011" not in str(counts)
    with pytest.raises(ValueError, match="multiplicity"):
        replay.summary(results + results[:1])
