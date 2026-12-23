"""Offline checks for the #1869 follow-up, 2026-12-23."""

import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pfam_isa_inputs as inputs  # noqa: E402
from adhoc import audit_pfam_backlog as audit  # noqa: E402
from adhoc import scan_plant_panel as panel  # noqa: E402
from adhoc.select_plant_pfam import traits  # noqa: E402

COHORTS = {"yeast-maize": inputs.YEAST_MAIZE_MODELS, "cellular": inputs.CELLULAR_MODELS}
SELECTED = inputs.YEAST_MAIZE_MODELS | inputs.CELLULAR_MODELS
QUEUE = ROOT / "data/methods/pfam-multiple-lead-backlog.json"


def test_audit_counts_proteins_not_taxa_and_deduplicates_across_tiers():
    yeast = "NCBITaxon:559292"
    records = {"a": {"proteins": ["1", "2"]}, "b": {"proteins": ["2", "3"]},
               "c": {"proteins": ["3", "4", "3"]}}
    taxa = {"1": yeast, "2": yeast, "3": "other", "4": "another"}
    tiers = audit.audit(records, taxa, {"a"}, {"c"})
    assert tiers["multiple_reference"]["before"]["multiple_taxa_overall"] == 0
    assert tiers["one_reference"]["remaining"]["profiles"] == 1
    assert tiers["outside_reference"]["before"]["lead_pairs"] == 2
    assert tiers["all"]["before"] == dict(profiles=3, lead_pairs=6, distinct_proteins=4, distinct_taxa_overall=3,
                                          reference_pairs=3, distinct_reference_taxa=1, multiple_taxa_overall=2,
                                          multiple_reference_taxa=0)
    for first, second in [({"b"}, set()), (set(), {"a"}), ({"a"}, {"a"}), ({"missing"}, set())]:
        with pytest.raises(ValueError, match="tier"):
            audit.audit(records, taxa, first, second)
    with pytest.raises(ValueError, match="distinct leads"):
        audit.audit({"a": {"proteins": ["1", "1"]}}, taxa, {"a"}, set())


def test_outside_taxon_does_not_count_as_a_second_reference_taxon():
    records = {"a": {"proteins": ["1", "2", "3"]}, "b": {"proteins": ["1", "4"]}}
    taxa = {"1": "NCBITaxon:559292", "2": "NCBITaxon:559292", "3": "other", "4": "NCBITaxon:284812"}
    stats = audit.audit(records, taxa, {"a"}, set())["multiple_reference"]
    assert stats["before"]["multiple_taxa_overall"] == 2
    assert stats["before"]["multiple_reference_taxa"] == 1
    assert stats["selected"]["distinct_reference_taxa"] == 1
    assert stats["selected"]["multiple_reference_taxa"] == 0
    assert stats["remaining"]["multiple_reference_taxa"] == 1


def test_bind_rejects_changed_profiles_leads_and_source_bytes():
    source = dict(model="PF17114.11", proteins=["1", "2"], sha256="a", path="trait")
    row = dict(lead_ids=("1", "2"), trait_sha256="a")
    catalogue = {"PF17114.11": row}
    assert audit.bind({"PF17114": source}, catalogue) == {"PF17114"}
    for changed in [dict(model="PF17114.12"), dict(proteins=["1", "3"]), dict(sha256="b")]:
        with pytest.raises(ValueError, match="catalogue"):
            audit.bind({"PF17114": source | changed}, catalogue)
    for records in [{}, {"a": dict(source, path="new")}, {"a": dict(source, sha256="b")}]:
        with pytest.raises(ValueError):
            audit.check_traits({"a": source}, records)


@pytest.mark.parametrize("revision", [audit.BASE, panel.REVISION])
def test_selected_traits_still_empty_and_unchanged(revision):
    if subprocess.run(["git", "--no-replace-objects", "cat-file", "-e", revision],
                      cwd=ROOT, capture_output=True).returncode:
        pytest.skip(f"Fetch immutable PTM revision {revision} for byte verification")
    source = {k.split(".")[0]: dict(sha256=v["trait_sha256"],
                                   path=f"data/traits/sequence/{v['category']}/pfam/{v['slug']}.yaml")
              for k, v in SELECTED.items()}
    audit.check_traits(source, dict(traits(set(source), revision)))


def test_frozen_queue_reconciles_to_both_manifests():
    raw = QUEUE.read_bytes()
    assert panel.sha(raw) == "0b54b2048224a45314aee5799cb2415426b69a3836e34642b8356c4022daff06"
    snapshot = json.loads(raw)
    assert snapshot["control"] is None and snapshot["base"] == audit.BASE and snapshot["profiles"] == 1748
    tiers = snapshot["tiers"]
    groups = ["multiple_reference", "one_reference", "outside_reference"]
    assert [tiers[k]["before"]["profiles"] for k in groups] == [33, 66, 1649]
    assert [tiers[k]["remaining"]["profiles"] for k in groups] == [28, 60, 1632]
    assert tiers["multiple_reference"]["before"]["multiple_taxa_overall"] == 6
    assert tiers["multiple_reference"]["before"]["multiple_reference_taxa"] == 1
    for metric in ("profiles", "lead_pairs", "reference_pairs", "multiple_taxa_overall", "multiple_reference_taxa"):
        for tier in tiers.values():
            assert tier["before"][metric] == tier["selected"][metric] + tier["remaining"][metric]
        for stage, totals in tiers["all"].items():
            assert totals[metric] == sum(tiers[k][stage][metric] for k in groups)
    for key, models in [("multiple_reference", inputs.YEAST_MAIZE_MODELS), ("all", SELECTED)]:
        selected = tiers[key]["selected"]
        assert selected["profiles"] == len(models)
        assert selected["lead_pairs"] == sum(len(m["lead_ids"]) for m in models.values())
        assert selected["distinct_proteins"] == len({p for m in models.values() for p in m["lead_ids"]})


def test_catalogues_use_separate_run_identities():
    def profiles(models):
        return [({"model_accession": k}, b"") for k in models]

    assert len(SELECTED) == 28
    for group, models in COHORTS.items():
        assert panel.cohort_name(panel.catalogue_pins(profiles(models))) == group
        for other in [SELECTED, inputs.REFERENCE_MODELS, inputs.ALL_TAXA_MODELS]:
            with pytest.raises(ValueError, match="separately"):
                panel.catalogue_pins(profiles(models) + profiles(other))


def table(group, kind, digest):
    path = ROOT / "data/methods" / f"{group}-pfam-{kind}.tsv"
    raw = path.read_bytes()
    assert panel.sha(raw) == digest
    rows = list(csv.DictReader(raw.decode("ascii").splitlines(), delimiter="\t"))
    assert [r["model_accession"] for r in rows] == sorted(COHORTS[group])
    return rows


@pytest.mark.parametrize("group,examples_sha,counts_sha,expected", [
    ("yeast-maize", "7e74c81bd9923f9d72b15b5135695f08da77105a98df31c68e4b64ff6a3886c9",
     "4a6f9af1bb52b36ac79167960739030275a14318088cf485e1b0f0fbd6cb2054", (54, 54, 54, 54, 0, 12, 12)),
    ("cellular", "b8d5ec178f6937a5d9a733c6fce74d0b83be9b875b8fc83b6b2a6576b6ecbbe0",
     "89c8556fb9e308eb90214022f2a27884d360630696a1d1a394b5834a9428d6e9", (126, 126, 147, 153, 6, 17, 17)),
])
def test_verified_export(group, examples_sha, counts_sha, expected):
    examples = table(group, "examples", examples_sha)
    counts = table(group, "counts", counts_sha)
    fields = ("lead_pairs", "recovered_pairs", "isa_pairs", "isa_occurrences",
              "repeated_pairs", "discovery_pairs", "discovery_alignments")
    assert tuple(sum(int(r[f]) for r in counts) for f in fields) == expected
    for row, stats in zip(examples, counts, strict=True):
        key = row["model_accession"]
        leads = COHORTS[group][key]["lead_ids"]
        assert row["trait_id"] == "Pfam:" + key.split(".")[0]
        assert len(leads) == int(stats["lead_pairs"]) >= 2
        assert row["missing_lead_ids"] == "" and int(stats["recovered_pairs"]) == len(leads)
        for k in stats.keys() & row.keys():
            assert row[k] == stats[k]
        assert int(stats["isa_pairs"]) >= int(stats["recovered_pairs"])
        assert int(stats["isa_pairs"]) + int(stats["repeated_pairs"]) <= int(stats["isa_occurrences"])
        assert int(stats["discovery_pairs"]) <= int(stats["discovery_alignments"])
        assert stats["examples"] == "1" and row["protein_id"] in leads
        assert row["evidence_class"] == "ISA" and row["uniprot_release"] == "2026_04"
        assert row["occurrence_id"].startswith("ptm-isa:") and inputs.SHA256_RE.fullmatch(row["sequence_sha256"])
        assert panel.TAXON_RE.fullmatch(row["taxon_id"]) and int(row["sequence_version"]) > 0
        assert 1 <= int(row["alignment_from"]) <= int(row["alignment_to"]) <= int(row["sequence_length"])
        assert 1 <= int(row["hmm_from"]) <= int(row["hmm_to"]) <= int(row["model_length"])
    control, = [row for row in examples if row["model_accession"].split(".")[0] == audit.CONTROLS[group]]
    assert (control["alignment_from"], control["alignment_to"], control["domain_score_bits"]) == (
        ("59", "203", "197.0") if group == "yeast-maize" else ("216", "360", "236.3"))


def test_combined_examples():
    rows = []
    for cohort in COHORTS:
        with (ROOT / f"data/methods/{cohort}-pfam-examples.tsv").open(encoding="ascii", newline="") as stream:
            rows.extend(csv.DictReader(stream, delimiter="\t"))
    for field in ("trait_id", "protein_id", "occurrence_id"):
        assert len({row[field] for row in rows}) == len(rows) == 28
    assert len({row["taxon_id"] for row in rows}) == 24
    assert sum(r["taxon_id"] in audit.REFERENCE for r in rows) == 6


def test_replay_guide_names_the_historical_checkpoint():
    guide = (ROOT / "research/pfam-multiple-lead-backlog.md").read_text(encoding="utf-8")
    assert "git fetch --no-tags origin refs/pull/1838/head refs/pull/1869/head" in guide
    for revision in (audit.BASE, panel.REVISION):
        assert f"git --no-replace-objects cat-file -e '{revision}^{{commit}}'" in guide


@pytest.mark.parametrize("column,filename", [
    (1, '"$catalogue"'),
    (1, '"data/methods/$group-pfam-counts.tsv"'),
    (2, '"data/methods/$group-pfam-examples.tsv"'),
])
def test_replay_guide_matches_exact_version_in_correct_column(column, filename):
    program = f"${column} == id"
    command = f"""awk -F '\\t' -v id="$control" '{program}' {filename} | cmp"""
    guides = ["human-mouse-pfam-expansion.md"]
    if filename == '"$catalogue"':
        guides.append("pfam-multiple-lead-backlog.md")
    for guide in guides:
        assert command in (ROOT / "research" / guide).read_text(encoding="utf-8")
    control = "PF30674.1"
    match = f"{control}\tother\n" if column == 1 else f"other\t{control}\n"
    wrong = "\t".join(reversed(match.rstrip().split("\t"))) + "\n"
    sample = wrong + match.replace(control, control + "0") + match
    result = subprocess.run(["awk", "-F", r"\t", "-v", f"id={control}", program], input=sample,
                            capture_output=True, text=True, check=True)
    assert result.stdout == match
