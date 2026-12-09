"""Regression tests for the release-pinned enolase specificity panel."""

import gzip
import hashlib
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adhoc import run_enolase_specificity_panel as panel  # noqa: E402
from validate_sfld_hmmsearch_receipt import canonical_json, parse_domtblout  # noqa: E402


POSITIVE = "UniProtKB:P06733"
NEGATIVE = "UniProtKB:P00558"
ACCESSION = "PF03952.22"
VERSION = "3.4 (Aug 2023)"
EXECUTABLE = Path("/fixture/bin/hmmsearch")
CWD = Path("/fixture/run/PF03952.22")

# A completed search of a single 20-residue target at the model's GA cutoffs.
EMPTY_MAIN = """# hmmsearch :: search profile(s) against a sequence database
# HMMER 3.4 (Aug 2023); http://hmmer.org/
# query HMM file:                  model.hmm
# target sequence database:        ../targets.fasta
# per-dom hits tabular output:     hits.domtblout
# show alignments in output:       no
# model-specific thresholding:     GA cutoffs
# random number seed set to:       42
# number of worker threads:        0

Query:       Enolase_N  [M=6]
Accession:   PF03952.22
Scores for complete sequences (score includes all domains):
   [No hits detected that satisfy reporting thresholds]

Domain annotation for each sequence:
   [No targets detected that satisfy reporting thresholds]

Internal pipeline statistics summary:
-------------------------------------
Query model(s):                            1  (6 nodes)
Target sequences:                          1  (20 residues searched)
//
[ok]
"""
EMPTY_TABLE = f"""# target name        accession  tlen query name           accession  qlen
#
# Program:         hmmsearch
# Version:         {VERSION}
# Pipeline mode:   SEARCH
# Query file:      model.hmm
# Target file:     ../targets.fasta
# Option settings: {EXECUTABLE} --domtblout hits.domtblout --noali --cut_ga --seed 42 --cpu 0 model.hmm ../targets.fasta
# Current dir:     {CWD}
# Date:            Tue Dec  8 21:32:00 2026
# [ok]
"""


def validate(main_text=EMPTY_MAIN, table_text=EMPTY_TABLE):
    return panel.validate_search_output(
        main_text,
        table_text,
        model=panel.MODELS[ACCESSION],
        model_name="Enolase_N",
        model_length=6,
        targets={NEGATIVE: {"sequence_length": 20}},
        executable=EXECUTABLE,
        cwd=CWD,
        version_label=VERSION,
    )


def test_completed_scan_with_no_domains_is_valid():
    assert list(validate()) == []


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("1  (20 residues searched)", "0  (0 residues searched)"),
        ("1  (20 residues searched)", "1  (19 residues searched)"),
        ("Accession:   PF03952.22", "Accession:   PF03952.21"),
        ("[M=6]", "[M=7]"),
        ("GA cutoffs", "TC cutoffs"),
        ("//\n[ok]", "//"),
        (
            "   [No targets detected that satisfy reporting thresholds]",
            f">> {NEGATIVE}",
        ),
    ],
)
def test_empty_table_cannot_hide_a_failed_or_inconsistent_search(old, new):
    assert old in EMPTY_MAIN
    with pytest.raises(ValueError):
        validate(main_text=EMPTY_MAIN.replace(old, new))


@pytest.mark.parametrize(
    "mutation",
    [
        lambda table: table.replace("# [ok]\n", ""),
        lambda table: table.replace("--cut_ga", "--cut_tc"),
        lambda table: table.replace("3.4 (Aug 2023)", "3.3 (Nov 2019)"),
        lambda table: "malformed domain row\n" + table,
    ],
    ids=["missing-footer", "wrong-cutoff", "wrong-version", "malformed-row"],
)
def test_invalid_domain_output_is_never_scored_as_an_empty_result(mutation):
    with pytest.raises(ValueError):
        validate(table_text=mutation(EMPTY_TABLE))


@pytest.fixture
def manifest(tmp_path):
    path = tmp_path / "controls.tsv"
    path.write_text(
        "protein_id\texpected\tlabel\trationale\n"
        f"{POSITIVE}\tpositive\tAlpha-enolase\tEnolase family control\n"
        f"{NEGATIVE}\tnegative\tPhosphoglycerate kinase\tDifferent glycolytic family\n"
    )
    return path


def test_subset_selects_exact_protein_id(manifest):
    controls = panel.read_controls(manifest, [NEGATIVE])
    assert list(controls) == [NEGATIVE]
    assert controls[NEGATIVE]["expected"] == "negative"
    with pytest.raises(ValueError):
        panel.read_controls(manifest, ["UniProtKB:P00000"])


def test_duplicate_or_conflicting_expectation_is_rejected(manifest):
    with manifest.open("a") as stream:
        stream.write(f"{POSITIVE}\tnegative\tAlpha-enolase\tConflicting control\n")
    with pytest.raises(ValueError):
        panel.read_controls(manifest, [])


@pytest.mark.parametrize(
    ("change", "error"),
    [
        ("same-size-corruption", "source SHA-256"),
        ("old-version", "missing model"),
        ("duplicate", "duplicate model"),
        ("truncated", "incomplete HMM record"),
    ],
)
def test_extraction_checks_pinned_archive_and_unique_versioned_model(
    tmp_path, monkeypatch, change, error
):
    path = tmp_path / "models.hmm.gz"
    model = f"HMMER3/f\nNAME  Enolase_N\nACC   {ACCESSION}\nLENG  6\n//\n".encode()
    sibling = model.replace(b"PF03952.22", b"PF03952.21")

    def install(raw):
        archive = gzip.compress(raw, mtime=0)
        path.write_bytes(archive)
        monkeypatch.setattr(
            panel,
            "SOURCES",
            {
                "Pfam 38.2": (path.name, hashlib.sha256(archive).hexdigest()),
            },
        )

    monkeypatch.setattr(panel, "MODELS", {ACCESSION: panel.MODELS[ACCESSION]})
    install(sibling + model)
    assert panel.extract_models(tmp_path) == {ACCESSION: model}
    if change == "same-size-corruption":
        archive = bytearray(path.read_bytes())
        archive[-1] ^= 1
        path.write_bytes(archive)
    elif change == "old-version":
        install(sibling)
    elif change == "duplicate":
        install(model * 2)
    else:
        install(model[:-3])
    with pytest.raises(ValueError, match=error):
        panel.extract_models(tmp_path)


def test_projection_binds_registry_row_and_validates_sequence(tmp_path, manifest):
    sequence = "ACDEFGHIKLMNPQRSTVWY"
    row = {
        "protein_id": NEGATIVE,
        "protein_label": "Phosphoglycerate kinase",
        "taxon_id": "NCBITaxon:9606",
        "taxon_label": "Homo sapiens",
        "reviewed": True,
        "sequence": sequence,
        "sequence_sha256": hashlib.sha256(sequence.encode()).hexdigest(),
        "sequence_length": len(sequence),
        "sequence_version": 1,
        "uniprot_release": "2026_03",
    }
    registry = tmp_path / "registry.jsonl"
    registry.write_text(canonical_json(row) + "\n")
    selected = panel.read_controls(manifest, [NEGATIVE])
    targets, metadata = panel.project_targets(registry, selected)
    expected_hash = hashlib.sha256(registry.read_bytes()).hexdigest()
    assert metadata == {"sha256": expected_hash, "rows": 1}
    assert targets[NEGATIVE]["registry_line_sha256"] == expected_hash
    row["sequence"] = sequence[::-1]
    registry.write_text(canonical_json(row) + "\n")
    with pytest.raises(ValueError, match="invalid registry line"):
        panel.project_targets(registry, selected)


def test_repeated_unexpected_domains_and_missing_positive_are_preserved(manifest):
    controls = panel.read_controls(manifest, [])
    targets = {protein: {"sequence_length": 20} for protein in controls}
    table = (
        f"{NEGATIVE} - 20 Enolase_N {ACCESSION} 6 1e-8 43.2 0.0 1 2 1e-6 2e-6 "
        "22.0 0.0 1 6 2 7 1 8 0.97 -\n"
        f"{NEGATIVE} - 20 Enolase_N {ACCESSION} 6 1e-8 43.2 0.0 2 2 2e-6 3e-6 "
        "20.1 0.0 1 6 11 16 10 17 0.96 -\n"
    )
    hits = list(parse_domtblout(table).values())
    rows = list(panel.result_rows(panel.MODELS[ACCESSION], targets, controls, hits))
    matched = [row for row in rows if row["protein_id"] == NEGATIVE]
    assert [(r["expected"], r["status"]) for r in matched] == [("negative", "MODEL_MATCH")] * 2
    assert [(r["domain_number"], r["domain_count"]) for r in matched] == [(1, 2), (2, 2)]
    assert [(r["alignment_from"], r["envelope_from"]) for r in matched] == [(2, 1), (11, 10)]
    assert [r["domtblout_line"] for r in matched] == [1, 2]
    (missing,) = [r for r in rows if r["protein_id"] == POSITIVE]
    assert (missing["expected"], missing["status"]) == ("positive", "NO_REPORTED_HIT")
    assert missing["alignment_from"] in ("", None)
