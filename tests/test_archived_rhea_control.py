"""Exercise archive admission and an isolated synthetic installation, #2006, 2027-01-01."""

import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import stage_archived_rhea_control as stage  # noqa: E402

control = stage.control
native = stage.native
membership = stage.membership
validator = stage.preview.validator
digest = stage.archive.digest
encode = stage.encode


@pytest.fixture
def batch(monkeypatch, tmp_path):
    root = tmp_path / "repo"
    traits = root / "data/traits"
    grounding = root / "data/grounding"
    grounding.mkdir(parents=True)
    subprocess.run(["git", "init", "--quiet"], cwd=root, check=True)
    relative = stage.preview.screen.CONTROL["RHEA:19605"]
    record = root / relative
    record.parent.mkdir(parents=True)
    record.write_bytes((native.REPO_ROOT / relative).read_bytes())
    monkeypatch.setattr(native, "REPO_ROOT", root)
    monkeypatch.setattr(validator, "ROOT", root)
    monkeypatch.setattr(native, "DEFAULT_TRAITS", traits)
    for name in ("PROTEIN_REGISTRY", "EVIDENCE_REGISTRY", "MEMBERSHIP_REGISTRY", "QUALIFIED_RECORD_BINDINGS"):
        attr = "DEFAULT_DURABLE_" + name
        monkeypatch.setattr(native, attr, grounding / getattr(native, attr).name)
    for name in ("reviews/structured/archive/review.yaml",
                 "reports/uniprot-grounding/review-batches/old.approved.tsv"):
        file = root / name
        file.parent.mkdir(parents=True)
        file.write_text("unrelated\n")
    seq = "ACDEFGHIKLMNPQRSTVWY"
    pid = "UniProtKB:P12345"
    ref = dict(protein_id=pid, protein_label="Test reference", taxon_id="NCBITaxon:3702",
               taxon_label="Arabidopsis thaliana", reviewed=True, sequence=seq,
               sequence_version=1, sequence_length=len(seq), sequence_sha256=digest(seq.encode()),
               uniprot_release="2026_03")
    native.DEFAULT_DURABLE_PROTEIN_REGISTRY.write_bytes(encode(ref))
    native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY.write_bytes(b"")
    candidate = stage.archive.candidate(
        dict(trait="RHEA:19605", path=relative, source="RHEA", protein=pid, taxon=ref["taxon_id"]),
        yaml.safe_load(record.read_bytes()), ref,
    )
    entry = b"Test record\n//\n"
    obs = dict(candidate=candidate, assessment="review_reaction", archive_binding_sha256="b" * 64,
               dat_record_sha256=digest(entry), registry_row_sha256=digest(encode(ref)),
               trait_sha256=digest(record.read_bytes()), prior_status="HOLD_RELEASE_CONFLICT",
               evidence=["ECO:0000269|PubMed:42"])
    receipt = tmp_path / "synthetic.json"
    receipt.write_bytes(encode({"rows": [obs], "directions": "c"*64, "source": {"url": "test"}}))
    monkeypatch.setitem(membership._RHEA_PREVIEWS, "control", digest(receipt.read_bytes()))
    _, fact = membership.archive_control(receipt.read_bytes())
    monkeypatch.setattr(membership, "ARCHIVE_CONTROL_SHA256", membership.membership_entry_sha256(fact))
    directory = tmp_path / "private"
    files = control.build(receipt.read_bytes(), entry, root, directory)
    stage.preview.publish(directory, files)
    approved = tmp_path / "synthetic.tsv"
    with (directory / control.REVIEW).open() as stream:
        row, = csv.DictReader(stream, delimiter="\t")
    assert row["decision"] == row["reviewer"] == ""
    assert "PRIOR_HOLD_RELEASE_CONFLICT" in row["review_flags"]
    assert "SWISSPROT_DAT_CONTROL" in row["review_flags"]
    row.update(decision="APPROVED", reviewer="synthetic", reviewed_at="2027-01-01", review_notes="fixture")
    with approved.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=row, delimiter="\t")
        writer.writeheader()
        writer.writerow(row)
    cli = [
        "promote", "--resolved", str(directory / control.RESOLVED),
        "--approved", str(approved), "--approved-sha256", digest(approved.read_bytes()),
        "--durable-go-edges", str(grounding / "edges.jsonl"),
        "--archived-rhea-control", str(receipt), "--archive-history", str(root),
    ]
    return cli, directory, receipt, record


@pytest.mark.parametrize("with_review", [False, True])
def test_install_and_independent_replay(batch, capsys, request, with_review):
    cli, directory, receipt, record = batch
    stage.preflight(directory, receipt, native.REPO_ROOT)
    if with_review:
        cli, _, _, _ = request.getfixturevalue("acknowledged")
    before = record.read_bytes()
    assert native.main(cli) == 0, capsys.readouterr().err
    assert record.read_bytes() == before
    assert native.main(cli + ["--apply"]) == 2
    assert "owner clearance" in capsys.readouterr().err
    assert record.read_bytes() == before
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 0, capsys.readouterr().err
    registry = native._semantic_registry(native.DEFAULT_DURABLE_PROTEIN_REGISTRY)
    ledger = native._semantic_evidence_registry(native.DEFAULT_DURABLE_EVIDENCE_REGISTRY, registry=registry)
    bindings, findings = validator.load_qualified_record_bindings(
        native.DEFAULT_DURABLE_QUALIFIED_RECORD_BINDINGS, ledger, registry=registry,
        repo_root=native.REPO_ROOT, traits_root=native.DEFAULT_TRAITS,
    )
    assert len(bindings) == len(ledger) == 1 and not findings
    installed = yaml.safe_load(record.read_bytes())
    assert not validator.validate_record(installed, registry, evidence_registry=ledger, require_qualified=True)
    uses = validator._qualified_membership_uses(installed, file=str(record))
    assert len(uses) == 1
    path = native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY
    facts = membership.load_memberships(path)
    assert len(facts) == 1 and "api_endpoint" not in facts[0]
    assert not validator.validate_membership_replay(uses, ledger, facts, membership_path=path, registry=registry)
    next(iter(registry.values()))["sequence_version"] += 1
    errors = validator.validate_membership_replay(uses, ledger, facts, membership_path=path, registry=registry)
    assert "archive_control_identity_mismatch" in {e.code for e in errors}


@pytest.mark.parametrize("field", ["api_endpoint", "schema_version", "unknown", "sequence_sha256",
                                   "source_trait_id", "uniprot_release", "archive", "evidences"])
def test_readdressing_fails(batch, field):
    _, directory, _, _ = batch
    fact = json.loads((directory / control.MEMBERSHIP).read_bytes())
    if field in {"archive", "evidences"}:
        fact["database_cross_reference"][field] = []
    else:
        fact[field] = membership.SCHEMA_VERSION if field == "schema_version" else "altered"
    fact["membership_id"] = membership.compute_membership_id(fact)
    with pytest.raises(membership.MembershipSnapshotError):
        membership.merge_memberships([fact])


@pytest.mark.parametrize("change,reason", [
    ("prior", "prior review"), ("source", "DAT entry"), ("preview", "archive preview"),
    ("rest", "cannot mix"), ("marker", "explicit --archived"), ("digest", "independent approval"),
    ("row", "stage changed"), ("trait", "stale control trait"), ("registry", "stale control reference"),
])
def test_refuse_without_writing(batch, change, reason, capsys):
    cli, directory, receipt, record = batch
    if change == "prior":
        (native.REPO_ROOT / "reviews/structured/.ignored").write_text("RHEA:19605")
    elif change == "source":
        (directory / control.ENTRY).write_bytes(b"other\n//\n")
    elif change == "preview":
        receipt.write_bytes(receipt.read_bytes() + b" ")
    elif change == "rest":
        cli += ["--fetch-receipt", str(receipt)]
    elif change == "marker":
        cli = cli[:cli.index("--archived-rhea-control")]
    elif change == "digest":
        start = cli.index("--approved-sha256")
        del cli[start:start+2]
    elif change == "row":
        path = directory / control.RESOLVED
        path.write_bytes(path.read_bytes() + b"\n")
    elif change == "trait":
        record.write_bytes(record.read_bytes() + b"\n")
    elif change == "registry":
        path = native.DEFAULT_DURABLE_PROTEIN_REGISTRY
        path.write_bytes(encode(dict(json.loads(path.read_bytes()), sequence_version=2)))
    original = record.read_bytes()
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 2
    assert reason in capsys.readouterr().err
    assert record.read_bytes() == original
    assert not native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY.read_bytes()


@pytest.mark.parametrize("mistake", ["protein_id", "review_flags", "duplicate_header"])
def test_review_must_preserve_displayed_fields(batch, mistake, capsys):
    cli, directory, receipt, record = batch
    path = Path(cli[cli.index("--approved") + 1])
    header, row = list(csv.reader(path.read_text().splitlines(), delimiter="\t"))
    if mistake == "duplicate_header":
        header.append("decision")
        row.append("APPROVED")
    else:
        row[header.index(mistake)] = "substituted"
    with path.open("w", newline="") as stream:
        csv.writer(stream, delimiter="\t").writerows([header, row])
    cli[cli.index("--approved-sha256") + 1] = digest(path.read_bytes())
    assert native.main(cli) == 2
    assert "archive review" in capsys.readouterr().err


def test_preflight_rejects_broken_splice(batch, monkeypatch):
    _, directory, receipt, _ = batch
    monkeypatch.setattr(native, "_replace_examples_block", lambda original, projected: original)
    with pytest.raises(ValueError, match="prospective YAML"):
        stage.preflight(directory, receipt, native.REPO_ROOT)


def test_reject_registry_reserialization(batch, capsys):
    cli, directory, receipt, _ = batch
    registry = native.DEFAULT_DURABLE_PROTEIN_REGISTRY
    original = registry.read_bytes().rstrip() + b"  \n"
    registry.write_bytes(original)
    with pytest.raises(ValueError, match="rewrite the registry"):
        stage.preflight(directory, receipt, native.REPO_ROOT)
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 2
    assert "change the durable protein registry" in capsys.readouterr().err
    assert registry.read_bytes() == original


def test_shadow_and_late_decisions(batch, monkeypatch, tmp_path, capsys):
    cli, _, _, record = batch
    assert native.main(cli[:-1] + [str(tmp_path)]) == 2
    assert "primary PTM checkout" in capsys.readouterr().err
    verify = control.check_history

    def late(root, candidate, acknowledgement):
        verify(root, candidate, acknowledgement)
        (root / "reviews/structured/late.yaml").write_text(candidate["candidate_id"])

    monkeypatch.setattr(control, "check_history", late)
    before = record.read_bytes()
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 2
    assert "decision recheck failed" in capsys.readouterr().err
    assert record.read_bytes() == before
    assert not native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY.read_bytes()


def commit_observation(root, contents):
    """Put a review pair on a private test branch. No remotes or PTM writes."""
    bundle = root / "reviews/structured" / control.REVIEW_ID
    bundle.mkdir(parents=True)
    for name, data in contents.items():
        (bundle / name).write_bytes(data)
    subprocess.run(["git", "switch", "-q", "-c", "test-observation"], cwd=root, check=True)
    subprocess.run(["git", "add", "--", str(bundle)], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgSign=false", "commit", "-qm", "Test observation"], cwd=root, check=True)
    return bundle


def test_committed_scientific_observation_only(tmp_path, monkeypatch):
    """Reconstruct the reviewed identity from public bytes. No approval here."""
    folder = native.REPO_ROOT / "reviews/structured" / control.REVIEW_ID
    contents = {name: (folder / name).read_bytes() for name in ("review.yaml", "review.md")}
    review = yaml.safe_load(contents["review.yaml"])
    target, = review["targets"]
    assert review["review_id"] == control.REVIEW_ID
    assert review["native_verdict"] == "RECOMMEND_PROTEIN_ASSOCIATION_ONLY"
    assert target["semantic_digest"]["sha256"] == control.REVIEWED_RESOLUTION
    assert target["selector"].endswith(control.REVIEWED_CANDIDATE)
    with native.DEFAULT_DURABLE_PROTEIN_REGISTRY.open("rb") as stream:
        ref, = [json.loads(line) for line in stream if b'"UniProtKB:O22527"' in line]
    candidate = stage.archive.candidate(
        dict(trait=target["target_id"], path=target["path"], source="RHEA",
             protein=ref["protein_id"], taxon=ref["taxon_id"]),
        yaml.safe_load((native.REPO_ROOT / target["path"]).read_bytes()), ref,
    )
    assert candidate["candidate_id"] == control.REVIEWED_CANDIDATE
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    batches = tmp_path / "reports/uniprot-grounding/review-batches"
    batches.mkdir(parents=True)
    (batches / "prior.approved.tsv").write_text("unrelated\n")
    commit_observation(tmp_path, contents)
    monkeypatch.setattr(native, "REPO_ROOT", tmp_path)
    control.check_history(tmp_path, candidate, control.REVIEW_ID)
    with pytest.raises(ValueError, match="acknowledge"):
        control.check_history(tmp_path, candidate)
    with pytest.raises(ValueError, match="candidate changed"):
        control.check_history(tmp_path, dict(candidate, protein_id="UniProtKB:Q9M7I7"), control.REVIEW_ID)
    with pytest.raises(ValueError, match="resolution changed"):
        control.check_history(tmp_path, dict(candidate, resolution_digest=control.REVIEWED_RESOLUTION),
                              control.REVIEW_ID)


@pytest.fixture
def acknowledged(batch, monkeypatch):
    cli, directory, _, record = batch
    row = json.loads((directory / control.RESOLVED).read_bytes())
    contents = {"review.yaml": encode({"candidate": row["candidate_id"]}),
                "review.md": row["trait_id"].encode()}
    bundle = commit_observation(native.REPO_ROOT, contents)
    monkeypatch.setattr(control, "REVIEW_FILES", {k: digest(v) for k, v in contents.items()})
    monkeypatch.setattr(control, "REVIEWED_CANDIDATE", row["candidate_id"])
    monkeypatch.setattr(control, "REVIEWED_RESOLUTION", row["resolution_digest"])
    return cli + ["--acknowledge-archive-review", control.REVIEW_ID], bundle, directory, record


def test_acknowledgement_never_supplies_either_approval(acknowledged, capsys):
    cli, _, directory, record = acknowledged
    original = record.read_bytes()
    assert native.main(cli) == 0, capsys.readouterr().err
    assert native.main(cli + ["--apply"]) == 2
    assert "owner clearance" in capsys.readouterr().err
    blank = directory / control.REVIEW
    cli[cli.index("--approved") + 1] = str(blank)
    cli[cli.index("--approved-sha256") + 1] = digest(blank.read_bytes())
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 2
    assert "no decision=APPROVED" in capsys.readouterr().err
    assert original == record.read_bytes()


@pytest.mark.parametrize("mutation", ["wrong-id", "markdown", "yaml", "missing", "copy",
                                     "extra", "hidden", "resolution", "uncommitted"])
def test_acknowledgement_is_exact(acknowledged, monkeypatch, mutation, capsys):
    cli, bundle, _, record = acknowledged
    original = record.read_bytes()
    md = bundle / "review.md"
    if mutation == "wrong-id":
        cli[-1] += "-other"
    elif mutation in {"markdown", "yaml"}:
        path = md if mutation == "markdown" else bundle / "review.yaml"
        path.write_bytes(path.read_bytes() + b" ")
    elif mutation == "missing":
        md.rename(bundle / "moved.md")
    elif mutation == "copy":
        (bundle.parent / "copy.md").write_bytes(md.read_bytes())
    elif mutation == "extra":
        (bundle / "other.md").write_bytes(md.read_bytes())
    elif mutation == "hidden":
        (native.REPO_ROOT / "reports/uniprot-grounding/review-batches/.late.tsv").write_text(
            control.REVIEWED_CANDIDATE)
    elif mutation == "resolution":
        monkeypatch.setattr(control, "REVIEWED_RESOLUTION", "f" * 64)
    elif mutation == "uncommitted":
        md.write_bytes(md.read_bytes() + b"!")
        monkeypatch.setitem(control.REVIEW_FILES, "review.md", digest(md.read_bytes()))
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 2
    assert "invalid archive control" in capsys.readouterr().err
    assert record.read_bytes() == original
    assert not native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY.read_bytes()


def test_observation_rechecked_before_transaction(acknowledged, monkeypatch, capsys):
    cli, bundle, _, record = acknowledged
    original = record.read_bytes()
    verify = control.check_history

    def replace_after_read(*args):
        verify(*args)
        (bundle / "review.yaml").write_text("changed")

    monkeypatch.setattr(control, "check_history", replace_after_read)
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 2
    assert "decision recheck failed" in capsys.readouterr().err
    assert original == record.read_bytes()
    assert not native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY.read_bytes()


def test_locally_hidden_committed_decision_still_blocks(acknowledged, capsys):
    cli, bundle, _, record = acknowledged
    root = native.REPO_ROOT
    original = record.read_bytes()
    conflict = bundle.parent / "prior.yaml"
    conflict.write_text(control.REVIEWED_CANDIDATE)
    subprocess.run(["git", "add", "--", str(conflict)], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgSign=false", "commit", "-qm", "Earlier decision"], cwd=root, check=True)
    conflict.rename(root / "outside-review-scan")
    assert native.main(cli + ["--apply", "--archive-owner-cleared"]) == 2
    assert "reconcile committed review history" in capsys.readouterr().err
    assert original == record.read_bytes()
    assert not native.DEFAULT_DURABLE_MEMBERSHIP_REGISTRY.read_bytes()
