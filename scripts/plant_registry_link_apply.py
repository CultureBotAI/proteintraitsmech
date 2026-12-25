"""Install verified legacy carrier sequence identities (#1569, #1623 and #1884).

The profile batch adds three identity fields. The separately dated API route
also cites its immutable observation receipt. Each write checks its original bytes.
"""

import hashlib
import json
from pathlib import Path
import re

import yaml

from record_io import write_validated_record


PIN_FIELDS = ("uniprot_release", "sequence_version", "sequence_sha256")
RECEIPT_REFERENCE = re.compile(
    r"https://api\.github\.com/repos/CultureBotAI/proteintraitsmech/git/blobs/[0-9a-f]{40}"
)


def has_membership(values, trait):
    """Membership needs the exact identifier in a structured list of identifiers."""
    return isinstance(values, list) and all(isinstance(v, str) for v in values) and trait in values


def render_link(before, trait, protein, pins):
    """Render only the three registry identity fields for the original batch."""
    return _render_link(before, trait, protein, pins, reference=None)


def render_dated_api_link(before, trait, protein, pins, reference):
    """Render a frozen registry identity and the independently dated API receipt."""
    if not isinstance(reference, str) or not RECEIPT_REFERENCE.fullmatch(reference):
        raise ValueError(f"{trait}: expected an immutable PTM receipt blob URL")
    if not re.fullmatch(r"Pfam:PF[0-9]{5}", trait):
        raise ValueError(f"{trait}: expected an exact Pfam identifier")
    return _render_link(before, trait, protein, pins, reference=reference)


def _render_link(before, trait, protein, pins, reference):
    record = yaml.safe_load(before)
    if record["identifier"] != trait or set(pins) != set(PIN_FIELDS):
        raise ValueError(f"{trait}: record or sequence identity fields differ")
    if (not isinstance(pins["uniprot_release"], str)
            or not re.fullmatch(r"[0-9]{4}_[0-9]{2}", pins["uniprot_release"])
            or type(pins["sequence_version"]) is not int or pins["sequence_version"] < 1
            or not isinstance(pins["sequence_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", pins["sequence_sha256"])):
        raise ValueError(f"{trait}: expected typed sequence pins")
    examples = [e for e in record["canonical_examples"] if e["protein_id"] == protein]
    if len(examples) != 1 or any(key in examples[0] for key in PIN_FIELDS):
        raise ValueError(f"{trait}: expected one accession-only example for {protein}")
    fields = {key: pins[key] for key in PIN_FIELDS}
    example = examples[0]
    source = "SWISSPROT_PROFILE" if reference is None else "UNIPROTKB_API"
    if (example.get("source") != source
            or example.get("qualification_status", "LEGACY_UNVERIFIED") != "LEGACY_UNVERIFIED"
            or not has_membership(example.get("family_classifications"), trait)
            or any(key in example for key in ("sequence", "features", "trait_occurrences"))
            or (reference is not None and "reference" in example)):
        kind = "a legacy profile" if reference is None else "an uncited legacy API"
        raise ValueError(f"{trait}: expected {kind} family example for {protein}")
    if reference is not None:
        fields["reference"] = reference

    original = before.decode("utf-8")
    markers = list(re.finditer(
        rf"^(?P<indent>  |)- protein_id: {re.escape(protein)}(?P<newline>\r?\n)", original, re.M
    ))
    if len(markers) != 1:
        raise ValueError(f"{trait}: ambiguous YAML location for {protein}")
    marker = markers[0]
    indent = marker["indent"] + "  "
    additions = "".join(f"{indent}{key}: {json.dumps(value)}{marker['newline']}" for key, value in fields.items())
    changed = original[:marker.end()] + additions + original[marker.end():]
    examples[0].update(fields)
    if yaml.safe_load(changed) != record:
        raise ValueError(f"{trait}: change differs from the verified fields")
    return changed


def _install(path, before, text):
    if path.absolute() != path.resolve() or not path.is_file():
        raise ValueError(f"{path}: expected a regular record path")
    write_validated_record(path, text, expected_bytes=before)
    after = path.read_bytes()
    if after != text.encode("utf-8"):
        raise ValueError(f"{path}: installed bytes differ from the verified edit")
    return hashlib.sha256(after).hexdigest()


def apply_dated_api_link(path, before, trait, protein, pins, reference):
    """Install the checked four-field change once and return its post-image SHA-256."""
    text = render_dated_api_link(before, trait, protein, pins, reference)
    path = Path(path)
    if (path.parts[-6:-3] != ("data", "traits", "sequence") or path.parent.name != "pfam"
            or not path.name.endswith("-" + trait.split(":")[1].lower() + ".yaml")):
        raise ValueError(f"{trait}: expected the corresponding sequence-axis Pfam record")
    return _install(path, before, text)


def apply_eligible(rows, root):
    """Preflight all eligible records. A fresh batch replay skips any completed links."""
    changes = {}
    for row in rows:
        if row["status"] != "eligible":
            continue
        trait, protein = row["trait_id"], row["protein_id"]
        relative = Path(row["record_path"])
        path = (root / relative).absolute()
        if (relative.is_absolute() or path != path.resolve() or not path.is_file()
                or not path.is_relative_to((root / "data/traits/sequence").resolve()) or path in changes):
            raise ValueError(f"{trait}: unexpected or repeated record path")
        before = path.read_bytes()
        if hashlib.sha256(before).hexdigest() != row["record_sha256"]:
            raise ValueError(f"{trait}: record changed after verification")
        text = render_link(before, trait, protein, row["pins"])
        changes[path] = (before, text, trait, protein)

    installed = []
    for path, (before, text, trait, protein) in changes.items():
        installed.append({"trait_id": trait, "protein_id": protein,
                          "record_sha256": _install(path, before, text)})
    return {"count": len(installed), "rows": installed}
