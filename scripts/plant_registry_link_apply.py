"""Install verified Arabidopsis carrier sequence identities for the #1569 batch (2026-12-12).

The batch entry point passes its freshly verified rows in memory. Changes are limited
to three identity fields on existing examples. Each write checks its original bytes.
"""

import hashlib
import json

import yaml

from record_io import write_validated_record


PIN_FIELDS = ("uniprot_release", "sequence_version", "sequence_sha256")


def render_link(before, trait, protein, pins):
    """Return the exact, schema-preserving text change on one accession-only example."""
    record = yaml.safe_load(before)
    if record["identifier"] != trait or set(pins) != set(PIN_FIELDS):
        raise ValueError(f"{trait}: record or sequence identity fields differ")
    examples = [e for e in record["canonical_examples"] if e["protein_id"] == protein]
    if len(examples) != 1 or any(key in examples[0] for key in PIN_FIELDS):
        raise ValueError(f"{trait}: expected one accession-only example for {protein}")
    original = before.decode("utf-8")
    marker = f"  - protein_id: {protein}\n"
    if original.count(marker) != 1:
        raise ValueError(f"{trait}: ambiguous YAML location for {protein}")
    examples[0].update(pins)
    additions = "".join(f"    {k}: {json.dumps(pins[k])}\n" for k in PIN_FIELDS)
    changed = original.replace(marker, marker + additions)
    if yaml.safe_load(changed) != record:
        raise ValueError(f"{trait}: change differs from the verified sequence-link fields")
    return changed


def apply_eligible(rows, root):
    """Preflight all eligible records. A fresh batch replay skips any completed links."""
    changes = {}
    for row in rows:
        if row["status"] != "eligible":
            continue
        trait, protein = row["trait_id"], row["protein_id"]
        path = (root / row["record_path"]).resolve()
        if not path.is_relative_to((root / "data/traits/sequence").resolve()) or path in changes:
            raise ValueError(f"{trait}: unexpected or repeated record path")
        before = path.read_bytes()
        if hashlib.sha256(before).hexdigest() != row["record_sha256"]:
            raise ValueError(f"{trait}: record changed after verification")
        text = render_link(before, trait, protein, row["pins"])
        changes[path] = (before, text, trait, protein)

    installed = []
    for path, (before, text, trait, protein) in changes.items():
        write_validated_record(path, text, expected_bytes=before)
        after = path.read_bytes()
        if after != text.encode("utf-8"):
            raise ValueError(f"{trait}: installed bytes differ from the verified edit")
        installed.append({"trait_id": trait, "protein_id": protein,
                          "record_sha256": hashlib.sha256(after).hexdigest()})
    return {"count": len(installed), "rows": installed}
