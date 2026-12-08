"""Native review projection and destination guards for the isolated promoter canary."""

import csv
import io
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ground_uniprot_examples as ground  # noqa: E402
from pdxk_fixture_promotion import check_fixture_destination, verify_review  # noqa: E402


@pytest.fixture
def test_review():
    row = {
        "candidate_id": "synthetic-pdxk-review",
        "resolution_digest": "0" * 64,
        "qualification_status": "QUALIFIED",
        "trait_id": "test:trait",
        "protein_id": "test:protein",
        "intervals": [{"start": 22, "end": 22}],
    }
    text = ground.render_review_tsv([row], interpro={})
    (approval,) = csv.DictReader(io.StringIO(text), delimiter="\t")
    approval.update(
        decision="APPROVED",
        reviewer="AUTOMATED TEST FIXTURE ONLY",
        reviewed_at="2026-12-06",
        review_notes="Synthetic fixture.",
    )
    return row, approval


def as_tsv(rows):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def test_native_approval_projection_accepts_exact_review(test_review):
    row, approval = test_review
    verify_review(row, approval, as_tsv([approval]))


@pytest.mark.parametrize(
    "change",
    [
        {"protein_id": "test:foreign"},
        {"trait_id": "test:foreign"},
        {"intervals": "[]"},
        {"candidate_id": "foreign"},
        {"resolution_digest": "1" * 64},
        {"reviewer": ""},
        {"reviewed_at": "2026-02-31"},
        {"decision": "SKIP"},
        {"bogus_column": "hidden"},
    ],
)
def test_fixture_rejects_edited_review_science_or_missing_approval(test_review, change):
    row, approval = test_review
    forged = {**approval, **change}
    with pytest.raises(ValueError):
        verify_review(row, forged, as_tsv([forged]))


def test_fixture_rejects_extra_rows_and_changed_headings(test_review):
    row, approval = test_review
    for raw in (
        as_tsv([approval, approval]),
        as_tsv([approval]).replace(b"reviewer", b"approver", 1),
    ):
        with pytest.raises(ValueError, match="differs"):
            verify_review(row, approval, raw)


def test_native_destination_guard_refuses_active_git_checkout():
    args = SimpleNamespace(pdxk_fixture_root=ROOT, pdxk_source_root=ROOT, pdxk_receipt_root=ROOT)
    with pytest.raises(ValueError, match="non-Git fixture"):
        check_fixture_destination(args, {})


def test_promoter_checks_external_approval_digest_before_any_fallback(
    tmp_path, test_review, capsys, monkeypatch
):
    import hashlib
    import json

    import qualifying_resolution

    row, approval = test_review
    ledger = tmp_path / "resolved.jsonl"
    ledger.write_text(json.dumps(row) + "\n")
    approved = tmp_path / "fixture-approved.tsv"
    raw = as_tsv([approval])
    approved.write_bytes(raw)
    trusted = hashlib.sha256(raw).hexdigest()

    captured, image, digest = ground._read_approvals(approved, expected_sha256=trusted)
    assert image == raw and digest == trusted and captured[row["candidate_id"]] == approval

    # A supplied bad pin must fail even if a decision could be found in a register.
    monkeypatch.setattr(
        qualifying_resolution,
        "_registered_approval",
        lambda *_: pytest.fail("registration fallback"),
    )
    args = ["promote", "--resolved", str(ledger), "--approved", str(approved), "--approved-sha256"]
    assert ground.main([*args, "0" * 64]) == 2
    assert "--approved-sha256 does not match" in capsys.readouterr().err
    assert approved.read_bytes() == raw
    args[4] = str(tmp_path / "missing.tsv")
    assert ground.main([*args, trusted]) == 2
    assert "explicit approval TSV does not exist" in capsys.readouterr().err
