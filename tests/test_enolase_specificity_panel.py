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
   --- full sequence ---   --- best 1 domain ---    -#dom-
    E-value  score  bias    E-value  score  bias    exp  N  Sequence Description
    ------- ------ -----    ------- ------ -----   ---- --  -------- -----------
   [No hits detected that satisfy reporting thresholds]

Domain annotation for each sequence:
   [No targets detected that satisfy reporting thresholds]

Internal pipeline statistics summary:
-------------------------------------
Query model(s):                            1  (6 nodes)
Target sequences:                          1  (20 residues searched)
Domain search space  (domZ):               0  [number of targets reported over threshold]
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
NO_HITS = "[No hits detected that satisfy reporting thresholds]"
NO_TARGETS = "[No targets detected that satisfy reporting thresholds]"
SCORED = f"1e-08 43.2 0.0 2e-06 22.0 0.0 1.1 1 {NEGATIVE}"
ANNOTATION = "1 ! 22.0 0.0 1e-06 2e-06 1 6 [] 2 7 .. 1 8 [. 0.97"
HIT_ROW = (
    f"{NEGATIVE} - 20 Enolase_N {ACCESSION} 6 1e-08 43.2 0.0 1 1 1e-06 2e-06 "
    "22.0 0.0 1 6 2 7 1 8 0.97 -"
)
HIT_MAIN = (
    EMPTY_MAIN.replace(NO_HITS, SCORED)
    .replace("   " + NO_TARGETS, f">> {NEGATIVE}\n   {ANNOTATION}")
    .replace("(domZ):               0", "(domZ):               1")
)
HIT_TABLE = EMPTY_TABLE.replace("\n#\n", f"\n{HIT_ROW}\n#\n")


def validate(
    main_text=EMPTY_MAIN, table_text=EMPTY_TABLE, *, sequence_cutoff="40", domain_cutoff="20"
):
    return panel.validate_search_output(
        main_text,
        table_text,
        model=panel.MODELS[ACCESSION],
        model_name="Enolase_N",
        model_length=6,
        sequence_cutoff=sequence_cutoff,
        domain_cutoff=domain_cutoff,
        targets={NEGATIVE: {"sequence_length": 20}},
        executable=EXECUTABLE,
        cwd=CWD,
        version_label=VERSION,
    )


def test_completed_scan_with_no_domains_is_valid():
    assert list(validate()) == []


def test_reported_sequence_with_one_domain():
    (hit,) = validate(HIT_MAIN, HIT_TABLE)
    assert (hit.alignment_from, hit.alignment_to, hit.domain_score) == (2, 7, "22.0")


@pytest.mark.parametrize("best", ["1e-06 22.0 0.0", "2e-06 21.9 0.0", "2e-06 22.0 0.1"])
def test_single_reported_domain_must_match_its_best_domain_summary(best):
    altered = SCORED.replace("2e-06 22.0 0.0", best)
    with pytest.raises(ValueError, match="best-domain measurements disagree"):
        validate(HIT_MAIN.replace(SCORED, altered), HIT_TABLE)


def test_two_reported_domains_have_independent_alignment_and_envelope_coordinates():
    main = HIT_MAIN.replace("1.1 1 ", "1.1 2 ").replace(
        ANNOTATION, ANNOTATION + "\n   2 ! 20.1 0.0 2e-06 3e-06 1 6 [] 11 16 .. 10 17 .. 0.96"
    )
    table = HIT_TABLE.replace(
        HIT_ROW,
        HIT_ROW.replace("1 1 1e-06", "1 2 1e-06")
        + "\n"
        + f"{NEGATIVE} - 20 Enolase_N {ACCESSION} 6 1e-08 43.2 0.0 "
        + "2 2 2e-06 3e-06 20.1 0.0 1 6 11 16 10 17 0.96 -",
    )
    hits = validate(main, table)
    assert [(row.domain_number, row.alignment_from, row.envelope_from) for row in hits] == [
        (1, 2, 1),
        (2, 11, 10),
    ]


def test_reported_sequence_with_no_individual_domain():
    no_domain = (
        "[No individual domains that satisfy reporting thresholds (although complete target did)]"
    )
    main = HIT_MAIN.replace(f"1.1 1 {NEGATIVE}", f"1.1 0 {NEGATIVE}").replace(ANNOTATION, no_domain)
    assert list(validate(main, EMPTY_TABLE, domain_cutoff="25")) == []
    with pytest.raises(ValueError, match="sequence score below curated cutoff"):
        validate(main, EMPTY_TABLE, sequence_cutoff="43.26", domain_cutoff="25")


def test_curated_cutoffs_allow_rounded_display_scores():
    assert len(validate(HIT_MAIN, HIT_TABLE, sequence_cutoff="43.24", domain_cutoff="22.04")) == 1
    with pytest.raises(ValueError, match="sequence score below curated cutoff"):
        validate(HIT_MAIN, HIT_TABLE, sequence_cutoff="43.26")
    with pytest.raises(ValueError, match="domain 1 score below curated cutoff"):
        validate(HIT_MAIN, HIT_TABLE, domain_cutoff="22.06")


@pytest.mark.parametrize(
    ("column", "replacement"),
    [
        (7, "39.2"),
        (9, "2"),
        (10, "2"),
        (11, "9e-06"),
        (12, "3e-06"),
        (13, "19.8"),
        (15, "2"),
        (16, "5"),
        (17, "3"),
        (18, "6"),
        (19, "2"),
        (20, "9"),
    ],
    ids=[
        "sequence-score",
        "ordinal",
        "count",
        "conditional-evalue",
        "independent-evalue",
        "domain-score",
        "hmm-start",
        "hmm-end",
        "alignment-start",
        "alignment-end",
        "envelope-start",
        "envelope-end",
    ],
)
def test_changed_native_domain_field_is_rejected(column, replacement):
    fields = HIT_ROW.split()
    fields[column] = replacement
    with pytest.raises(ValueError):
        validate(HIT_MAIN, HIT_TABLE.replace(HIT_ROW, " ".join(fields)))


@pytest.mark.parametrize(
    ("main", "table"),
    [
        (HIT_MAIN.replace(f">> {NEGATIVE}\n   {ANNOTATION}", NO_TARGETS), EMPTY_TABLE),
        (HIT_MAIN.replace(SCORED, NO_HITS), HIT_TABLE),
        (HIT_MAIN.replace(ANNOTATION, NO_TARGETS), HIT_TABLE),
        (HIT_MAIN.replace("1.1 1 ", "1.1 2 "), HIT_TABLE),
        (HIT_MAIN.replace(ANNOTATION, ANNOTATION + "\n   " + ANNOTATION), HIT_TABLE),
        (HIT_MAIN.replace(ANNOTATION, ""), HIT_TABLE),
        (HIT_MAIN.replace(ANNOTATION, ANNOTATION + "\n" + NO_TARGETS), HIT_TABLE),
        (HIT_MAIN.replace(SCORED, SCORED + "\n" + NO_HITS), HIT_TABLE),
        (HIT_MAIN.replace("1 ! 22.0", "1 ? 22.0"), HIT_TABLE),
        (HIT_MAIN.replace(SCORED, "------ inclusion threshold ------\n" + SCORED), HIT_TABLE),
    ],
    ids=[
        "lost-domain-block",
        "lost-score-row",
        "no-target-marker-within-target",
        "summary-domain-count",
        "duplicate-annotation",
        "missing-annotation",
        "mixed-domain-report",
        "mixed-score-report",
        "reported-but-not-included-domain",
        "distinct-inclusion-threshold",
    ],
)
def test_contradictory_native_reports_rejected(main, table):
    with pytest.raises(ValueError):
        validate(main, table)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("1  (20 residues searched)", "0  (0 residues searched)"),
        ("1  (20 residues searched)", "1  (19 residues searched)"),
        ("1  (6 nodes)", "0  (0 nodes)"),
        ("(domZ):               0", "(domZ):               1"),
        (NO_HITS, ""),
        (NO_TARGETS, ""),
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
    digest = hashlib.sha256(b"ACDEFGHIKLMNPQRSTVWY").hexdigest()
    pin = f"2026_03\t1\t{digest}"
    path.write_text(
        "protein_id\texpected\tlabel\trationale\tuniprot_release\tsequence_version\tsequence_sha256\n"
        f"{POSITIVE}\tpositive\tAlpha-enolase\tEnolase family control\t{pin}\n"
        f"{NEGATIVE}\tnegative\tPhosphoglycerate kinase\tDifferent glycolytic family\t{pin}\n"
    )
    return path


def test_subset_selects_exact_protein_id(manifest):
    controls = panel.read_controls(manifest, [NEGATIVE])
    assert list(controls) == [NEGATIVE]
    assert controls[NEGATIVE]["expected"] == "negative"
    with pytest.raises(ValueError):
        panel.read_controls(manifest, ["UniProtKB:P00000"])


def test_duplicate_or_conflicting_expectation_is_rejected(manifest):
    positive_row = manifest.read_text().splitlines()[1]
    with manifest.open("a") as stream:
        stream.write(positive_row.replace("\tpositive\t", "\tnegative\t") + "\n")
    with pytest.raises(ValueError, match="duplicate control"):
        panel.read_controls(manifest, [])


@pytest.mark.parametrize(
    ("field", "invalid"),
    [("uniprot_release", "2026.03"), ("sequence_version", "0"), ("sequence_sha256", "broken")],
)
def test_malformed_control_pin_is_rejected(manifest, field, invalid):
    header, positive, negative = manifest.read_text().splitlines()
    cells = positive.split("\t")
    cells[header.split("\t").index(field)] = invalid
    manifest.write_text("\n".join((header, "\t".join(cells), negative)) + "\n")
    with pytest.raises(ValueError, match=field):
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


@pytest.fixture
def registry_row():
    sequence = "ACDEFGHIKLMNPQRSTVWY"
    return {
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


def test_projection_binds_registry_row_and_validates_sequence(tmp_path, manifest, registry_row):
    registry = tmp_path / "registry.jsonl"
    registry.write_text(canonical_json(registry_row) + "\n")
    selected = panel.read_controls(manifest, [NEGATIVE])
    targets, metadata = panel.project_targets(registry, selected)
    expected_hash = hashlib.sha256(registry.read_bytes()).hexdigest()
    assert metadata == {"sha256": expected_hash, "rows": 1}
    assert targets[NEGATIVE]["registry_line_sha256"] == expected_hash
    registry_row["sequence"] = registry_row["sequence"][::-1]
    registry.write_text(canonical_json(registry_row) + "\n")
    with pytest.raises(ValueError, match="invalid registry line"):
        panel.project_targets(registry, selected)


@pytest.mark.parametrize(
    "changed",
    ["uniprot_release", "sequence_version", "missing_sequence_version", "sequence_sha256"],
)
def test_projection_rejects_valid_registry_row_with_changed_pin(
    tmp_path, manifest, registry_row, changed
):
    if changed == "sequence_sha256":
        registry_row["sequence"] = registry_row["sequence"][::-1]
        registry_row["sequence_sha256"] = hashlib.sha256(
            registry_row["sequence"].encode()
        ).hexdigest()
    elif changed == "uniprot_release":
        registry_row[changed] = "2026_04"
    elif changed == "missing_sequence_version":
        del registry_row["sequence_version"]
    else:
        registry_row[changed] = 2
    registry = tmp_path / "registry.jsonl"
    registry.write_text(canonical_json(registry_row) + "\n")
    controls = panel.read_controls(manifest, [NEGATIVE])
    field = changed.removeprefix("missing_")
    with pytest.raises(ValueError, match=f"registry {field} does not match control pin"):
        panel.project_targets(registry, controls)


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
