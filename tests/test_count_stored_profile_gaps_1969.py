"""PTM #1969, 2026-12-29. Synthetic trait-level accounting and receipt integrity tests."""

from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))
import count_stored_profile_gaps_1969 as scope  # noqa: E402


def row(trait, *ids):
    return dict(source="S", trait_id=trait, matches=[
        dict(protein_id=pid, profile=True, stored=True) for pid in ids
    ])


def test_reservations_and_mixed_taxa_count_at_most_once():
    refs = dict(y="NCBITaxon:559292", a="NCBITaxon:3702", o="other", b="NCBITaxon:3702")
    data = [row("closed", "y"), row("blocked", "b"), row("open", "o", "y", "y", "a"),
            row("elsewhere", "b", "o"), row("also", "b", "a"), row("missing", "m")]
    assert scope.summarize(data, refs, {"closed"}, {"b"}) == {
        "S": dict(stored=6, reserved_trait=1, no_remaining_reference=2,
                  yeast_or_arabidopsis=2, other_taxa_only=1)
    }


def test_split_flags_and_repeated_traits():
    item = row("split", "a", "b")
    item["matches"][0]["stored"] = False
    item["matches"][1]["profile"] = False
    assert scope.summarize([item], {}, set(), set()) == {}
    with pytest.raises(ValueError, match="duplicate trait"):
        scope.summarize([item, item], {}, set(), set())


def test_changed_source_fails(tmp_path):
    source = tmp_path / "metadata"
    source.write_bytes(b"data")
    digest = scope.sha256(b"data").hexdigest()
    assert scope.pinned(source, digest) == b"data"
    source.write_bytes(b"altered")
    with pytest.raises(ValueError, match="changed input"):
        scope.pinned(source, digest)


def test_all_visits_reserved_and_control_required(tmp_path, monkeypatch):
    def save(name, data):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return scope.sha256(data).hexdigest()

    registry = save("data/grounding/protein_registry.jsonl",
                    b'{"protein_id":"a","taxon_id":"NCBITaxon:3702","reviewed":true,"uniprot_release":"2026_03"}\n')
    pins = {}
    for stage, rows in (("control", [row("other", "a")]),
                        ("full", [row("other", "a"), row("selected", "b"), row("old", "c")])):
        index = dict(base="test", stage=stage, rows=rows, registry_sha256=registry, counts={"match": len(rows)},
                     stored_profile_traits=len(rows), stored_by_source={"S": len(rows)})
        pins[stage + ".json"] = save(f"inventory/{stage}.json", scope.encoded(index))
    files = {"proposal.json": scope.encoded([dict(trait_id="selected", protein_id="a")]),
             "excluded-traits.txt": b"old\n", "avoided-carriers.txt": b"z\n"}
    plan = dict(base="test", index_sha256=pins,
                files={name: save("preflight/plan/" + name, data) for name, data in files.items()})
    monkeypatch.setattr(scope, "ROOT", tmp_path)
    monkeypatch.setattr(scope, "PLAN", save("preflight/plan/plan.json", scope.encoded(plan)))
    with pytest.raises(ValueError, match="control mismatch"):
        scope.report(tmp_path, "full", "0" * 64)
    digest = scope.sha256(scope.encoded(scope.report(tmp_path, "control"))).hexdigest()
    assert scope.report(tmp_path, "full", digest)["totals"] == dict(
        stored=3, reserved_trait=2, no_remaining_reference=1)
    save("preflight/plan/avoided-carriers.txt", b"")
    with pytest.raises(ValueError, match="changed input"):
        scope.report(tmp_path, "full", digest)
