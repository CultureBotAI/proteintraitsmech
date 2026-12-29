"""PTM M5 #1966, 2026-12-28. Offline inventory and legacy pilot gates on invented fixtures."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_interpro_next50_1966 as task  # noqa: E402
from test_m5_filtered_role_review import make_case  # noqa: E402

index = task.refresh
TRAIT = "InterPro:IPR990001"
PID = "UniProtKB:MOCK1"
PATH = "data/traits/sequence/domain/interpro/ribosomal-protein-example-ipr990001.yaml"


def exclusions():
    return SimpleNamespace(closed=set(), paths=set(), blocked=set(), avoid=set())


def indexed(trait=TRAIT, pid=PID):
    return dict(trait_id=trait, path=PATH.replace("ipr990001", trait.split(":")[1].lower()), blob="abc",
                source="InterPro", matches=[dict(number=1, protein_id=pid, profile=True, stored=True)])


def test_index_control_before_full_and_flat_counts():
    target = indexed()
    files = {PATH: "abc", "backed.yaml": "def", "other.yaml": "ghi"}
    assert index.control_target({"rows": [target]}, files) == target
    with pytest.raises(ValueError, match="unchanged"):
        index.control_target({"rows": [target]}, {PATH: "def"})
    census = {"traits": {"all": 3, "strict_gap_registry_accession_match": 1, "sequence_backed": 1,
                         "strict_gap": 2}, "by_source": {"InterPro": {"strict_gap_registry_accession_match": 1}}}
    calls = []

    def read(parts):
        calls.append(parts)
        results = [(TRAIT, "match", target)]
        if len(parts[0]) == 3:
            results.extend([("T:other", "other_gap", None), ("T:backed", "backed", None)])
        return [results]

    one = index.inventory("control", {}, files, read, census, target)
    assert len(calls) == 1
    with pytest.raises(ValueError, match="replay"):
        index.inventory("full", {}, files, read, census, target, one + b" ")
    assert len(calls) == 2
    full = json.loads(index.inventory("full", {}, files, read, census, target, one))
    assert len(calls) == 4 and full["stored_by_source"] == {"InterPro": 1}
    census["traits"]["all"] += 1
    with pytest.raises(ValueError, match="census"):
        index.compare_census(full, census)


def shortlist(rows, banned=None, **extra):
    refs = {PID: dict(protein_label="Splicing factor synthetic", taxon_id=task.d.TAXA[0],
                      reviewed=True, uniprot_release="2026_03")}
    refs[PID].update(extra)
    refs["UniProtKB:MOCK2"] = dict(refs[PID], taxon_id=task.d.TAXA[1])
    positions = {pid: (n, "a" * 64) for n, pid in enumerate(refs, 1)}
    return task.propose(rows, refs, positions, banned or exclusions())


def test_stable_order_and_one_sealed_choice_per_trait():
    records = [indexed(f"InterPro:IPR{990000 + i}", PID if i % 2 else "UniProtKB:MOCK2")
               for i in range(1, 65)]
    records[0]["matches"].insert(0, indexed(pid="UniProtKB:MOCK2")["matches"][0])
    rows, counts = shortlist(records)
    assert len(rows) == 50 and counts == [32, 32]
    assert [r["rank"] for r in rows] == list(range(1, 51))
    assert [r["taxon_id"] for r in rows] == list(task.d.TAXA) * 25
    assert rows == shortlist(records[::-1])[0]
    with pytest.raises(ValueError, match="duplicate"):
        shortlist(records + records[:1])


@pytest.mark.parametrize("variant", ["closed", "paths", "avoid", "stored", "profile", "reviewed",
                                     "wrong_taxon", "source", "fragment", "unknown", "restricted"])
def test_metadata_cannot_bypass_eligibility(variant):
    banned, row, extra = exclusions(), indexed(), {}
    if variant in ("closed", "paths", "avoid"):
        getattr(banned, variant).add(dict(closed=TRAIT, paths=PATH, avoid=PID)[variant])
    elif variant in ("stored", "profile"):
        row["matches"][0][variant] = False
    elif variant == "source":
        row["source"] = "Pfam"
    elif variant == "reviewed":
        extra["reviewed"] = 1
    elif variant == "wrong_taxon":
        extra["taxon_id"] = "NCBITaxon:99999"
    else:
        extra["protein_label"] = "Splicing factor " + ("host" if variant == "restricted" else variant)
    assert not shortlist([row], banned, **extra)[0]


def test_extra_carriers_and_preexisting_role_holds():
    earlier = {"rows": [dict(rank=n, protein_id=pid) for n, pid in ((41, "a"), (45, "b"), (46, "b"))],
               "role_notes": {"c": {"decision": "hold"}}, "skipped": []}
    later = {"skipped": [{"reason": "excluded_source", "protein_id": "b"}], "carrier_context_only": {}}
    assert task.immediate_carriers(earlier, later) == ({"a", "b", "c"}, {"a", "b"})


def test_no_substitution_even_when_first_is_held():
    sealed = [{"rank": n, "name": str(n)} for n in range(1, 4)]
    calls = []

    def visit(row):
        calls.append(row["rank"])
        return dict(row, disposition="held")

    first, = task.visit_prefix(sealed, visit, 1)
    assert calls == [1] and first["disposition"] == "held"
    with pytest.raises(ValueError, match="control required"):
        task.visit_prefix(sealed, visit, 2)
    with pytest.raises(ValueError, match="replay"):
        task.visit_prefix(sealed, visit, 2, first)
    assert calls == [1, 1]
    with pytest.raises(ValueError, match="substitution"):
        task.visit_prefix(sealed, lambda row: dict(row, name="other", disposition="held"), 1)


def test_same_control_and_counted_failure_in_a_synthetic_prefix():
    rows = [{"rank": i} for i in range(1, 5)]

    def visit(row):
        return dict(row, disposition="held" if row["rank"] == 2 else "identity_preview")

    one, = task.visit_prefix(rows, visit, 1)
    result = task.visit_prefix(rows, visit, 3, one)
    assert [r["rank"] for r in result] == [1, 2, 3] and result[1]["disposition"] == "held"
    with pytest.raises(ValueError, match="replay"):
        task.visit_prefix(rows, visit, 2, dict(one, rank=3))


@pytest.mark.parametrize("variant,reason", [
    ("ordinary", None), ("cap", "outside_stored_cap"), ("stale", "unverified_date"),
    ("missing", "missing_function_context"), ("restricted", "source_scope"),
    ("record", "record_scope"), ("membership", "missing_or_ambiguous_DAT_membership"),
    ("axis", "profile_membership"), ("fragment", "excluded_source"),
    ("sibling", "prior_link_or_qualification"), ("ambiguous", "no_unique_existing_example"),
    ("identity", "source integrity"), ("closed", "closed subject"), ("example", "example drift"),
])
def test_control_only_existing_exact_legacy(monkeypatch, variant, reason):
    def forbidden(*args, **kwargs):
        pytest.fail("classifier reached by the metadata-only candidate path")

    monkeypatch.setattr(task.d, "role", forbidden)
    monkeypatch.setattr(task.tail.p, "source_reason", forbidden)
    monkeypatch.setattr(task.old, "context", forbidden)
    monkeypatch.setattr(task.tail, "assess", forbidden)
    case = make_case(*([] if variant == "missing" else ["Synthetic ordinary annotation."]),
                     trait=TRAIT, pid=PID, preceding=12 if variant == "cap" else 0,
                     flags="Fragment" if variant == "fragment" else "",
                     dr=[] if variant == "membership" else None)
    refs, locations, profiles, dat, fasta = sources = case["sources"]
    doc = json.loads(case["record_bytes"])
    example = {"protein_id": PID, **doc["canonical_examples"][0]}
    doc["canonical_examples"] = [example]
    banned = exclusions()
    if variant == "stale":
        example["fetched_at"] = "1998-02-03"
    if variant == "restricted":
        dat[PID] = dat[PID].replace(b"SQ   ", b"KW   host\nSQ   ")
    if variant == "record":
        doc["synonyms"] = ["synthetic", "plant hosts"]
    if variant == "axis":
        profiles[PID][0]["axes"][TRAIT] = "FUNCTION"
    if variant == "sibling":
        doc["canonical_examples"].append(dict(example, protein_id="UniProtKB:MOCK2", sequence_version=1))
    if variant == "ambiguous":
        doc["canonical_examples"].append(deepcopy(example))
    if variant == "identity":
        fasta[PID][1] = b"XXXX\n"
    if variant == "closed":
        banned.avoid.add(PID)
    raw = yaml.safe_dump(doc, sort_keys=False).encode()
    oid = hashlib.sha1(b"blob %d\0" % len(raw) + raw, usedforsecurity=False).hexdigest()
    gap = index.index.entry(doc, PATH, oid, refs)[1]
    item = dict(trait_id=TRAIT, protein_id=PID, record_path=PATH, blob=oid, taxon_id=task.d.TAXA[0],
                registry_line=locations[PID][0], registry_row_sha256=locations[PID][1],
                example_number=2 if variant == "example" else 1, rank=1, name_rule=1)
    # These minimal fixtures omit production schema fields. Use the real renderer and round trip.
    monkeypatch.setattr(task, "priority", lambda _: 1)
    monkeypatch.setattr(task.d, "check_record", lambda *_: None)
    monkeypatch.setattr(task.d, "git", lambda *_: oid.encode())
    monkeypatch.setattr(task.q, "schema_ok", lambda *_: True)
    args = item, banned, gap, sources, lambda _: (PATH, oid, raw, doc)
    if variant in ("identity", "closed", "example"):
        with pytest.raises(ValueError, match=reason):
            task.inspect_one(*args)
        return
    result = task.inspect_one(*args)
    if reason:
        assert result["disposition"] == "held" and reason in result["reason"]
        assert "projected_sha256" not in result
    else:
        assert result["projected"]["strict"] == 1 and result["qualification"] == task.q.LEGACY
        assert result["role_assigned"] is False and result["function_evidence"] is None
        assert result["full_byte_reversal"] and result["reversed_sha256"] == task.digest(raw)
        assert result["coordinate_claims"] == 0 and set(result["added_fields"]) == set(task.q.PIN_FIELDS)
        assert not {"trait_label", "protein_label", "dat_dr"} & result.keys()
        assert result == task.inspect_one(*args)


@pytest.mark.parametrize("content,reason", [
    (b"", "missing_function_context"),
    (b"CC   -!- FUNCTION:   {ECO:0000000}.\n", "missing_function_context"),
    (b"CC   -!- FUNCTION: first.\nCC   -!- FUNCTION:  .\n", "missing_function_context"),
    (b"CC   -!- FUNCTION: first.\nCC   -!- FUNCTION: host.\n", "excluded_source"),
    (b"CC   -!- FUNCTION: anti-\nCC       bacterial.\n", "excluded_source"),
    (b"DE   Flags: Fragments;\nCC   -!- FUNCTION: ordinary.\n", "excluded_source"),
    (b"DE   AltName: Full=Host;\nCC   -!- FUNCTION: ordinary.\n", "excluded_source"),
    (b"CC   -!- FUNCTION: example.\nCC       continued.\nCC   -!- FUNCTION: other.\n", ""),
])
def test_no_positive_classifier_or_text(monkeypatch, content, reason):
    monkeypatch.setattr(task.d, "role", lambda *_: pytest.fail("positive classifier invoked"))
    monkeypatch.setattr(task.old, "context", lambda *_: pytest.fail("role helper invoked"))
    monkeypatch.setattr(task.tail.p, "source_reason", lambda *_: pytest.fail("role path invoked"))
    raw = b"DE   RecName: Full=Example;\n" + content
    result, observed = task.metadata_context(raw)
    assert observed == reason
    if reason:
        assert result == []
    else:
        assert [r["field"] for r in result] == ["DE", "CC FUNCTION", "CC FUNCTION"]
        for row in result:
            assert set(row) == {"field", "start", "end", "lines_sha256"}
            span = b"".join(raw.splitlines(keepends=True)[row["start"] - 1:row["end"]])
            assert row["lines_sha256"] == task.digest(span)


def test_original_order_and_exclusions_are_immutable(monkeypatch):
    sealed = {name: b"a\nb\n" for name in ("proposal.json", "proposal.tsv", "excluded-traits.txt",
                                           "held-carriers.txt", "avoided-carriers.txt")}
    monkeypatch.setattr(task.io, "verify_manifest", lambda *args: sealed)
    task.check_original_plan(None, sealed)
    for name in sealed:
        with pytest.raises(ValueError, match="drift"):
            task.check_original_plan(None, {**sealed, name: b"b\na\n"})
