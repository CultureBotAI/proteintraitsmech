"""Rehearse three O00764 record bindings in an isolated checkout (#821/#858, 2026-12-06).

Inputs: fresh scratch and the retained public pins, or a caller's frozen native
stage with its private source and receipt roots. The CLI resolves the public
Thr148 feature. Both lanes exercise the real promoter hold, remove staging and
run the standalone installed validator. Public outputs are a summary and finding
report under scratch; the native lane returns a summary without persisting logs.
"""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import yaml

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))
import ground_uniprot_examples as ground  # noqa: E402
import grounding_registry_layout as layout  # noqa: E402
from pdxk_public_site import (  # noqa: E402
    BATCH,
    PROTEIN,
    PROVIDER_SOURCE,
    public_candidate,
    public_evidence,
    public_reference,
)
from qualifying_resolution import verify_selected_resolution_ledger  # noqa: E402
from uniprot_record_content_gate import (  # noqa: E402
    INTERPRO_109_XML_SHA256,
    PANTHER_19_CLASSIFICATIONS_SHA256,
    RecordContentGate,
    SourceConfig,
)

TARGET = Path("data/traits/structure/metal_site/metal-binding-site.yaml")
GROUNDING = Path("data/grounding")
REGISTRY = GROUNDING / "protein_registry.jsonl"
EVIDENCE = GROUNDING / "occurrence_evidence.jsonl.d"
BINDINGS = GROUNDING / "qualified_record_bindings.jsonl.d"
EXISTING = {
    "PANTHER:PTHR10534": "ug-evidence:104649c1068f6288a583f9bb8840cb7cc121267c9786ecea9faef74df1489604",
    "CDD:cd01173": "ug-evidence:ca35351f3084c4827fc583b5131f23463bac48441b97a1f966b2b0f305999475",
}
STAGE = Path("reports/uniprot-grounding/pdxk-site-canary")
PUBLIC_STAGE = Path("reports/uniprot-grounding/public-pdxk-rehearsal")
STAGE_FILES = (
    "qualified-proteins.jsonl",
    "qualified-evidence.jsonl",
    "resolved.jsonl",
    "review.tsv",
)
PROVIDER_ENV = (
    "PDXK_VERIFIED_SOURCE_ROOT",
    "PDXK_VERIFIED_RECEIPT_ROOT",
    "PDXK_VERIFIED_RESOLUTION_LEDGER",
)
APPROVAL_ENV = ("PDXK_VERIFIED_APPROVAL_LEDGER", "PDXK_VERIFIED_APPROVAL_SHA256")
REPLAY_ENV = (*PROVIDER_ENV, *APPROVAL_ENV)
GOVERNANCE = Path("scripts/pdxk_registered_approvals.py")
EMPTY_FIXTURE_GOVERNANCE = (
    b'"""Disposable test checkout: no owner decisions are installed."""\n'
    b"REGISTERED_APPROVALS = {}\nREGISTERED_REDISTRIBUTIONS = {}\n"
)
# These pins attest solely to the generated, clearly labeled QA TSVs. Neither
# is an owner registration or an approval for installing the original selection.
FIXTURE_APPROVAL_SHA256 = {
    "public": "129c0b78d94edc6e331f7d338d5d45ccca339438441f2e66b522cbb06801f0a0",
    "native": "db419877dcd0883bd3fd4105cd6338667d2f23dd5e33afa9fff5d1cf64a47145",
}
REVIEW_GATE = "approval TSV contains no decision=APPROVED rows"


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _isolated(directory):
    directory = Path(directory).resolve()
    if directory.is_relative_to(REPO) and not directory.is_relative_to(REPO / ".temp"):
        raise ValueError("use a fresh scratch checkout outside tracked project data")
    if (directory / ".git").exists():
        raise ValueError("an installed rehearsal cannot edit a git checkout")
    return directory


def _only(path):
    (row,) = [json.loads(line) for line in path.read_bytes().splitlines()]
    return row


def _old_rows(registry):
    result = []
    for trait_id, evidence_id in EXISTING.items():
        path = REPO / registry / layout.shard_name(evidence_id)
        with path.open("rb") as handle:
            ((row, raw),) = [
                (r, line)
                for line in handle
                if (r := json.loads(line))["evidence_id"] == evidence_id
            ]
        _require(
            layout.canonical_line(row).encode() == raw, f"original {trait_id} row is not canonical"
        )
        _require(row["trait_id"] == trait_id, f"old {trait_id} row changed")
        result.append(row)
    return result


def _write_shards(directory, rows):
    content = "".join(
        layout.canonical_line(r) for r in sorted(rows, key=lambda r: r["evidence_id"])
    )
    for path, raw in layout.plan_sharded_write(directory, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)


def prepare_sparse(checkout: Path) -> None:
    """Copy runnable scripts, two small public snapshots, the target and one registry row."""
    checkout = _isolated(checkout)
    checkout.mkdir(parents=True, exist_ok=True)
    _require(not any(checkout.iterdir()), "sparse checkout must be empty")
    (checkout / "scripts").mkdir()
    # Governance belongs to the real checkout. Future owner decisions must never
    # participate in this generated test review, even for the same selected row.
    for src in (REPO / "scripts").glob("*.py"):
        if src.name != GOVERNANCE.name:
            shutil.copyfile(src, checkout / "scripts" / src.name)
    (checkout / GOVERNANCE).write_bytes(EMPTY_FIXTURE_GOVERNANCE)
    for directory in (
        Path(PROVIDER_SOURCE).parent,
        Path("data/grounding_snapshots/pdxk-4en4/site-capture-uniprot-2026_04"),
    ):
        shutil.copytree(REPO / directory, checkout / directory)
    (checkout / TARGET.parent).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REPO / TARGET, checkout / TARGET)
    (checkout / GROUNDING).mkdir()
    with (REPO / REGISTRY).open("rb") as registry:
        (old_line,) = [line for line in registry if json.loads(line)["protein_id"] == PROTEIN]
    (checkout / REGISTRY).write_bytes(old_line)


def restore_selected_target(checkout: Path) -> None:
    """Recreate the exact record version on which both frozen selections were resolved."""
    checkout = _isolated(checkout)
    reference = public_reference()
    ledger = checkout / Path(PROVIDER_SOURCE).with_name("resolved.jsonl")
    row = verify_selected_resolution_ledger(
        ledger, evidence=public_evidence(reference), native_reference=reference
    )
    preimage = row["record_preimage"].encode()
    _require(
        hashlib.sha256(preimage).hexdigest() == row["record_sha256"],
        "invalid selected record preimage",
    )
    (checkout / TARGET).write_bytes(preimage)


def _cli(checkout, script, args, *, replay=None):
    env = {k: v for k, v in os.environ.items() if k not in REPLAY_ENV}
    env.update(replay or {})
    return subprocess.run(
        [sys.executable, "-B", str(checkout / "scripts" / script), *map(str, args)],
        cwd=checkout,
        env={**env, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
    )


def _stored_shard_rows(checkout, registry, original):
    for row in original:
        evidence_id = row["evidence_id"]
        part = checkout / registry / layout.shard_name(evidence_id)
        expected = layout.canonical_line(row).encode()
        with part.open("rb") as lines:
            _require(
                sum(line == expected for line in lines) == 1,
                "installed legacy row changed: " + evidence_id,
            )


def run_installed(
    checkout: Path,
    stage: Path,
    *,
    source_root: Path | None = None,
    receipt_root: Path | None = None,
) -> dict:
    """Validate the original blank review, then rehearse the separately marked test image."""
    return _run(
        checkout, stage, source_root=source_root, receipt_root=receipt_root, promoter_fixture=False
    )


def run_native_promoter_fixture(
    checkout: Path,
    stage: Path,
    *,
    source_root: Path,
    receipt_root: Path,
    gate_source_root: Path | None = None,
) -> dict:
    """Exercise a real promoter transaction solely on a new, isolated automated test copy."""
    checkout = _isolated(checkout)
    _require(not checkout.exists(), "positive fixture requires a new checkout")
    prepare_sparse(checkout)
    restore_selected_target(checkout)
    # The negative controls remove one private input at a time. Only ever move
    # files copied specifically for this positive fixture; shared inputs are read-only.
    from pdxk_verified_receipt import SOURCE_FILES

    sources = checkout / "fixture-private-sources"
    sources.mkdir(mode=0o700)
    for name in SOURCE_FILES:
        source = Path(source_root) / name
        _require(source.is_file() and not source.is_symlink(), "missing or indirect native input")
        shutil.copyfile(source, sources / name)
    raw_root = gate_source_root or os.environ.get("PDXK_CONTENT_GATE_RAW")
    if raw_root is not None:
        _copy_full_gate_sources(Path(raw_root), checkout)
    # The real writer invokes the repository's closed LinkML schema before applying.
    for name in ("proteintraitsmech.yaml", "mech_shared.yaml"):
        rel = Path("src/proteintraitsmech/schema") / name
        (checkout / rel.parent).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, checkout / rel)
    return _run(
        checkout, stage, source_root=sources, receipt_root=receipt_root, promoter_fixture=True
    )


def _copy_full_gate_sources(raw_root, checkout):
    # The normal promoter replays the original PANTHER record's content gate
    # against its full, pinned sources with repository-relative source names.
    for name, expected in (
        ("interpro/interpro.xml.gz", INTERPRO_109_XML_SHA256),
        ("panther/PANTHER19.0_HMM_classifications", PANTHER_19_CLASSIFICATIONS_SHA256),
    ):
        src, dest = raw_root / name, checkout / "data/raw" / name
        with src.open("rb") as handle:
            _require(
                hashlib.file_digest(handle, "sha256").hexdigest() == expected,
                "wrong content-gate input",
            )
        dest.parent.mkdir(parents=True, exist_ok=True)
        if (
            sys.platform == "darwin"
            and subprocess.run(["cp", "-c", src, dest], capture_output=True).returncode == 0
        ):
            continue
        # The promoter only opens these archive inputs for reading. A same-filesystem
        # link avoids multiplying large, verified archives on systems without APFS.
        os.link(src, dest)


def _durable_image(checkout):
    return {
        path.relative_to(checkout): hashlib.sha256(path.read_bytes()).hexdigest()
        for base in (checkout / "data/traits", checkout / GROUNDING)
        for path in base.rglob("*")
        if path.is_file() and path.name != layout.LOCK_NAME
    }


def _fixture_review(review, destination):
    # The two fixture pins cover the historical TSV layout.
    review = {k: v for k, v in review.items() if k not in ground._REVIEW_RESIDUE_COLUMNS}
    row = dict(
        review,
        decision="APPROVED",
        reviewer="AUTOMATED TEST FIXTURE ONLY",
        reviewed_at="2026-12-06",
        review_notes="Disposable CI fixture only; no curator decision or production approval.",
    )
    with destination.open("x", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=list(review), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerow(row)
    return {
        "ledger_sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        "row_sha256": ground._value_digest(row),
    }


def _run(checkout, stage, *, source_root, receipt_root, promoter_fixture):

    checkout = _isolated(checkout)
    stage = Path(stage).resolve(strict=True)
    _require((source_root is None) == (receipt_root is None), "native replay requires both roots")
    _require(
        not any((checkout / r).exists() for r in (EVIDENCE, BINDINGS)),
        "installation copy already contains registries",
    )
    report_dir = checkout / "preflight"
    report_dir.mkdir(exist_ok=False)
    local_stage = checkout / (PUBLIC_STAGE if source_root is None else STAGE)
    if stage != local_stage:
        _require(not stage.is_relative_to(checkout), "unexpected internal staging location")
        local_stage.mkdir(parents=True, exist_ok=False)
        for name in STAGE_FILES:
            shutil.copyfile(stage / name, local_stage / name)
        stage = local_stage
    proof = {"binding_resolution_ledger": stage / "resolved.jsonl"}
    replay = {}
    if source_root is not None:
        source_root, receipt_root = Path(source_root).absolute(), Path(receipt_root).absolute()
        _require(
            not any(checkout.is_relative_to(p.resolve()) for p in (source_root, receipt_root)),
            "sparse checkout must stay outside the native inputs",
        )
        proof.update(pdxk_source_root=source_root, pdxk_receipt_root=receipt_root)
        _require(
            not any(root.resolve().is_relative_to(stage) for root in (source_root, receipt_root)),
            "private replay roots must be independent of staging",
        )
    old_registry_bytes = (checkout / REGISTRY).read_bytes()
    old_ref = _only(checkout / REGISTRY)
    selected_ref = _only(stage / "qualified-proteins.jsonl")
    evidence = _only(stage / "qualified-evidence.jsonl")
    selected = _only(stage / "resolved.jsonl")
    _require(
        (old_ref["uniprot_release"], selected_ref["uniprot_release"]) == ("2026_03", "2026_04"),
        "reference release pair changed",
    )
    _require(
        (evidence["provider_source"] == PROVIDER_SOURCE) == (source_root is None),
        "wrong provider for lane",
    )
    original = verify_selected_resolution_ledger(
        stage / "resolved.jsonl", evidence=evidence, native_reference=selected_ref
    )
    _require(original == selected, "unexpected original resolution")
    with (stage / "review.tsv").open(newline="") as handle:
        (review,) = csv.DictReader(handle, delimiter="\t")
    _require(
        review["candidate_id"] == selected["candidate_id"]
        and review["resolution_digest"] == selected["resolution_digest"]
        and all(not review[k] for k in ("decision", "reviewer", "reviewed_at", "review_notes")),
        "review must be the original, unadjudicated selection",
    )
    dry = _cli(
        checkout,
        "ground_uniprot_examples.py",
        ["promote", "--resolved", stage / "resolved.jsonl", "--approved", stage / "review.tsv"],
    )
    _require(
        dry.returncode == 2 and REVIEW_GATE in dry.stderr,
        "promoter did not reject the blank review",
    )
    original_review = (stage / "review.tsv").read_bytes()
    fixture_tsv = report_dir / "automated-test-fixture-approval.tsv"
    governance = checkout / GOVERNANCE
    _require(
        not governance.is_symlink() and governance.read_bytes() == EMPTY_FIXTURE_GOVERNANCE,
        "fixture approval requires a disposable copy without registered owner decisions",
    )
    approved = _fixture_review(review, fixture_tsv)
    approval_sha = FIXTURE_APPROVAL_SHA256["public" if source_root is None else "native"]
    _require(
        approved["ledger_sha256"] == approval_sha,
        "marked fixture review differs from its pinned TSV",
    )
    replay.update(dict(zip(APPROVAL_ENV, (str(fixture_tsv), approval_sha), strict=True)))
    old_evidence = _old_rows(EVIDENCE)
    old_bindings = _old_rows(BINDINGS)
    old_files = {}
    for binding in old_bindings:
        rel = Path(binding["record_path"])
        raw = (REPO / rel).read_bytes()
        _require(
            hashlib.sha256(raw).hexdigest() == binding["record_sha256"],
            "old binding no longer matches its record",
        )
        dest = checkout / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            _require(dest.read_bytes() == raw, "pre-existing copy of old record differs")
        else:
            dest.write_bytes(raw)
        old_files[rel] = raw
    registry = ground._merge_protein_reference_rows(
        {PROTEIN: old_ref}, {PROTEIN: selected_ref}, [selected], **proof
    )
    _require(registry == {PROTEIN: old_ref}, "release reuse changed the durable reference")
    (effective,) = ground._selected_rows_for_merged_protein_references(
        [selected], {PROTEIN: selected_ref}, registry, **proof
    )
    _require(
        effective["grounding_evidence"] == selected["grounding_evidence"] == evidence
        and effective["selected_candidate_id"] == selected["candidate_id"]
        and effective["selected_resolution_digest"] == selected["resolution_digest"]
        and effective["uniprot_release"] == "2026_03"
        and effective["candidate_id"] != selected["candidate_id"],
        "effective row lost its original resolution or evidence",
    )
    target = checkout / TARGET
    prior_text = target.read_text()
    prior = yaml.safe_load(prior_text)
    installed, changed = ground._install_example(prior, effective)
    _require(changed, "expected a new PDXK example on the copied record")
    rendered = ground._replace_examples_block(prior_text, installed)
    final = yaml.safe_load(rendered)
    representation = prior["structural_geometry_representations"]
    _require(
        representation == final["structural_geometry_representations"]
        and any(item["structure_ref"] == "PDB:2CBA" for item in representation),
        "the original PDB:2CBA class representation changed",
    )
    config = SourceConfig()
    projection, findings = ground._content_gate_projection(
        RecordContentGate([final], config), final, effective, config
    )
    _require(
        not any(f.severity == ground.CONTENT_GATE_HARD for f in findings),
        "record content gate failed",
    )
    binding = ground._qualified_record_binding(
        evidence_id=evidence["evidence_id"],
        candidate_id=effective["candidate_id"],
        trait_id=effective["trait_id"],
        record_path=ground.REPO_ROOT / TARGET,
        record_sha256=ground._text_digest(rendered),
        content_gate_projection=projection,
        selected_candidate_id=selected["candidate_id"],
        selected_resolution_digest=selected["resolution_digest"],
        selected_approval=approved,
    )
    _require(
        binding["schema_version"] == 2 and binding["record_path"] == TARGET.as_posix(),
        "expected portable v2 binding",
    )
    _write_shards(checkout / EVIDENCE, old_evidence)
    _write_shards(checkout / BINDINGS, old_bindings)
    if promoter_fixture:
        args = [
            "promote",
            "--resolved",
            stage / "resolved.jsonl",
            "--approved",
            fixture_tsv,
            "--approved-sha256",
            approval_sha,
            "--protein-registry",
            stage / "qualified-proteins.jsonl",
            "--evidence-registry",
            stage / "qualified-evidence.jsonl",
            "--pdxk-source-root",
            source_root,
            "--pdxk-receipt-root",
            receipt_root,
            "--pdxk-fixture-root",
            checkout,
        ]
        original_image = _durable_image(checkout)
        # Rehearse the ordinary attended production dry-run on a Git-marked *copy*.
        # No fixture-root flag is supplied. Only the later, protected QA route applies.
        marker = checkout / ".git"
        marker.mkdir()
        try:
            ordinary = _cli(checkout, "ground_uniprot_examples.py", args[:-2])
            _require(
                ordinary.returncode == 0
                and "DRY-RUN: 1 approved candidate(s), 1 record write(s), 0 already present"
                in ordinary.stdout
                and _durable_image(checkout) == original_image,
                "ordinary attended native dry-run failed or mutated durable bytes",
            )
            uncleared = _cli(checkout, "ground_uniprot_examples.py", [*args[:-2], "--apply"])
            _require(
                uncleared.returncode == 2
                and "no redistribution clearance" in uncleared.stderr
                and _durable_image(checkout) == original_image,
                "ordinary native apply must reject a fixture decision before writing",
            )
        finally:
            marker.rmdir()
        for step, expected in (
            ("dry-run", "DRY-RUN: 1 approved candidate(s), 1 record write(s), 0 already present"),
            ("apply", "APPLY: 1 approved candidate(s), 1 record write(s), 0 already present"),
            ("repeat", "APPLY: 1 approved candidate(s), 0 record write(s), 1 already present"),
        ):
            if step == "apply":
                args.append("--apply")
            command = _cli(checkout, "ground_uniprot_examples.py", args)
            _require(
                command.returncode == 0 and expected in command.stdout,
                f"isolated native promoter {step} failed (exit {command.returncode})",
            )
            image = _durable_image(checkout)
            if step == "dry-run":
                _require(image == original_image, "dry-run changed disposable durable bytes")
            elif step == "apply":
                _require(
                    image != original_image and target.read_text() == rendered,
                    "first apply did not install the exact prospective record",
                )
                first_install = image
            else:
                _require(
                    image == first_install
                    and "WROTE 0 validated trait record(s)" in command.stdout,
                    "second apply changed durable bytes",
                )
        # A same-value float in an original projection is a different JSON fact.
        # Rehash the tampered content and shard manifest to exercise real promoter replay.
        panther = next(row for row in old_bindings if row["trait_id"] == "PANTHER:PTHR10534")
        tampered = json.loads(layout.canonical_line(panther))
        item = tampered["content_gate_projection"]["candidate"]
        _require(type(item["sequence_length"]) is int, "PANTHER fixture lacks integer length")
        item["sequence_length"] = float(item["sequence_length"])
        tampered["content_gate_digest"] = ground._value_digest(tampered["content_gate_projection"])
        _write_shards(
            checkout / BINDINGS,
            [*(r if r is not panther else tampered for r in old_bindings), binding],
        )
        try:
            bad_image = _durable_image(checkout)
            bad = _cli(checkout, "ground_uniprot_examples.py", args[:-1])
            _require(
                bad.returncode == 2
                and "candidate projection" in bad.stderr
                and _durable_image(checkout) == bad_image,
                "real promoter accepted a rehashed legacy projection or changed durable data",
            )
        finally:
            _write_shards(checkout / BINDINGS, [*old_bindings, binding])
        _require(
            _durable_image(checkout) == first_install,
            "legacy test did not restore the installed bytes",
        )
        for directory, expected_row in ((EVIDENCE, evidence), (BINDINGS, binding)):
            _stored_shard_rows(checkout, directory, [expected_row])
    else:
        target.write_text(rendered)
        _write_shards(checkout / EVIDENCE, [*old_evidence, evidence])
        _write_shards(checkout / BINDINGS, [*old_bindings, binding])
    _require(
        (stage / "review.tsv").read_bytes() == original_review, "real review decisions changed"
    )
    # Let the copied script discover its own default registry, evidence, bindings,
    # and three installed trait YAML files using its real checkout root.
    report = report_dir / "findings.tsv"
    if source_root is not None:
        from pdxk_verified_receipt import receipt_path

        context = report_dir / "private-replay"
        context.mkdir(mode=0o700)
        replay_receipts = context / "receipts"
        replay_receipts.mkdir(mode=0o700)
        digest = evidence["provider_entry_sha256"]
        shutil.copyfile(receipt_path(receipt_root, digest), receipt_path(replay_receipts, digest))
        ledger = context / "resolved.jsonl"
        shutil.copyfile(stage / "resolved.jsonl", ledger)
        replay.update(
            zip(PROVIDER_ENV, map(str, (source_root, replay_receipts, ledger)), strict=True)
        )
    # The provider's discovery path must genuinely disappear from this checkout.
    # Only remove the canonical stage inside this disposable copy. External inputs
    # were copied in above and are always left intact.
    shutil.rmtree(stage)
    _require(not local_stage.exists(), "installed validator still has a staging directory")
    public = source_root is None
    check = _cli(
        checkout,
        "validate_uniprot_grounding.py",
        ["--out", report.relative_to(checkout) if public else os.devnull],
        replay=replay,
    )
    if public:
        (report_dir / "validator.log").write_text(check.stderr)
    _require(
        check.returncode == 0
        and (not public or (report.is_file() and len(report.read_bytes().splitlines()) == 1))
        and all(
            line in check.stderr.splitlines()
            for line in (
                "files scanned: 3",
                "registry proteins: 1",
                "source evidence objects: 3",
                "qualified record bindings: 3",
                "semantic findings: 0",
            )
        ),
        "installed registry validation failed",
    )
    if promoter_fixture:
        for path, code in (
            (source_root / "4en4_2.json", "metalpdb_provider_receipt_required"),
            (receipt_path(replay_receipts, digest), "metalpdb_provider_receipt_required"),
            (ledger, "metalpdb_provider_receipt_required"),
            (fixture_tsv, "binding_candidate_identity_mismatch"),
        ):
            _require(
                path.is_relative_to(checkout), "negative trial must use only disposable inputs"
            )
            held = path.with_name(path.name + ".held-for-automated-test")
            path.rename(held)
            try:
                missing = _cli(
                    checkout, "validate_uniprot_grounding.py", ["--out", os.devnull], replay=replay
                )
                _require(
                    missing.returncode == 1 and code in missing.stderr,
                    "missing replay input did not produce the expected semantic finding",
                )
            finally:
                held.rename(path)
        restored = _cli(
            checkout, "validate_uniprot_grounding.py", ["--out", os.devnull], replay=replay
        )
        _require(
            restored.returncode == 0 and "semantic findings: 0" in restored.stderr,
            "restored independent replay inputs failed",
        )
        # Use the installed ranker process, including this checkout's independent
        # governance. Nothing in the caller's production registration table can
        # authorize, replace or conflict with a rehearsal's synthetic approval.
        rank = _cli(checkout, "rank_cooccurring_trait_proteins.py", [], replay=replay)
        _require(rank.returncode == 0, "rank could not validate the installed fixture")
        ranked = json.loads(rank.stdout)
        (protein,) = ranked["track_a"]
        evidence_rows = {row["evidence_id"]: row for row in [evidence, *old_evidence]}
        expected_sha = hashlib.sha256(ground._registry_text(evidence_rows).encode()).hexdigest()
        _require(
            protein["protein_id"] == PROTEIN
            and protein["n_whole_protein_traits"] == 1
            and {row["source_evidence_id"] for row in protein["localized_occurrences"]}
            == {eid for eid, row in evidence_rows.items() if row["scope"] == "LOCALIZED"}
            and ranked["input_pins"]["occurrence_evidence_logical_sha256"] == expected_sha,
            "rank did not replay the three installed evidence identities",
        )
    _require((checkout / REGISTRY).read_bytes() == old_registry_bytes, "old registry bytes changed")
    _require(
        all((checkout / p).read_bytes() == raw for p, raw in old_files.items()),
        "old trait bytes changed",
    )
    _stored_shard_rows(checkout, EVIDENCE, old_evidence)
    _stored_shard_rows(checkout, BINDINGS, old_bindings)
    summary = {
        "provider": "public" if source_root is None else "native",
        "stage_removed": not local_stage.exists(),
        "automated_promoter_transaction": promoter_fixture,
        "automated_fixture_approval_sha256": approval_sha,
        "qualified_record_bindings": 3,
        "semantic_findings": 0,
        "protein_reference_release": old_ref["uniprot_release"],
        "selected_protein_release": selected_ref["uniprot_release"],
        "selected_candidate_id": selected["candidate_id"],
        "selected_resolution_digest": selected["resolution_digest"],
        "candidate_id": effective["candidate_id"],
        "evidence_id": evidence["evidence_id"],
        "binding_schema_version": binding["schema_version"],
        "previous_bindings": EXISTING,
        "preserved_class_structure": "PDB:2CBA",
        "promotion_dry_run_exit": dry.returncode,
        "promotion_gate": REVIEW_GATE,
    }
    if public:
        (report_dir / "summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n"
        )
    return summary


def run_public(scratch: Path) -> dict:
    scratch = _isolated(scratch)
    scratch.mkdir(parents=True, exist_ok=True)
    checkout = scratch / "checkout"
    prepare_sparse(checkout)
    restore_selected_target(checkout)
    stage = checkout / PUBLIC_STAGE
    stage.mkdir(parents=True, exist_ok=False)
    queue = stage / "selected.jsonl"
    queue.write_text(layout.canonical_line(public_candidate(public_reference())))
    result = _cli(
        checkout,
        "ground_uniprot_examples.py",
        [
            "resolve",
            "--providers",
            "pdxk-public-site",
            "--batch",
            BATCH,
            "--queue",
            queue,
            "--out",
            stage / "resolved.jsonl",
            "--review",
            stage / "review.tsv",
            "--evidence-out",
            stage / "qualified-evidence.jsonl",
            "--registry-out",
            stage / "qualified-proteins.jsonl",
            "--fail-on-rejected",
            "--replace-staging-outputs",
        ],
    )
    _require(result.returncode == 0, "public PDXK resolver failed: " + result.stderr)
    return run_installed(checkout, stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(run_public(args.scratch), indent=2, sort_keys=True))
    except (ValueError, OSError, ground.GroundingError) as exc:
        parser.exit(2, str(exc) + "\n")


if __name__ == "__main__":
    main()
