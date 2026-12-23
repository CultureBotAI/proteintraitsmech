"""Offline tests for the all-taxa Pfam follow-up to #1840, 2026-12-20."""

import csv
import gzip
import json
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import pfam_isa_inputs as inputs  # noqa: E402
from adhoc import build_plant_pfam_catalogue as build  # noqa: E402
from adhoc import scan_plant_panel as panel  # noqa: E402
from adhoc import select_all_taxa_pfam as census  # noqa: E402
from adhoc import select_plant_pfam as select  # noqa: E402
from adhoc import summarize_all_taxa_pfam as report  # noqa: E402

ENTRY = b"""ID   SAMPLE Reviewed; 4 AA.
AC   Q12345; P12345;
DT   01-JAN-2026, sequence version 2.
DE   RecName: Full=Example;
OC   Eukaryota; Fungi;
OX   NCBI_TaxID=559292;
DR   Pfam; PF28355; MDM34_C; 1.
SQ   SEQUENCE 4 AA;
     AAAA"""
CONTROL = "PF28355.1"


@pytest.mark.parametrize("mode", [[], ["--plan"]])
def test_explicit_empty_control_never_runs_the_whole_census(monkeypatch, capsys, mode):
    monkeypatch.setattr(sys, "argv", ["select", "--dat", "dat", "--panel", "panel",
                                      "--archive", "archive", "--only", "", *mode])
    with pytest.raises(SystemExit) as error:
        census.main()
    assert error.value.code == 2
    assert "one unversioned Pfam accession" in capsys.readouterr().err


def test_summarize_replays_every_partition_and_compares_all_columns(tmp_path, monkeypatch):
    out = tmp_path / "screen"
    directory = out / CONTROL
    directory.mkdir(parents=True)
    for name in ("model.hmm", "main.out", "stderr.log", "hits.domtblout"):
        (directory / name).write_bytes(b"")
    (tmp_path / "unique.fasta").write_bytes(b"")
    table = tmp_path / "accessions.tsv"
    table.write_bytes(b"protein_id\n")
    mapping = dict(model_accession=CONTROL, trait_id="Pfam:PF28355", model_name="MDM34_C",
                   model_length=46, model_sha256="a" * 64)
    models = [(mapping, b"")]
    plan = dict(fasta_sha256=panel.sha(b""), accessions_sha256=panel.digest(table),
                executable_sha256="b" * 64, **panel.catalogue_pins(models))
    search = dict(model_sha256=mapping["model_sha256"], executable_sha256=plan["executable_sha256"],
                  domtblout_sha256=panel.sha(b""), hit_count=0,
                  started_at="2026-12-20T01:00:00+00:00", finished_at="2026-12-20T01:00:02+00:00")
    monkeypatch.setattr(panel, "run_search", lambda **kwargs: ([], search))
    monkeypatch.setattr(panel, "replay_search", lambda **kwargs: [])
    args = out, tmp_path, models, {}, plan, {}, None
    panel.execute(*args, verify=False)
    rows = []
    panel.execute(*args, verify=True, report=rows)
    path = tmp_path / "examples.tsv"
    path.write_text(panel.example_tsv(rows))

    def replay():
        return panel.execute(*args, verify=True, report=[], summarize_from=path)

    assert replay()["native_seconds"] == 2
    for key, value in (("taxon_id", "NCBITaxon:9606"), ("evidence_class", "ISA"),
                       ("missing_lead_ids", ""), ("additional_sequences", 1)):
        path.write_text(panel.example_tsv([{**rows[0], key: value}]))
        with pytest.raises(ValueError, match="differs from reconstruction"):
            replay()
    path.write_text(panel.example_tsv(rows))
    with gzip.open(directory / "discovery.jsonl.gz", "wb") as stream:
        stream.write(b'{"run_id":"stale"}\n')
    with pytest.raises(ValueError, match="unexpected additional rows"):
        replay()
    with gzip.open(directory / "discovery.jsonl.gz", "wb"):
        pass
    (directory / "search.json").write_bytes(panel.json_bytes(dict(search, finished_at="2026-12-20T01:00:07+00:00")))
    with pytest.raises(ValueError, match="differs from reconstruction"):
        replay()


def test_no_description_or_lineage_filter_but_keep_sequence_and_fragment_checks():
    for entry in (ENTRY, ENTRY.replace(b"Eukaryota; Fungi", b"Bacteria")):
        assert not select.leads([entry], set(), "plant")
        assert not select.leads([entry], set(), "structure")
        result = select.leads([entry], set(), "all-taxa")
        assert result == {"UniProtKB:Q12345": ({b"PF28355"}, "559292", "2", 4, panel.sha(b"AAAA"))}
    assert not select.leads([ENTRY], {b"PF00001"}, "all-taxa")
    for flag in (b"Fragment", b"Fragments"):
        fragment = ENTRY.replace(b"Example;", b"Example; Flags: " + flag + b";")
        assert not select.leads([fragment], set(), "all-taxa")
    with pytest.raises(ValueError, match="invalid Swiss-Prot"):
        select.leads([ENTRY.replace(b"Reviewed;", b"Unreviewed;")], set(), "all-taxa")


def test_census_counts_each_empty_record_once_and_deduplicates_leads():
    empty = {k: {"names": ["Exact"]} for k in "abcdef"}
    empty["PF30846"] = {"names": ["Exact"]}
    matches = {k: ["p1", "p1"] for k in empty if k != "b"}
    matches["f"] += ["p2"]
    profiles = {k: (k + ".1", "digest", "Exact") for k in matches if k != "c"}
    profiles["d"] = ("d.1", "digest", "Other")
    result = census.classify(empty, {"a"}, matches, profiles)
    assert result["counts"] == dict(empty=7, supported=1, no_verified_lead=1, no_archive_member=1,
                                    name_disagrees=1, source_hold=1, eligible=2, eligible_pairs=3,
                                    multiple_leads=1)
    assert result["candidates"]["f"]["proteins"] == ["p1", "p2"]
    assert result["excluded"]["PF30846"] == "source_hold"


def test_builder_requires_the_frozen_census_and_distinct_leads(tmp_path, monkeypatch):
    path = tmp_path / "leads.json"
    raw = json.dumps({"candidates": {"PF28355": {"proteins": ["p1", "p1"]}}}).encode()
    path.write_bytes(raw)
    monkeypatch.setattr(sys, "argv", ["build", "--cohort", "all-taxa", str(path), "archive", "PF28355"])
    with pytest.raises(ValueError, match="frozen cross-release"):
        build.main()
    monkeypatch.setattr(build, "ALL_TAXA_SHA256", panel.sha(raw))
    with pytest.raises(ValueError, match="multiple distinct"):
        build.main()


def test_catalogue_is_disjoint_and_has_multiple_leads_per_model():
    raw = (ROOT / inputs.ALL_TAXA_CATALOGUE).read_bytes()
    prior = inputs.ORIGINAL_MODELS.union(inputs.PLANT_MODELS, inputs.STRUCTURE_MODELS)
    assert inputs._catalogue(raw, inputs.ALL_TAXA_CATALOGUE_SHA256, prior) == inputs.ALL_TAXA_MODELS
    assert len(inputs.ALL_TAXA_MODELS) == 100
    assert sum(r["category"] == "family" for r in inputs.ALL_TAXA_MODELS.values()) == 25
    for acc, row in inputs.ALL_TAXA_MODELS.items():
        assert acc.split(".")[0] not in census.HELD
        assert len(set(row["lead_ids"])) >= 2
        assert (acc in inputs.FAMILY_MODELS) == (row["category"] == "family")
        assert inputs.PILOT_MODELS[acc] == (row["slug"], row["model_sha256"])


@pytest.mark.parametrize("revision", [census.BASE, panel.REVISION])
def test_empty_trait_bytes_at_selection_and_measurement(revision):
    if subprocess.run(["git", "--no-replace-objects", "cat-file", "-e", revision],
                      cwd=ROOT, capture_output=True).returncode:
        pytest.skip(f"Fetch the historical panel head to check {revision}")
    keys = {k.split(".")[0] for k in inputs.ALL_TAXA_MODELS}
    records = dict(select.traits(keys, revision))
    assert records.keys() == keys
    for acc, row in inputs.ALL_TAXA_MODELS.items():
        rec = records[acc.split(".")[0]]
        assert rec["sha256"] == row["trait_sha256"]
        assert rec["path"] == f"data/traits/sequence/{row['category']}/pfam/{row['slug']}.yaml"


@pytest.mark.parametrize("other", ["PF28667.1", "PF22773.2", "PF06596.17"])
def test_mixed_cohorts_and_wrong_census_pin_fail_before_search(tmp_path, other):
    models = [({"model_accession": CONTROL}, b"")]
    assert panel.catalogue_pins(models) == {"all_taxa_catalogue_sha256": inputs.ALL_TAXA_CATALOGUE_SHA256}
    with pytest.raises(ValueError, match="separately"):
        panel.catalogue_pins(models + [({"model_accession": other}, b"")])
    with pytest.raises(ValueError, match="catalogue pins"):
        panel.execute(tmp_path, None, models, {}, {}, {}, None, verify=True)


def test_independent_example_check_rejects_wrong_line_or_identity():
    pid = inputs.ALL_TAXA_MODELS[CONTROL]["lead_ids"][0]
    fields = f"{pid} - 300 MDM34_C {CONTROL} 46 - - - - - - - 91.7 - 1 46 234 279"
    row = dict(protein_id=pid, sequence_length="300", model_name="MDM34_C", model_accession=CONTROL,
               model_length="46", domain_score_bits="91.7", hmm_from="1", hmm_to="46", alignment_from="234",
               alignment_to="279", trait_id="Pfam:PF28355", sequence_version="1", sequence_sha256="a" * 64,
               uniprot_release="2026_04", occurrence_id="test-id")
    occurrence = dict(row, intervals=[{"start": 234, "end": 279}])
    evidence = dict(line=1, occurrence_id="test-id")
    report.check_example(row, occurrence, evidence, [fields])
    with pytest.raises(ValueError, match="native alignment"):
        report.check_example(row, occurrence, evidence, [fields.replace("91.7", "81.7")])
    with pytest.raises(ValueError, match="line number"):
        report.check_example(row, occurrence, dict(evidence, line=0), [fields])
    with pytest.raises(ValueError, match="measured lead"):
        report.check_example(row, occurrence, dict(evidence, occurrence_id="other"), [fields])


def test_direct_single_summary_requires_the_observed_nonfragment_taxon(tmp_path):
    leads = inputs.ALL_TAXA_MODELS[CONTROL]["lead_ids"]
    pid = leads[0]
    rep = dict(protein_id=pid, representative_id=pid, taxon_id="NCBITaxon:559292", fragment="0",
               database="sp", sequence_version="1", source_files=panel.SWISS)
    raw = f"{pid} - 300 MDM34_C {CONTROL} 46 - - - - - - - 91.7 - 1 46 234 279\n".encode()
    (tmp_path / CONTROL).mkdir()
    (tmp_path / CONTROL / "hits.domtblout").write_bytes(raw)
    stats = dict(lead_pairs=len(leads), recovered_pairs=1, isa_pairs=1, isa_occurrences=1, discovery_alignments=0)
    summary = dict(models={CONTROL: stats}, run_id="all-taxa-panel:test", distinct_hit_sequences=1,
                   traits_gained_over_swiss=[])
    row = dict(stats, protein_id=pid, taxon_id=rep["taxon_id"], sequence_length=300, model_name="MDM34_C",
               model_accession=CONTROL, model_length=46, domain_score_bits="91.7", hmm_from=1, hmm_to=46,
               alignment_from=234, alignment_to=279, trait_id="Pfam:PF28355", sequence_version=1,
               sequence_sha256="a" * 64, uniprot_release="2026_04", occurrence_id="test-id", evidence_class="ISA")
    search = dict(started_at="2026-12-20T01:00:00+00:00", finished_at="2026-12-20T01:00:02+00:00",
                  domtblout_sha256=panel.sha(raw), hit_count=1)
    occurrence = dict(row, intervals=[{"start": 234, "end": 279}])
    evidence = dict(line=1, occurrence_id="test-id", run_id=summary["run_id"], raw_sha256=panel.sha(raw))
    tables = dict(occurrences=[occurrence], evidence=[evidence], discovery=[])
    args = tmp_path, summary, {CONTROL: (search, tables)}
    assert report.summarize(*args, [row], records={pid: [rep]})["examples"] == 1
    with pytest.raises(ValueError, match="example taxon"):
        report.summarize(*args, [dict(row, taxon_id="NCBITaxon:9606")], records={pid: [rep]})
    for bad in ([], [rep, rep], [dict(rep, fragment="1")], [dict(rep, database="tr")]):
        with pytest.raises(ValueError, match="unique nonfragment"):
            report.summarize(*args, [row], records={pid: bad})


def test_verified_table_covers_each_selected_model_once():
    path = ROOT / "data/methods/all-taxa-pfam-examples.tsv"
    assert panel.sha(path.read_bytes()) == "b4ca6d8a4c7a40e0319ecb8764a25ae5bfa58ef2ad0651be42fa2dc4744a8458"
    with path.open(encoding="ascii", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    assert [row["model_accession"] for row in rows] == sorted(inputs.ALL_TAXA_MODELS)
    assert len({r["protein_id"] for r in rows}) == 99
    assert len({r["taxon_id"] for r in rows}) == 75
    assert len({r["occurrence_id"] for r in rows}) == 100
    assert len({p for m in inputs.ALL_TAXA_MODELS.values() for p in m["lead_ids"]}) == 1708
    for key, total in dict(lead_pairs=1960, recovered_pairs=1960, isa_pairs=2066,
                           isa_occurrences=2125, discovery_alignments=713).items():
        assert sum(int(row[key]) for row in rows) == total
    for row in rows:
        acc = row["model_accession"]
        leads = inputs.ALL_TAXA_MODELS[acc]["lead_ids"]
        assert row["trait_id"] == "Pfam:" + acc.split(".")[0]
        assert row["missing_lead_ids"] == ""
        assert int(row["lead_pairs"]) == int(row["recovered_pairs"]) == len(leads) >= 4
        assert len(leads) <= int(row["isa_pairs"]) <= int(row["isa_occurrences"])
        assert row["protein_id"] in leads
        assert row["evidence_class"] == "ISA" and row["uniprot_release"] == "2026_04"
        assert panel.TAXON_RE.fullmatch(row["taxon_id"]) and int(row["sequence_version"]) > 0
        assert inputs.SHA256_RE.fullmatch(row["sequence_sha256"])
        assert row["occurrence_id"].startswith("ptm-isa:")
        assert 1 <= int(row["alignment_from"]) <= int(row["alignment_to"]) <= int(row["sequence_length"])
        assert 1 <= int(row["hmm_from"]) <= int(row["hmm_to"]) <= int(row["model_length"])
    control, = (r for r in rows if r["model_accession"] == CONTROL)
    assert (control["alignment_from"], control["alignment_to"], control["domain_score_bits"]) == (
        "234", "279", "91.7",
    )
