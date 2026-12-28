"""PTM after #1947, 2026-12-28. Synthetic worker checks with no downloads or native calls."""

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
sys.path.insert(0, str(ROOT / "tests"))
import m5_pfam_private_20261228 as pfam  # noqa: E402
import m5_registry_round_20261228 as registry  # noqa: E402
from test_m5_filtered_role_review import PID, make_case  # noqa: E402


def test_bind_provisional_note_to_full_entry_and_role(monkeypatch):
    entry = make_case("A component of a synthetic compartment.")["sources"][3][PID]
    monkeypatch.setattr("builtins.input", lambda _: "hold The description lacks specific support.")
    note, reason = registry.note(PID, "test", entry, {}, {}, True)
    assert not reason and note["decision"] == "hold" and note["review"] == "provisional_AI"
    assert "synthetic compartment" not in str(note)
    assert registry.note(PID, "test", entry, {PID: note}, {}, False) == (note, "")
    with pytest.raises(ValueError, match="note drift"):
        registry.note(PID, "test", entry.replace(b"component", b"member"), {PID: note}, {}, False)
    with pytest.raises(ValueError, match="note drift"):
        registry.note(PID, "different", entry, {PID: note}, {}, False)
    with pytest.raises(ValueError, match="unreviewed"):
        registry.note(PID, "test", entry, {}, {}, False)


def test_classification_review_is_separate_from_missing_function():
    assert registry.context(make_case()["sources"][3][PID]) == (None, "missing_function_context")
    alternative = make_case("A component.", "Included in a viral complex.")["sources"][3][PID]
    assert registry.context(alternative)[0] is None


def test_require_exact_positive_control(monkeypatch):
    control = {"model": "PF30011.1", "protein_id": "UniProtKB:Q07541",
               "alignment_from": 1, "alignment_to": 149}

    def verify_model(model, plan_sha):
        return {"model": model["id"], "hits": model["hits"], "no_hit": model["misses"]}

    monkeypatch.setattr(pfam, "verify_model", verify_model)
    model = {"id": "PF30011.1", "targets": ["one"], "hits": [control], "misses": []}
    other = {"id": "dummy", "targets": ["two"], "hits": [], "misses": ["two"]}
    result = pfam.verify([model, other], "plan")
    assert result["hit_traits"] == result["hit_pairs"] == result["no_hit_pairs"] == 1
    assert result["state"] == "VERIFIED_PRIVATE"
    for hits in ([], [control, control], [{**control, "alignment_from": 2}],
                 [{**control, "protein_id": "another"}]):
        with pytest.raises(ValueError, match="canary failed"):
            pfam.verify([{**model, "hits": hits}], "plan")
    with pytest.raises(ValueError, match="coverage"):
        pfam.verify([model, {**other, "misses": []}], "plan")


def test_private_receipts_never_replace_existing_data(tmp_path):
    destination = tmp_path / "receipt.json"
    original = pfam.save(destination, b"first")
    assert pfam.save(destination, b"first", repeat=True) == original
    with pytest.raises(ValueError, match="readback"):
        pfam.save(destination, b"second", repeat=True)
    assert destination.read_bytes() == b"first"


def test_history_without_external_search_includes_ignored_ledgers(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", "")
    ledger = tmp_path / ".private/ready-local-review-002-s1of3.resolved.jsonl"
    ledger.parent.mkdir()
    (tmp_path / ".gitignore").write_text(".private/\n")
    ledger.write_text("{}\n")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git/decisions.tsv").write_text("PF30011\n")
    (tmp_path / "review.jsonl").symlink_to(tmp_path / ".git/decisions.tsv")
    assert pfam.review_files(tmp_path) == [b"./.private/" + ledger.name.encode()]
    other = ledger.parent / "decisions.tsv"
    other.write_bytes(b"header\nprior\tpf30011.1\n")
    with pytest.raises(ValueError, match="review history match"):
        pfam.review_files(tmp_path)


def test_history_does_not_treat_unavailable_inputs_as_zero_matches(tmp_path):
    with pytest.raises(FileNotFoundError):
        pfam.review_files(tmp_path / "missing")
    with pytest.raises(ValueError, match="history unavailable"):
        pfam.review_files(tmp_path)
