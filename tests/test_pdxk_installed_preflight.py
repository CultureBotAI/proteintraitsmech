"""Exercise the standalone, post-staging, public installed-copy proof and its PANTHER control."""

import csv
import hashlib
import io
import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "adhoc"))
import pdxk_installed_preflight as preflight  # noqa: E402


def test_historical_staging_checkout_restores_original_trait(tmp_path):
    import rehearse_pdxk_site as historical
    from qualifying_resolution import (
        NATIVE_RESOLUTION_SHA256,
        RELEASED_NATIVE_RESOLUTION,
        _pinned_resolution,
    )

    installed = ROOT / preflight.TARGET
    before = installed.read_bytes()
    checkout = tmp_path / "historical"
    historical.prepare_checkout(checkout)
    selected = _pinned_resolution(RELEASED_NATIVE_RESOLUTION, NATIVE_RESOLUTION_SHA256)
    restored = (checkout / preflight.TARGET).read_bytes()
    assert restored == selected["record_preimage"].encode()
    assert hashlib.sha256(restored).hexdigest() == selected["record_sha256"]
    assert installed.read_bytes() == before


@pytest.fixture
def comparison_stages(tmp_path):
    current = tmp_path / "current"
    frozen = tmp_path / "frozen"
    copied = tmp_path / "sources"
    for directory in (current, frozen):
        directory.mkdir()
        (directory / "inputs.json").write_text(json.dumps({"evidence_dir": str(copied)}))
        (directory / "outputs.json").write_text("{}\n")
    return current, frozen, copied


def test_historical_compare_permits_relocation_only(comparison_stages):
    import rehearse_pdxk_site as historical

    current, frozen, copied = comparison_stages
    cold = historical.stage_hashes(current)
    assert historical.compare_stage(current, copied, cold, frozen) == []
    prior = frozen / "different historical captures"
    (frozen / "inputs.json").write_text(json.dumps({"evidence_dir": str(prior)}))
    before = historical.stage_hashes(frozen)
    assert historical.compare_stage(current, copied, cold, frozen) == ["inputs.json"]
    assert not prior.exists() and historical.stage_hashes(frozen) == before
    (frozen / "outputs.json").write_text('{"changed":true}\n')
    with pytest.raises(ValueError, match="frozen stage differs"):
        historical.compare_stage(current, copied, cold, frozen)


@pytest.mark.parametrize(
    "raw",
    [
        "{",
        "[]",
        "{}",
        '{"evidence_dir":null}',
        '{"evidence_dir":""}',
        '{"evidence_dir":"relative/path"}',
        '{"evidence_dir":"/a/../b"}',
        r'{"evidence_dir":"/a/\u0000"}',
        '{"evidence_dir":"/one","other":true}',
        '{"evidence_dir":"/one","evidence_dir":"/two"}',
    ],
)
def test_historical_compare_rejects_invalid_prior_inputs(comparison_stages, raw):
    import rehearse_pdxk_site as historical

    current, frozen, copied = comparison_stages
    (frozen / "inputs.json").write_text(raw)
    before = historical.stage_hashes(frozen)
    with pytest.raises(ValueError):
        historical.compare_stage(current, copied, historical.stage_hashes(current), frozen)
    assert historical.stage_hashes(frozen) == before


def test_historical_compare_checks_identical_and_current_input_metadata(comparison_stages):
    import rehearse_pdxk_site as historical

    current, frozen, copied = comparison_stages
    for directory in (current, frozen):
        (directory / "inputs.json").write_text(
            json.dumps({"evidence_dir": str(copied), "extra": 1})
        )
    cold = historical.stage_hashes(current)
    assert cold == historical.stage_hashes(frozen)
    with pytest.raises(ValueError, match="inputs.json"):
        historical.compare_stage(current, copied, cold, frozen)
    with pytest.raises(ValueError, match="inputs.json"):
        historical.compare_stage(current, copied, cold, None)


def future_owner_decision(monkeypatch, selected):
    """Simulate a distinct future decision in the host process, never the real repository."""
    from qualifying_resolution import REGISTERED_APPROVALS

    key = selected["candidate_id"], selected["resolution_digest"]
    fields = {
        "decision": "APPROVED",
        "reviewer": "MOCK FUTURE OWNER DECISION",
        "reviewed_at": "2026-12-06",
    }
    raw = preflight.ground.render_review_tsv(
        [selected],
        interpro={},
        approvals={key[0]: dict(fields, review_notes="Mock private notes stay in the test TSV.")},
    ).encode()
    (row,) = csv.DictReader(io.StringIO(raw.decode()), delimiter="\t")
    registration = dict(
        fields,
        ledger_sha256=hashlib.sha256(raw).hexdigest(),
        row_sha256=preflight.ground._value_digest(row),
    )
    monkeypatch.setitem(REGISTERED_APPROVALS, key, registration)
    return key, registration


def fixture_approval(checkout, result):
    path = checkout / "preflight/automated-test-fixture-approval.tsv"
    with path.open(newline="") as handle:
        (row,) = csv.DictReader(handle, delimiter="\t")
    assert row["reviewer"] == "AUTOMATED TEST FIXTURE ONLY"
    evidence_id = result["evidence_id"]
    shard = checkout / preflight.BINDINGS / preflight.layout.shard_name(evidence_id)
    (binding,) = (
        r
        for line in shard.read_bytes().splitlines()
        if (r := json.loads(line))["evidence_id"] == evidence_id
    )
    expected = {
        "ledger_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "row_sha256": preflight.ground._value_digest(row),
    }
    assert binding["selected_approval"] == expected
    assert result["automated_fixture_approval_sha256"] == expected["ledger_sha256"]
    return expected


def test_default_public_install_and_rehashed_panther(tmp_path, monkeypatch):
    # The public lane must succeed even if the invoking shell has native settings.
    for name in preflight.REPLAY_ENV:
        monkeypatch.setenv(name, str(tmp_path / "absent"))
    selected = json.loads(
        (ROOT / Path(preflight.PROVIDER_SOURCE).with_name("resolved.jsonl")).read_bytes()
    )
    key, registered = future_owner_decision(monkeypatch, selected)
    # Ensure no future decision from the source tree is even copied into a test checkout.
    original_copy = preflight.shutil.copyfile

    def check_copy(src, dst, **kwargs):
        assert Path(src).name != preflight.GOVERNANCE.name
        return original_copy(src, dst, **kwargs)

    monkeypatch.setattr(preflight.shutil, "copyfile", check_copy)
    result = preflight.run_public(tmp_path)
    checkout = tmp_path / "checkout"
    pins = fixture_approval(checkout, result)
    assert pins["ledger_sha256"] != registered["ledger_sha256"]
    governance = checkout / preflight.GOVERNANCE
    assert governance.read_bytes() == preflight.EMPTY_FIXTURE_GOVERNANCE

    def registry_rows(directory):
        image = preflight.layout.read_registry(checkout / directory)
        assert image.kind == "sharded" and not image.issues
        return {r["evidence_id"]: r for _, _, line in image.lines if (r := json.loads(line))}

    # Supplying an explicit missing or conflicting test proof in a checkout with
    # a real registration must reject instead of falling back to that registration.
    governance.write_text("REGISTERED_APPROVALS = " + repr({key: registered}) + "\n")
    binding_image = registry_rows(preflight.BINDINGS)
    binding = binding_image[result["evidence_id"]]
    binding["selected_approval"] = {key: registered[key] for key in pins}
    preflight._write_shards(checkout / preflight.BINDINGS, binding_image.values())
    try:
        # With no explicit override, this correctly pinned mock registration is sufficient.
        ordinary = preflight._cli(checkout, "validate_uniprot_grounding.py", ["--out", os.devnull])
        assert ordinary.returncode == 0 and "semantic findings: 0" in ordinary.stderr
        test_review = checkout / "preflight/automated-test-fixture-approval.tsv"
        for explicit_path, explicit_digest in (
            (test_review, pins["ledger_sha256"]),
            (checkout / "missing-review.tsv", registered["ledger_sha256"]),
            (test_review, registered["ledger_sha256"]),
        ):
            replay = dict(
                zip(preflight.APPROVAL_ENV, (str(explicit_path), explicit_digest), strict=True)
            )
            check = preflight._cli(
                checkout, "validate_uniprot_grounding.py", ["--out", os.devnull], replay=replay
            )
            assert check.returncode == 1 and "binding_candidate_identity_mismatch" in check.stderr
    finally:
        binding["selected_approval"] = pins
        preflight._write_shards(checkout / preflight.BINDINGS, binding_image.values())
        governance.write_bytes(preflight.EMPTY_FIXTURE_GOVERNANCE)
    assert result["provider"] == "public"
    assert result["qualified_record_bindings"] == 3
    assert result["semantic_findings"] == 0
    assert result["promotion_dry_run_exit"] == 2
    assert result["selected_protein_release"] == "2026_04"
    assert result["protein_reference_release"] == "2026_03"
    assert result["selected_candidate_id"] != result["candidate_id"]
    assert result["binding_schema_version"] == 2
    assert result["preserved_class_structure"] == "PDB:2CBA"
    assert result["stage_removed"] and not (checkout / preflight.PUBLIC_STAGE).exists()
    assert not (checkout / "preflight/private-replay").exists()

    bindings = registry_rows(preflight.BINDINGS)
    evidence_id = preflight.EXISTING["PANTHER:PTHR10534"]
    evidence = registry_rows(preflight.EVIDENCE)[evidence_id]
    binding = bindings[evidence_id]
    projection = binding["content_gate_projection"]
    candidate = projection["candidate"]
    assert candidate["intervals"] == [{"start": 2, "end": 306}]
    candidate["intervals"][0]["start"] = 3
    candidate["candidate_id"] = binding["candidate_id"] = preflight.ground.derive_candidate_id(
        dict(evidence, uniprot_release="2026_03", intervals=candidate["intervals"])
    )
    binding["content_gate_digest"] = preflight.ground._value_digest(projection)
    preflight._write_shards(checkout / preflight.BINDINGS, bindings.values())

    report = Path("preflight/forged-panther.tsv")
    replay = {
        "PDXK_VERIFIED_APPROVAL_LEDGER": str(
            checkout / "preflight/automated-test-fixture-approval.tsv"
        ),
        "PDXK_VERIFIED_APPROVAL_SHA256": result["automated_fixture_approval_sha256"],
    }
    check = preflight._cli(
        checkout, "validate_uniprot_grounding.py", ["--out", report], replay=replay
    )
    assert check.returncode == 1, check.stderr
    findings = (checkout / report).read_text()
    assert "binding_candidate_identity_mismatch" in findings
    assert "native InterPro provider entry" in findings


@pytest.mark.skipif(
    not os.environ.get("PDXK_NATIVE_SOURCE_ROOT"),
    reason="verified private PDXK source inputs required",
)
def test_actual_native_promoter_transaction_on_disposable_copy(tmp_path, monkeypatch):
    """A separate fixture review exercises the real writer; the genuine selection stays blank."""
    scratch = tmp_path.resolve()
    sources = Path(os.environ["PDXK_NATIVE_SOURCE_ROOT"]).absolute()
    baseline = scratch / "original-selection"
    receipts = scratch / "verified-receipts"
    receipts.mkdir(mode=0o700)
    preflight.prepare_sparse(baseline)
    preflight.restore_selected_target(baseline)
    step = preflight._cli(
        baseline,
        "stage_pdxk_site_canary.py",
        ["--apply", "--evidence-dir", sources, "--pdxk-receipt-root", receipts],
    )
    assert step.returncode == 0, "disposable native stage failed"
    stage = baseline / preflight.STAGE
    genuine_review = (stage / "review.tsv").read_bytes()
    selected = json.loads((stage / "resolved.jsonl").read_bytes())
    _, independent = future_owner_decision(monkeypatch, selected)
    fixture = scratch / "automated-positive"
    result = preflight.run_native_promoter_fixture(
        fixture, stage, source_root=sources, receipt_root=receipts
    )
    assert (stage / "review.tsv").read_bytes() == genuine_review
    assert result["automated_promoter_transaction"] and result["stage_removed"]
    assert result["qualified_record_bindings"] == 3 and result["semantic_findings"] == 0
    assert not (fixture / "preflight/validator.log").exists()
    assert not (fixture / "preflight/summary.json").exists()
    assert not (fixture / preflight.STAGE).exists()

    assert fixture_approval(fixture, result)["ledger_sha256"] != independent["ledger_sha256"]
    assert (fixture / preflight.GOVERNANCE).read_bytes() == preflight.EMPTY_FIXTURE_GOVERNANCE

    # Model a future *separate* authorization in the disposable validator.
    # Its public commitment contains no private notes or provider-derived columns.
    import check_pdxk_live as live
    from ground_uniprot_examples import _value_digest

    selected = json.loads((stage / "resolved.jsonl").read_bytes())
    with (fixture / "preflight/automated-test-fixture-approval.tsv").open(newline="") as handle:
        (approval,) = csv.DictReader(handle, delimiter="\t")
    assert approval["reviewer"] == "AUTOMATED TEST FIXTURE ONLY"
    key = (selected["candidate_id"], selected["resolution_digest"])
    decision = {
        "ledger_sha256": result["automated_fixture_approval_sha256"],
        "row_sha256": _value_digest(approval),
        **{k: approval[k] for k in ("decision", "reviewer", "reviewed_at")},
    }
    monkeypatch.setattr(live, "REPO", fixture)
    assert live.native_installed(fixture)
    authority = fixture / "scripts/pdxk_registered_approvals.py"
    for registered, status in (({}, 1), ({key: decision}, 0)):
        area = scratch / f"routine-ci-{status}"
        trial = area / "transient-stage"
        trial.mkdir(parents=True)
        (trial / "resolved.jsonl").write_bytes((stage / "resolved.jsonl").read_bytes())
        # Only the fresh fixture checkout receives these synthetic registration bytes.
        authority.write_text(f"REGISTERED_APPROVALS = {registered!r}\n")
        assert live.validate_installed(area, trial, sources, receipts, []) == status
        assert not trial.exists()
