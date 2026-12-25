"""Exercise the #1884 identity-only installation without private release files."""

from hashlib import sha256
import json
from pathlib import Path
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/adhoc"))
import link_model_organism_examples as links  # noqa: E402


@pytest.fixture
def cohort(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    registry = root / links.REGISTRY
    registry.parent.mkdir(parents=True)
    registry.write_bytes(b"registry fixture")
    rows = []
    # A protein can be accepted on one trait and held on another.
    for trait in (links.CONTROL[0], "Pfam:PF00001"):
        name = "interpro" if trait.startswith("InterPro") else "pfam"
        path = root / "data/traits/sequence/domain" / name / "fixture.yaml"
        path.parent.mkdir(parents=True)
        original = (f"identifier: {trait}\ncanonical_examples:\n"
                    f"  - protein_id: {links.CONTROL[1]}\n"
                    f"    family_classifications: [{links.CONTROL[0]}]\n"
                    "    source: SWISSPROT_PROFILE\n").encode()
        path.write_bytes(original)
        rows.append({"trait_id": trait, "protein_id": links.CONTROL[1],
                     "path": str(path.relative_to(root)), "record_sha256": sha256(original).hexdigest(),
                     "status": "verified_identity" if name == "interpro" else "held",
                     "uniprot_release": "2026_03", "sequence_version": 2, "sequence_sha256": "a" * 64})
    ledger = root / "private.json"
    ledger.write_text(json.dumps({"commit": links.BASE, "rows": rows,
                                  "registry_sha256": sha256(registry.read_bytes()).hexdigest()}))
    monkeypatch.setattr(links, "LEDGER", sha256(ledger.read_bytes()).hexdigest())
    return root, ledger, root / rows[0]["path"], root / rows[1]["path"]


def test_control_install_and_full_replay(cohort, monkeypatch):
    root, ledger, target, held = cohort
    before, untouched = target.read_bytes(), held.read_bytes()
    plan = links.reconcile(root, ledger)
    assert plan["before"] == {"eligible": 1, "held": 1}
    assert plan["applied"] is None and target.read_bytes() == before
    # Isolate the schema validator for the deliberately minimal fixture.
    import record_io
    monkeypatch.setattr(record_io, "validate_record_candidate", lambda *args: None)
    receipt = links.reconcile(root, ledger, control=True, apply=True)
    assert receipt["before"] == {"eligible": 1} and receipt["applied"]["count"] == 1
    changed = yaml.safe_load(target.read_bytes())
    for key in links.PIN_FIELDS:
        assert changed["canonical_examples"][0].pop(key) == plan["rows"][0]["pins"][key]
    assert changed == yaml.safe_load(before)
    monkeypatch.setattr(links.subprocess, "check_output", lambda *a, **kw: before)
    replay = links.reconcile(root, ledger, apply=True)
    assert replay["before"] == {"already_linked": 1, "held": 1}
    assert replay["applied"]["count"] == 0 and held.read_bytes() == untouched
    target.write_bytes(target.read_bytes() + b"# unexpected edit\n")
    with pytest.raises(ValueError, match="unexpected record change"):
        links.reconcile(root, ledger, apply=True)


@pytest.mark.parametrize("which,reason", [
    ("ledger", "exact private"), ("registry", "registry differs"), ("held", "held record changed")
])
def test_refuse_drift_before_any_write(cohort, which, reason):
    root, ledger, target, held = cohort
    original = target.read_bytes()
    changed = {"ledger": ledger, "registry": root / links.REGISTRY, "held": held}[which]
    changed.write_bytes(changed.read_bytes() + b" ")
    with pytest.raises(ValueError, match=reason):
        links.reconcile(root, ledger, apply=True)
    assert target.read_bytes() == original


def test_relative_or_aliased_checkout_root(cohort, monkeypatch):
    root, ledger, *_ = cohort
    expected = links.reconcile(root, ledger)
    monkeypatch.chdir(root)
    assert links.reconcile(Path("."), ledger) == expected
    alias = root / "alias"
    alias.symlink_to(root, target_is_directory=True)
    assert links.reconcile(alias, ledger) == expected


def test_registry_symlink_still_rejected(cohort):
    root, ledger, target, _ = cohort
    registry = root / links.REGISTRY
    registry.symlink_to(registry.rename(root / "copy.jsonl"))
    original = target.read_bytes()
    with pytest.raises(ValueError, match="registry differs"):
        links.reconcile(root, ledger, apply=True)
    assert target.read_bytes() == original


def test_require_canonical_relative_record_names(cohort):
    root, ledger, target, _ = cohort
    row = json.loads(ledger.read_bytes())["rows"][0]
    for name in (str(target), "./" + row["path"], row["path"].replace("data/", "data//")):
        with pytest.raises(ValueError, match="unexpected record path"):
            links.preflight(root, {**row, "path": name})


def test_reject_symlink_even_if_contents_match(cohort):
    root, ledger, target, held = cohort
    real = held.rename(root / "elsewhere.yaml")
    held.symlink_to(real)
    original = target.read_bytes()
    with pytest.raises(ValueError, match="unexpected record path"):
        links.reconcile(root, ledger, apply=True)
    assert target.read_bytes() == original
