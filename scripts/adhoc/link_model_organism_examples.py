"""Link existing model-organism examples from the #1884 replay, 2026-12-24.

Input is the exact private preview on the merged registry revision. Emit a
private JSON receipt. Only --apply delegates changes to the registered writer.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from plant_registry_link_apply import PIN_FIELDS, apply_eligible, render_link  # noqa: E402

BASE = "43bcadc0d42e1f1b1f6c8e33c3294fe9cd528072"
LEDGER = "63053350227602f6553e85197e072ef511d4c04b9c2ef63f5365af96d22b53e6"
CONTROL = ("InterPro:IPR000261", "UniProtKB:P32521")
REGISTRY = "data/grounding/protein_registry.jsonl"


def checked_input(root, ledger):
    # Bind all selected pairs, source hashes, original record bytes and holds.
    raw = ledger.read_bytes()
    if sha256(raw).hexdigest() != LEDGER:
        raise ValueError("expected the exact private #1884 replay on the merged registry")
    cohort = json.loads(raw)
    if cohort["commit"] != BASE:
        raise ValueError("incorrect input revision")
    registry = root / REGISTRY
    if registry.resolve() != registry or sha256(registry.read_bytes()).hexdigest() != cohort["registry_sha256"]:
        raise ValueError("registry differs from the verified snapshot")
    return cohort["rows"]


def preflight(root, row):
    trait, protein = row["trait_id"], row["protein_id"]
    relative = Path(row["path"])
    path = root / relative
    if (relative.is_absolute() or relative.as_posix() != row["path"]
            or path.resolve() != path or not path.is_file()
            or not path.is_relative_to(root / "data/traits/sequence")):
        raise ValueError(f"{trait}: unexpected record path")
    current = path.read_bytes()
    original = sha256(current).hexdigest() == row["record_sha256"]
    if row["status"] == "held":
        if not original:
            raise ValueError(f"{trait}: held record changed")
        return {"trait_id": trait, "protein_id": protein, "status": "held"}
    if row["status"] != "verified_identity":
        raise ValueError(f"{trait}: unknown disposition")
    # Recover an already installed link only when the entire post-image is exact.
    before = current if original else subprocess.check_output(
        ["git", "--no-replace-objects", "cat-file", "blob", f"{BASE}:{row['path']}"], cwd=root
    )
    if sha256(before).hexdigest() != row["record_sha256"]:
        raise ValueError(f"{trait}: incorrect original bytes")
    pins = {key: row[key] for key in PIN_FIELDS}
    after = render_link(before, trait, protein, pins).encode()
    if not original and current != after:
        raise ValueError(f"{trait}: unexpected record change")
    return {"trait_id": trait, "protein_id": protein, "record_path": row["path"],
            "record_sha256": row["record_sha256"], "pins": pins,
            "expected_sha256": sha256(after).hexdigest(),
            "status": "eligible" if original else "already_linked"}


def reconcile(root, ledger, *, control=False, apply=False):
    # Only normalize the trusted checkout boundary. Paths inside must be literal.
    root = Path(root).resolve(strict=True)
    selected = checked_input(root, ledger)
    if control:
        selected = [r for r in selected if (r["trait_id"], r["protein_id"]) == CONTROL]
        if len(selected) != 1 or selected[0]["status"] != "verified_identity":
            raise ValueError("expected exactly one verified yeast control")
    rows = [preflight(root, r) for r in selected]
    installed = None
    if apply:
        installed = apply_eligible(rows, root)
        expected = [{"trait_id": r["trait_id"], "protein_id": r["protein_id"],
                     "record_sha256": r["expected_sha256"]} for r in rows if r["status"] == "eligible"]
        if installed["rows"] != expected:
            raise ValueError("installed records differ from reviewed changes")
    return {"base": BASE, "ledger_sha256": LEDGER, "control": control,
            "before": dict(Counter(r["status"] for r in rows)), "applied": installed, "rows": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--control", action="store_true", help="select the single yeast control")
    parser.add_argument("--apply", action="store_true", help="install verified, missing identity fields")
    args = parser.parse_args()
    print(json.dumps(reconcile(ROOT, args.ledger, control=args.control, apply=args.apply),
                     indent=2, sort_keys=True))
