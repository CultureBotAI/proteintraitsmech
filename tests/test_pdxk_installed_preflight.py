"""Exercise the standalone, post-staging, public installed-copy proof and its PANTHER control."""

import json
import os
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "adhoc"))
import pdxk_installed_preflight as preflight  # noqa: E402


def test_default_public_install_and_rehashed_panther(tmp_path, monkeypatch):
    # The public lane must succeed even if the invoking shell has native settings.
    for name in preflight.REPLAY_ENV:
        monkeypatch.setenv(name, str(tmp_path / "absent"))
    result = preflight.run_public(tmp_path)
    checkout = tmp_path / "checkout"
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

    def registry_rows(directory):
        image = preflight.layout.read_registry(checkout / directory)
        assert image.kind == "sharded" and not image.issues
        return {r["evidence_id"]: r for _, _, line in image.lines if (r := json.loads(line))}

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

    # Exercise the routine validate-strict branch on the installed copy. Only the
    # test process registers these fixture decision fields. The child validator
    # must authenticate its reconstructed approval with the independent TSV pin.
    import csv
    import check_pdxk_live as live
    from qualifying_resolution import REGISTERED_APPROVALS

    registered = scratch / "routine-ci"
    registered.mkdir()
    selected = json.loads((stage / "resolved.jsonl").read_bytes())
    with (fixture / "preflight/automated-test-fixture-approval.tsv").open(newline="") as handle:
        (approval,) = csv.DictReader(handle, delimiter="\t")
    assert approval["reviewer"] == "AUTOMATED TEST FIXTURE ONLY"
    key = (selected["candidate_id"], selected["resolution_digest"])
    assert key not in REGISTERED_APPROVALS
    monkeypatch.setitem(
        REGISTERED_APPROVALS,
        key,
        {
            "ledger_sha256": result["automated_fixture_approval_sha256"],
            **{k: approval[k] for k in ("reviewer", "reviewed_at", "review_notes")},
        },
    )
    monkeypatch.setattr(live, "REPO", fixture)
    assert live.native_installed(fixture)
    assert live.validate_installed(registered, stage, sources, receipts, []) == 0
    assert not stage.exists()
