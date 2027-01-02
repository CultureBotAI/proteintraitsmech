"""Exercise the bulk fetch recipes offline, including the actual helper's install path."""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_source  # noqa: E402

JUSTFILE = (ROOT / "justfile").read_text().replace("\\\n", " ")
RECIPES = dict(re.findall(r"^(fetch-[\w-]+)[^\n:]*:.*\n((?:[ \t]+[^\n]*\n)+)", JUSTFILE, re.M))


def test_new_bulk_fetches_use_the_shared_downloader():
    # Only these two shell loops still discover files from a remote list.
    direct = {name: len(re.findall(r"\bcurl\b", body)) for name, body in RECIPES.items()
              if re.search(r"\bcurl\b", body)}
    assert direct == {"fetch-complexportal": 2, "fetch-opm": 3}
    # Custom clients and local copies need an explicit entry in the migration guide.
    guide = (ROOT / "docs/fetch-migration.md").read_text()
    assert set(RECIPES) == set(re.findall(r"`(fetch-[\w-]+)`", guide))
    special = set(re.findall(r"`(fetch-[\w-]+)`", guide.split("## Dynamic/API")[1]))
    special.update({"fetch-rhea-directions", "fetch-proteome-panel"})
    for name, body in RECIPES.items():
        assert "scripts/fetch_source.py " in body or name in special, name


# Short stand-ins for the stable format markers, in recipe output order.
RELEASES = {
    "reactome": [b"R-HSA-1\tA\tHomo sapiens", b"R-HSA-1\tR-HSA-2"],
    "tcdb": [b"1.A.1\tExample", b"1.A.1.1.1\tCHEBI:1"],
    "cog": [b"COG0001\tJ\tExample", b"J\tTranslation"],
    "seed-subsystems": [b'[{"subsystem_id":"one"}]'],
    "rhea": [b"RHEA:1\tA = B"],
    "ec": [b"ID   1.1.1.1\n//", b"1. -. -.-  Oxidoreductases."],
    "uniprot-keywords": [b"AC   KW-0001"],
    "repeatsdb": [b'{"1":{"name":"Example"}}'],
    "ncbifam": [b"#ncbi_accession\tproduct_name"],
    "panther": [b"PTHR10000\tExample"],
    "cdd": [b"\x1f\x8b", b"cd00001\t1\tcl00001"],
    "ideal": [b"\x1f\x8b"],
    "elm": [b"Accession\tELMIdentifier", b"ELMIdentifier\tInstanceLogic"],
    "merops": [b">example\nACDE", b"1\tA01.001\tExample"],
    "aro": [b"[Term]\nid: ARO:1"],
    "scope-parse": [b"1\tcl\ta", b"1\t0\t2", b"1\tExample"],
    "psimod": [b"[Term]\nid: MOD:1"],
    "obo": [b"[Term]\nid: MI:1", b"[Term]\nid: PATO:1", b"[Term]\nid: METPO:1"],
}


@pytest.mark.parametrize("recipe", RELEASES)
def test_bulk_recipe_installs_verified_files_only(recipe, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    calls = [shlex.split(line)[2:] for line in RECIPES["fetch-" + recipe].splitlines()
             if line.strip().startswith("python3 scripts/fetch_source.py ")]
    assert len(calls) == len(RELEASES[recipe])

    def transfer(command, **kwargs):
        assert command[-1] == args.url
        if recipe == "seed-subsystems":
            assert command[command.index("--header") + 1] == "Accept: application/json"
        Path(command[command.index("--output") + 1]).write_bytes(response)
        return subprocess.CompletedProcess(command, 0, stdout=args.url, stderr="")

    monkeypatch.setattr(fetch_source.subprocess, "run", transfer)
    for argv, sample in zip(calls, RELEASES[recipe], strict=True):
        args = fetch_source.build_parser().parse_args(argv)
        assert args.min_bytes > 1
        assert args.destination.is_relative_to("data/raw")
        response = sample.ljust(args.min_bytes, b" ")
        assert fetch_source.main(argv) == 0
        receipt = Path(f"{args.destination}.fetch.json")
        saved = receipt.read_bytes()
        assert json.loads(saved)["requested_url"] == args.url
        # A bad marker or gzip signature must fail even at the expected size.
        response = b"x" * args.min_bytes if args.contains or args.prefix_hex else b"x"
        with pytest.raises(SystemExit) as refused:
            fetch_source.main(argv)
        assert refused.value.code == 1
        assert args.destination.read_bytes() == sample.ljust(args.min_bytes, b" ")
        assert receipt.read_bytes() == saved
