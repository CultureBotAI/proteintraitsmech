"""Offline regression tests for the dated CP12 reconciliation command (#1623)."""

from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import reconcile_cp12_api_example as cli  # noqa: E402


RECEIPT_SHA = "2e3d2256cfb791e2e03bff311fb192551f8461c1950deaf628c9a28ab94e10f4"
RECEIPT_PATH = Path("data/provenance/sequence_observations") / f"{RECEIPT_SHA}.json"
SEQUENCE_SHA = "cb2395b2914b1f523645f4c0d3c7c24e3d9d52a98c8fcc26860f62503cf53533"


def git(root, *args):
    return subprocess.check_output([
        "git", "-C", str(root), "-c", "user.name=PTM test", "-c", "user.email=test@example.invalid",
        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args,
    ])


def test_installed_cp12_example_cites_its_dated_public_receipt():
    record = yaml.safe_load((ROOT / cli.RECORD_PATH).read_bytes())
    assert record["identifier"] == "Pfam:PF02672"
    example, = [row for row in record["canonical_examples"] if row["protein_id"] == "UniProtKB:O22914"]
    public = ROOT / RECEIPT_PATH
    raw = public.read_bytes()
    assert sha256(raw).hexdigest() == RECEIPT_SHA
    receipt = json.loads(raw)
    ref = receipt["registry_reference"]
    source = receipt["source"]
    history = receipt["historical_example"]
    observation = receipt["observation"]

    blob_id = git(ROOT, "hash-object", str(public)).decode().strip()
    assert example["reference"] == f"https://api.github.com/repos/CultureBotAI/proteintraitsmech/git/blobs/{blob_id}"
    assert record["identifier"] == history["trait_id"] == observation["trait_id"]
    assert example["protein_id"] == history["protein_id"] == observation["protein_id"] == ref["protein_id"]
    assert example["source"] == history["source"] == "UNIPROTKB_API"
    assert example["fetched_at"] == history["fetched_at"] == "2026-07-03"
    assert history["historical_response_verified"] is False
    assert source["retrieved_at"] == "2026-12-13T08:50:31Z" and source["uniprot_release"] == "2026_04"
    assert observation["scope"] == "protein_family_membership"
    xref = observation["cross_reference"]
    assert f"{xref['database']}:{xref['id']}" == record["identifier"]
    assert example["taxon_id"] == observation["taxon_id"] == ref["taxon_id"]

    with (ROOT / "data/grounding/protein_registry.jsonl").open("rb") as stream:
        registered, = [row for line in stream if (row := json.loads(line))["protein_id"] == example["protein_id"]]
    assert sha256(registered["sequence"].encode("ascii")).hexdigest() == SEQUENCE_SHA
    assert example["uniprot_release"] == ref["uniprot_release"] == registered["uniprot_release"] == "2026_03"
    assert example["sequence_version"] == ref["sequence_version"] == registered["sequence_version"] == 1
    assert example["sequence_sha256"] == ref["sequence_sha256"] == registered["sequence_sha256"] == SEQUENCE_SHA


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    record = root / cli.RECORD_PATH
    record.parent.mkdir(parents=True)
    before = git(ROOT, "cat-file", "blob", cli.ORIGINAL_BLOB)
    assert sha256(before).hexdigest() == cli.BASE_RECORD_SHA256
    record.write_bytes(before)

    git(root, "init", "-q")
    git(root, "add", "--", cli.RECORD_PATH)
    git(root, "commit", "-qm", "Original CP12 example")
    base = git(root, "rev-parse", "HEAD").decode().strip()
    monkeypatch.setitem(cli.TARGETS, cli.TRAIT_ID, replace(cli.TARGETS[cli.TRAIT_ID], base=base))
    receipt = json.loads((ROOT / RECEIPT_PATH).read_bytes())
    receipt["historical_example"]["base_commit"] = base
    raw = cli.receipt_bytes(receipt)
    relative, _ = cli.receipt_location(raw)
    public = root / relative
    public.parent.mkdir(parents=True)
    public.write_bytes(raw)
    git(root, "add", "--", str(relative))
    git(root, "commit", "-qm", "Verified public receipt")
    return root, record, public, receipt


def test_cli_dry_run_apply_and_replay(checkout, monkeypatch, capsys):
    root, record, public, receipt = checkout
    before = record.read_bytes()
    raw = public.read_bytes()
    relative = public.relative_to(root)
    blob = git(root, "rev-parse", f"HEAD:{relative}").decode().strip()
    citation = f"https://api.github.com/repos/CultureBotAI/proteintraitsmech/git/blobs/{blob}"
    assert git(root, "cat-file", "blob", blob) == raw

    # The evidence parser has its own native-input tests. Exercise every CLI mode
    # here with its output, the live receipt, and a real Git and filesystem writer.
    body, headers = root / "body", root / "headers"
    body.write_bytes(b"body input")
    headers.write_bytes(b"header input")

    def verified(body_bytes, header_bytes, registry, trait):
        assert (body_bytes, header_bytes) == (b"body input", b"header input")
        assert registry == root / "data/grounding/protein_registry.jsonl"
        assert trait == "Pfam:PF02672"
        return receipt

    monkeypatch.setattr(cli, "ROOT", root)
    monkeypatch.setattr(cli, "build_receipt", verified)

    def run(*flags):
        monkeypatch.setattr(sys, "argv", ["reconcile_cp12", "--body", str(body), "--headers", str(headers), *flags])
        cli.main()
        return capsys.readouterr().out

    assert run("--emit-receipt").encode() == raw
    assert record.read_bytes() == before
    dry = json.loads(run())
    assert (dry["status"], dry["writes"]) == ("eligible", 0)
    assert record.read_bytes() == before

    linked = json.loads(run("--apply"))
    assert (linked["status"], linked["writes"]) == ("linked", 1)
    after = record.read_bytes()
    assert linked["before_sha256"] == sha256(before).hexdigest()
    assert linked["expected_linked_sha256"] == sha256(after).hexdigest()
    assert linked["citation"] == citation
    assert linked["receipt"] == relative.as_posix()
    assert linked["source_release"] == "2026_04"

    saved = yaml.safe_load(after)
    examples = saved["canonical_examples"]
    assert [row["protein_id"] for row in examples] == ["UniProtKB:P25857", "UniProtKB:Q9C9K2", "UniProtKB:O22914"]
    assert all((row["source"], row["fetched_at"]) == ("UNIPROTKB_API", "2026-07-03") for row in examples)
    selected = examples[-1]
    assert selected.pop("uniprot_release") == "2026_03"
    assert selected.pop("sequence_version") == 1
    assert selected.pop("sequence_sha256") == SEQUENCE_SHA
    assert selected.pop("reference") == citation
    assert saved == yaml.safe_load(before)

    # A repeated write of identical bytes would still be a second installation.
    def unexpected_write(*args):
        pytest.fail("replay invoked the writer")

    monkeypatch.setattr(cli, "apply_dated_api_link", unexpected_write)
    replay = json.loads(run("--apply"))
    assert (replay["status"], replay["writes"]) == ("already_linked", 0)
    assert record.read_bytes() == after
    assert public.read_bytes() == raw


@pytest.mark.parametrize("state", ["missing", "modified", "untracked", "wrong_commit"])
def test_requires_the_verified_receipt_in_worktree_and_commit(checkout, state):
    root, record, public, receipt = checkout
    original = record.read_bytes()
    raw = public.read_bytes()
    if state == "missing":
        public.unlink()
    elif state == "modified":
        public.write_bytes(raw + b"\n")
    elif state == "untracked":
        git(root, "rm", "--cached", "--", str(public.relative_to(root)))
        git(root, "commit", "-qm", "Remove receipt from revision")
    else:
        public.write_bytes(raw + b"\n")
        git(root, "add", "--", str(public.relative_to(root)))
        git(root, "commit", "-qm", "Wrong receipt in revision")
        public.write_bytes(raw)
    with pytest.raises((ValueError, FileNotFoundError), match="receipt|Git object|No such file"):
        cli.reconcile(root, receipt, apply=True)
    assert record.read_bytes() == original


@pytest.mark.parametrize("state", ["pre_link_edit", "partial_link", "post_link_edit"])
def test_refuses_record_drift_without_writing(checkout, state):
    root, record, _, receipt = checkout
    before = record.read_bytes()
    if state == "pre_link_edit":
        changed = before.replace(b"sequence_length: 447", b"sequence_length: 448")
    elif state == "partial_link":
        marker = b"- protein_id: UniProtKB:O22914\n"
        changed = before.replace(marker, marker + b'  uniprot_release: "2026_03"\n')
    else:
        cli.reconcile(root, receipt, apply=True)
        changed = record.read_bytes() + b"# unrelated edit\n"
    assert changed != before
    record.write_bytes(changed)
    with pytest.raises(ValueError, match="differs from the frozen original and verified installation"):
        cli.reconcile(root, receipt, apply=True)
    assert record.read_bytes() == changed


@pytest.mark.parametrize("emit", [True, False])
def test_unavailable_base_cannot_issue_a_receipt_or_first_link(checkout, monkeypatch, emit):
    root, record, _, receipt = checkout
    original = record.read_bytes()
    missing = "0" * 40
    monkeypatch.setitem(cli.TARGETS, cli.TRAIT_ID, replace(cli.TARGETS[cli.TRAIT_ID], base=missing))
    receipt["historical_example"]["base_commit"] = missing
    raw = cli.receipt_bytes(receipt)
    relative, _ = cli.receipt_location(raw)
    (root / relative).write_bytes(raw)
    git(root, "add", str(relative))
    git(root, "commit", "-qm", "Receipt with a missing historical commit")
    with pytest.raises(ValueError, match="historical commit"):
        cli.reconcile(root, receipt, apply=not emit, emit=emit)
    assert record.read_bytes() == original


def test_emission_authenticates_historical_blob(checkout, monkeypatch):
    root, _, _, receipt = checkout
    monkeypatch.setitem(cli.TARGETS, cli.TRAIT_ID, replace(cli.TARGETS[cli.TRAIT_ID], blob="a" * 40))
    with pytest.raises(ValueError, match="historical commit and blob differ"):
        cli.reconcile(root, receipt, apply=False, emit=True)


def test_shallow_checkout_can_replay_only_the_committed_installation(checkout, tmp_path_factory):
    root, record, _, receipt = checkout
    original = record.read_bytes()
    assert cli.reconcile(root, receipt, apply=True)["writes"] == 1
    git(root, "add", cli.RECORD_PATH)
    git(root, "commit", "-qm", "Install the verified sequence link")
    shallow = tmp_path_factory.mktemp("shallow-replay").resolve()
    git(shallow, "clone", "--depth=1", root.as_uri(), ".")
    assert git(shallow, "rev-parse", "--is-shallow-repository").strip() == b"true"
    assert subprocess.run(["git", "-C", shallow, "cat-file", "-e", cli.TARGETS[cli.TRAIT_ID].base]).returncode
    for apply, emit in ((True, False), (False, True)):
        replay = cli.reconcile(shallow, receipt, apply=apply, emit=emit)
        assert (replay["status"], replay["writes"]) == ("already_linked", 0)
    (shallow / cli.RECORD_PATH).write_bytes(original)
    with pytest.raises(ValueError, match="historical commit"):
        cli.reconcile(shallow, receipt, apply=True)
    assert (shallow / cli.RECORD_PATH).read_bytes() == original
