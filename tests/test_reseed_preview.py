"""Forced previews should predict exactly the definition holds reported on apply."""

import gzip
import sys
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import record_io  # noqa: E402
import seed_ecod  # noqa: E402
import seed_pfam  # noqa: E402
import seed_pfam_clans  # noqa: E402
import seed_secondary_structure  # noqa: E402


def test_preview_skips_emission_when_no_definition_can_be_held(tmp_path, monkeypatch):
    existing = tmp_path / "existing.yaml"
    existing.write_text("definition: No source recorded.\n")
    records = [{"path": existing}, {"path": tmp_path / "new.yaml"}]
    monkeypatch.setattr(seed_secondary_structure, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(seed_secondary_structure, "build_records", lambda: records)
    monkeypatch.setattr(seed_secondary_structure, "emit", lambda rec: pytest.fail("unexpected emission"))
    monkeypatch.setattr(sys, "argv", ["seed_secondary_structure", "--force"])
    assert seed_secondary_structure.main() == 0
    assert existing.read_text() == "definition: No source recorded.\n"
    assert not records[1]["path"].exists()


@pytest.mark.parametrize("seeder", [seed_pfam, seed_pfam_clans, seed_ecod])
def test_force_preview_predicts_holds_without_writing(tmp_path, monkeypatch, capsys, seeder):
    output = tmp_path / "records"
    monkeypatch.setattr(seeder, "REPO_ROOT", tmp_path)
    if seeder is seed_ecod:
        source = tmp_path / "source.txt"
        source.write_text("# Version: fixture\n")
        monkeypatch.setattr(seeder, "ECOD_TXT", source)
        monkeypatch.setattr(seeder, "TRAITS_DIR", output)
        nodes = {("A", i): seeder.Node("A", i, "Example " + i) for i in ("1", "2")}
        monkeypatch.setattr(seeder, "stream_parse", lambda *_: (nodes, {}))
    else:
        source = tmp_path / "clans.tsv.gz"
        with gzip.open(source, "wt") as stream:
            for i in (1, 2):
                stream.write(f"PF9000{i}\tCL900{i}\tGroup{i}\tSample{i}\tExample {i}\n")
        if seeder is seed_pfam_clans:
            monkeypatch.setattr(seeder, "RAW", source)
            monkeypatch.setattr(seeder, "OUT_DIR", output)
        else:
            monkeypatch.setattr(seeder, "CLANS", source)
            monkeypatch.setattr(seeder, "TYPES", source)
            monkeypatch.setattr(seeder, "TRAITS_DIR", output)
            for name in ("load_types", "load_pfam2go", "load_pfam2ipr"):
                monkeypatch.setattr(seeder, name, lambda: {})

    monkeypatch.delenv("PTM_RESEED_REFRESH_DEFINITIONS", raising=False)
    monkeypatch.setattr(record_io, "_held_definitions", 0)

    def run(*args):
        record_io.reset_held_definitions()
        monkeypatch.setattr(sys, "argv", [seeder.__name__, *args])
        # Each CLI invocation has its own exit hook. Run it before reading stdout.
        monkeypatch.setattr(record_io, "_reporter_registered", False)
        with ExitStack() as hooks:
            monkeypatch.setattr(record_io, "atexit", SimpleNamespace(register=hooks.callback))
            assert seeder.main() == 0
        stdout = capsys.readouterr().out
        count = record_io.held_definitions()
        if count:
            verb = "kept" if "--apply" in args else "would keep"
            assert f"record_io: {verb} the existing definition on {count} record(s)" in stdout
        else:
            assert "record_io:" not in stdout
        return count

    assert run("--force") == 0
    assert not output.exists()
    assert run("--apply") == 0
    held, ordinary = sorted(output.rglob("*.yaml"))
    original = yaml.safe_load(ordinary.read_bytes())["definition"]
    for path in (held, ordinary):
        record = yaml.safe_load(path.read_bytes())
        record["definition"] = "Previous wording."
        if path == held:
            record["definition_source"] = "Independent fixture"
        path.write_text(yaml.safe_dump(record, sort_keys=False))
    before = {p: p.read_bytes() for p in (held, ordinary)}
    assert run() == 0
    assert run("--force") == 1
    assert {p: p.read_bytes() for p in before} == before
    assert run("--force", "--apply") == 1
    assert yaml.safe_load(held.read_bytes())["definition"] == "Previous wording."
    assert yaml.safe_load(ordinary.read_bytes())["definition"] == original
    monkeypatch.setenv("PTM_RESEED_REFRESH_DEFINITIONS", "1")
    assert run("--force") == 0
