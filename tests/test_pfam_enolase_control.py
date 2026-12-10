"""Regression checks for the Pfam 38.2 two-domain human ENO1 control."""

import gzip
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from adhoc import run_pfam_enolase_control as control  # noqa: E402
from validate_sfld_hmmsearch_receipt import canonical_json  # noqa: E402


def table_row(accession, start, end):
    return (
        f"{control.PROTEIN} - 20 Enolase {accession} 6 2e-3 20.1 0.1 1 1 1e-3 2e-3 "
        f"18.3 0.1 1 6 {start} {end} {start} {end} 0.98 -\n"
    )


N_TERM = table_row("PF03952.22", 1, 6)
C_TERM = table_row("PF00113.29", 13, 18)
OTHER = table_row("PF00001.1", 7, 12)
MAIN = (
    "".join(
        f"Query: test [M=6]\nAccession: {acc}\n//\n"
        for acc in ("PF03952.22", "PF00113.29", "PF00001.1")
    )
    + "[ok]\n"
)
FOOTER = (
    "#\n# Program:         hmmsearch\n"
    "# Version:         3.4 (Aug 2023)\n"
    "# Pipeline mode:   SEARCH\n"
    "# Query file:      -\n"
    "# Target file:     target.fasta\n"
    "# Option settings: {executable} --domtblout hits.domtblout --noali --cut_ga "
    "--seed 42 --cpu 0 - target.fasta \n"
    "# Current dir:     {cwd}\n"
    "# Date:            Tue Dec  8 21:32:00 2026\n"
    "# [ok]\n"
)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    models = gzip.compress(b"fixture HMM stream\n")
    archive = tmp_path / "models.gz"
    archive.write_bytes(models)
    monkeypatch.setattr(control, "PFAM_BYTES", len(models))
    monkeypatch.setattr(control, "PFAM_SHA256", hashlib.sha256(models).hexdigest())
    monkeypatch.setattr(
        control,
        "PFAM_ACCESSIONS_SHA256",
        hashlib.sha256(b"PF00001.1\nPF00113.29\nPF03952.22\n").hexdigest(),
    )
    monkeypatch.setattr(control, "PFAM_MD5", hashlib.md5(models, usedforsecurity=False).hexdigest())
    seq = "ACDEFGHIKLMNPQRSTVWY"
    sha = hashlib.sha256(seq.encode("ascii")).hexdigest()
    monkeypatch.setattr(control, "SEQUENCE_SHA256", sha)
    registry = tmp_path / "registry.jsonl"
    reference = {
        "protein_id": control.PROTEIN,
        "protein_label": "Test alpha-enolase",
        "reviewed": True,
        "taxon_id": "NCBITaxon:9606",
        "taxon_label": "Homo sapiens",
        "sequence": seq,
        "sequence_length": len(seq),
        "sequence_sha256": sha,
        "sequence_version": 2,
        "uniprot_release": "2026_03",
    }
    registry.write_text(canonical_json(reference) + "\n")
    traits = tmp_path / "traits"
    for accession, relative in control.DOMAIN_RECORDS.items():
        path = traits / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"identifier: Pfam:{accession.split('.')[0]}\ntrait_category: SEQ_DOMAIN\n")

    executable = tmp_path / "fixture-search"
    executable.write_text(
        f"#!{sys.executable}\n"
        "import pathlib, sys\n"
        "if sys.argv[1:] == ['-h']:\n"
        "    print('# hmmsearch :: search profile(s) against a sequence database')\n"
        "    print('# HMMER 3.4 (Aug 2023); http://hmmer.org/')\n"
        "    sys.exit(0)\n"
        "assert sys.stdin.buffer.read() == b'fixture HMM stream\\n'\n"
        "assert sys.argv[1:3] == ['--cut_ga', '--cpu']\n"
        "assert sys.argv[-2:] == ['-', 'target.fasta']\n"
        "assert pathlib.Path('target.fasta').read_text().startswith('>UniProtKB:P06733\\n')\n"
        f"footer = {FOOTER!r}.format(executable=sys.argv[0], cwd=pathlib.Path.cwd())\n"
        f"pathlib.Path('hits.domtblout').write_text({(N_TERM + C_TERM + OTHER)!r} + footer)\n"
        f"sys.stdout.write({MAIN!r})\n"
    )
    executable.chmod(0o700)
    return dict(
        archive=archive,
        executable=executable,
        registry=registry,
        traits=traits,
        output_dir=tmp_path / "result",
    )


def test_stream_and_publish_two_domains(inputs):
    summary = control.run_control(**inputs)
    out = inputs["output_dir"]
    assert json.loads((out / "summary.json").read_text()) == summary
    assert summary["archive_sha256"] == hashlib.sha256(inputs["archive"].read_bytes()).hexdigest()
    assert (
        summary["domtblout_sha256"]
        == hashlib.sha256((out / "hits.domtblout").read_bytes()).hexdigest()
    )
    assert (
        summary["parent_registry_sha256"]
        == hashlib.sha256(inputs["registry"].read_bytes()).hexdigest()
    )
    assert [row["trait_id"] for row in summary["matches"]] == ["Pfam:PF03952", "Pfam:PF00113"]
    assert [row["alignment_from"] for row in summary["matches"]] == [1, 13]
    assert summary["control_accessions"] == list(control.DOMAIN_RECORDS)
    assert [row["query_accession"] for row in summary["additional_domains"]] == ["PF00001.1"]
    assert (out / "hmmsearch.stdout").read_bytes() == MAIN.encode("ascii")
    assert summary["main_output_sha256"] == hashlib.sha256(MAIN.encode("ascii")).hexdigest()
    assert summary["searched_profile_count"] == 3
    assert summary["uniprot_release"] == "2026_03"
    assert summary["sequence_version"] == 2
    assert summary["grounding_eligible"] is False
    with pytest.raises(FileExistsError):
        control.run_control(**inputs)


def test_rejects_wrong_archive_of_correct_size(inputs):
    archive = inputs["archive"]
    archive.write_bytes(b"X" * archive.stat().st_size)
    with pytest.raises(ValueError, match="archive digest"):
        control.run_control(**inputs)
    assert not inputs["output_dir"].exists()


@pytest.mark.parametrize(
    ("field", "value"), [("uniprot_release", "2026_04"), ("sequence_version", 3)]
)
def test_rejects_sequence_identical_registry_substitution(inputs, field, value):
    registry = inputs["registry"]
    row = json.loads(registry.read_bytes())
    row[field] = value
    registry.write_text(canonical_json(row) + "\n")
    with pytest.raises(ValueError, match="reviewed human ENO1"):
        control.run_control(**inputs)
    assert not inputs["output_dir"].exists()


def test_valid_publisher_md5_still_requires_pinned_sha256(inputs, monkeypatch):
    monkeypatch.setattr(control, "PFAM_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="archive digest"):
        control.run_control(**inputs)
    assert not inputs["output_dir"].exists()


def test_complete_matches_without_footer_do_not_publish(inputs):
    executable = inputs["executable"]
    executable.write_text(executable.read_text().replace(" + footer)", ")"))
    with pytest.raises(ValueError, match="complete HMMER search footer"):
        control.run_control(**inputs)
    assert not inputs["output_dir"].exists()


@pytest.mark.parametrize(
    ("new", "error"),
    [
        (MAIN.removesuffix("[ok]\n"), "incomplete Pfam main report"),
        (MAIN.replace("PF00001.1", "PF00002.1"), "differs from the released Pfam profiles"),
    ],
)
def test_intact_domain_table_requires_completed_native_queries(inputs, new, error):
    executable = inputs["executable"]
    executable.write_text(executable.read_text().replace(repr(MAIN), repr(new)))
    with pytest.raises(ValueError, match=error):
        control.run_control(**inputs)
    assert not inputs["output_dir"].exists()


@pytest.mark.parametrize(
    "old,new",
    [
        ("hmmsearch\n", "hmmscan\n"),
        ("3.4 (Aug 2023)", "3.3 (Nov 2019)"),
        ("SEARCH", "SCAN"),
        ("Query file:      -", "Query file:      model.hmm"),
        ("Target file:     target.fasta", "Target file:     other.fasta"),
        ("--seed 42", "--seed 7"),
        ("--cut_ga ", ""),
        ("\n# Option settings:", "\n# Option settings: other\n# Option settings:"),
        ("# Current dir:     /work", "# Current dir:     /other"),
        ("# [ok]\n", ""),
        ("# [ok]\n", "# [ok]\nadditional data\n"),
    ],
)
def test_rejects_inconsistent_domain_footer(old, new):
    table = (N_TERM + C_TERM + FOOTER.format(executable="/bin/hmmsearch", cwd="/work")).replace(
        old, new
    )
    with pytest.raises((RuntimeError, ValueError)):
        control.require_search_footer(table, "/bin/hmmsearch", "/work", "3.4 (Aug 2023)")


@pytest.mark.parametrize(
    ("table", "error"),
    [
        (N_TERM, "expected Pfam domain missing"),
        (N_TERM + N_TERM + C_TERM, "multiple domains"),
        (N_TERM + C_TERM + OTHER, "query absent from native main report"),
        (N_TERM.replace("0.1 1 1 1e-3", "0.1 2 2 1e-3") + C_TERM, "domain 1 of 1"),
        (N_TERM + C_TERM.replace("0.1 1 1 1e-3", "0.1 1 2 1e-3"), "domain 1 of 1"),
        (N_TERM.replace("P06733", "P00000") + C_TERM, "unexpected target"),
        (table_row("PF03952.22", 12, 17) + C_TERM, "sequence order"),
    ],
)
def test_rejects_incomplete_or_ambiguous_control(inputs, table, error):
    with pytest.raises(ValueError, match=error):
        control.domain_inventory(table, 20, inputs["traits"], set(control.DOMAIN_RECORDS))
