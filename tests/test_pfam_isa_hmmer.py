"""Native Pfam ISA execution and offline replay on an explicit synthetic HMMER transcript."""

import hashlib
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pfam_isa_hmmer as adapter  # noqa: E402
import pfam_isa_inputs as inputs  # noqa: E402
from test_enolase_specificity_panel import (  # reuse the control's synthetic transcript
    ACCESSION, CWD, EMPTY_MAIN, EMPTY_TABLE, EXECUTABLE, HIT_MAIN, HIT_TABLE, NEGATIVE,
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def search_fixture(tmp_path, monkeypatch, *, hit=True, returncode=0, mutate=lambda main: main):
    generation = tmp_path / "stage"
    generation.mkdir()
    fasta = f">{NEGATIVE}\n{'A' * 20}\n".encode("ascii")
    (generation / "targets.fasta").write_bytes(fasta)
    targets = {NEGATIVE: {"sequence_length": 20, "sequence": "A" * 20}}
    # Only tests may substitute synthetic model bytes for an allowlisted archive member.
    profile = f"HMMER3/f\nACC  {ACCESSION}\nNAME  Enolase_N\nALPH  amino\nLENG  6\nGA  40 20;\n//\n".encode()
    monkeypatch.setitem(inputs.PILOT_MODELS, ACCESSION, ("synthetic-control", sha(profile)))
    main = HIT_MAIN if hit else EMPTY_MAIN
    table = HIT_TABLE if hit else EMPTY_TABLE
    filters = "".join(f"Passed {name} filter: 0 (0)\n" for name in ("MSV", "bias", "Vit", "Fwd"))
    main = main.replace("Domain search space", filters + "Initial search space (Z): 1  [actual number of targets]\nDomain search space")
    main = mutate(main.replace("//\n[ok]", "# CPU time: synthetic fixture\n# Mc/sec: 1.00\n//\n[ok]"))
    binary = tmp_path / "synthetic-hmmsearch"
    binary.write_text(
        f"#!{sys.executable}\n"
        "from pathlib import Path\nimport sys\n"
        f"table = {table!r}.replace({str(CWD)!r}, str(Path.cwd())).replace({str(EXECUTABLE)!r}, sys.argv[0])\n"
        "Path('hits.domtblout').write_text(table)\n"
        f"sys.stdout.write({main!r})\nsys.exit({returncode})\n"
    )
    binary.chmod(0o700)
    return dict(raw_dir=generation / ACCESSION, executable=binary, executable_sha256=sha(binary.read_bytes()),
                accession=ACCESSION,
                profile=profile, targets=targets, fasta_sha256=sha(fasta))


def replay(args, receipt):
    return adapter.replay_search(**{k: args[k] for k in ("raw_dir", "accession", "targets", "fasta_sha256")},
                                 receipt=receipt)


@pytest.mark.parametrize("hit", [True, False])
def test_execution_and_replay_after_move(tmp_path, monkeypatch, hit):
    args = search_fixture(tmp_path, monkeypatch, hit=hit)
    rows, receipt = adapter.run_search(**args)
    assert receipt["executable_sha256"] == sha(args["executable"].read_bytes())
    assert receipt["target_count"] == receipt["search_space_z"] == 1
    assert receipt["target_residues"] == 20
    assert receipt["domain_search_space_domz"] == receipt["hit_count"] == int(hit)
    assert receipt["no_hit_count"] == int(not hit)
    if hit:
        row, = rows
        assert (row.alignment_from, row.alignment_to) == (2, 7)
        assert (row.envelope_from, row.envelope_to) == (1, 8)
        assert (row.hmm_from, row.hmm_to) == (1, 6)
        assert (row.conditional_evalue, row.independent_evalue) == ("1e-06", "2e-06")
        line = (args["raw_dir"] / "hits.domtblout").read_text().splitlines()[row.line_number - 1]
        assert line == row.raw_line
    else:
        assert not rows
    assert {p.name for p in args["raw_dir"].iterdir()} == {"model.hmm", "main.out", "stderr.log", "hits.domtblout"}
    shutil.move(args["raw_dir"].parent, tmp_path / "published")
    args["raw_dir"] = tmp_path / "published" / ACCESSION
    args["executable"].unlink()
    assert replay(args, receipt) == rows


@pytest.mark.parametrize(("field", "value"), [("target_count", True), ("hit_count", 0),
                                             ("executable_sha256", "a" * 64), ("sequence_cutoff_bits", "0")])
def test_native_replay_rejects_changed_measurement(tmp_path, monkeypatch, field, value):
    args = search_fixture(tmp_path, monkeypatch)
    _, receipt = adapter.run_search(**args)
    receipt[field] = value
    with pytest.raises(ValueError, match="differs"):
        replay(args, receipt)


@pytest.mark.parametrize("file", ["model.hmm", "hits.domtblout", "main.out", "stderr.log"])
def test_native_replay_hashes_all_files(tmp_path, monkeypatch, file):
    args = search_fixture(tmp_path, monkeypatch)
    _, receipt = adapter.run_search(**args)
    with (args["raw_dir"] / file).open("ab") as stream:
        stream.write(b"tampered\n")
    with pytest.raises(ValueError):
        replay(args, receipt)


def test_no_hit_requires_correct_search_space_and_completed_process(tmp_path, monkeypatch):
    args = search_fixture(tmp_path, monkeypatch, hit=False, mutate=lambda s: s.replace("(Z): 1", "(Z): 2"))
    with pytest.raises(ValueError, match="search space"):
        adapter.run_search(**args)


def test_failed_process_cannot_establish_a_no_hit(tmp_path, monkeypatch):
    args = search_fixture(tmp_path, monkeypatch, hit=False, returncode=1)
    with pytest.raises(subprocess.CalledProcessError):
        adapter.run_search(**args)


def test_no_hit_requires_exact_target_sequence_bytes(tmp_path, monkeypatch):
    args = search_fixture(tmp_path, monkeypatch, hit=False)
    args["targets"][NEGATIVE]["sequence"] = "C" * 20
    with pytest.raises(ValueError, match="verified target"):
        adapter.run_search(**args)
    assert not args["raw_dir"].exists()


def test_changed_executable_rejected_before_creating_partition_or_running(tmp_path, monkeypatch):
    args = search_fixture(tmp_path, monkeypatch)
    with args["executable"].open("ab") as stream:
        stream.write(b"# changed after planning\n")
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: pytest.fail("launched changed executable"))
    with pytest.raises(ValueError, match="planned SHA-256"):
        adapter.run_search(**args)
    assert not args["raw_dir"].exists()
