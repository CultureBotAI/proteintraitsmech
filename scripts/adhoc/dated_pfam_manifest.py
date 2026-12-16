"""Read reviewed UniProt captures and their historical PTM targets for #1630 (2026-12-13).

Input is the committed JSON manifest. Output is an accession-indexed capture
table and a trait-indexed target table for the one-trait reconciliation command.
"""

from dataclasses import dataclass, fields
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
import json
from pathlib import Path
import re


MANIFEST = Path(__file__).resolve().parents[2] / "data/provenance/dated_uniprot_pfam_manifest.json"


@dataclass(frozen=True)
class Capture:
    accession: str
    retrieved_at: str
    http_date: str
    entry_version: int
    sequence_version: int
    length: int
    sequence_sha256: str
    body_sha256: str
    headers_sha256: str

    @property
    def protein_id(self):
        return f"UniProtKB:{self.accession}"


@dataclass(frozen=True)
class Target:
    accession: str
    base: str
    path: str
    blob: str
    sha256: str


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate manifest key {key!r}")
        result[key] = value
    return result


def _keys(obj, expected, label):
    if not isinstance(obj, dict) or set(obj) != expected:
        raise ValueError(f"{label}: expected fields {sorted(expected)}")


def _pattern(value, pattern, label):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError(f"{label}: invalid value {value!r}")


def _capture(accession, row):
    _pattern(accession, r"[OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2}",
             "canonical UniProt accession")
    _keys(row, {field.name for field in fields(Capture)} - {"accession"}, accession)
    for field in ("entry_version", "sequence_version", "length"):
        if type(row[field]) is not int or row[field] < 1:
            raise ValueError(f"{accession}: {field} must be a positive integer")
    for field in ("sequence_sha256", "body_sha256", "headers_sha256"):
        _pattern(row[field], r"[0-9a-f]{64}", f"{accession} {field}")
    if not isinstance(row["retrieved_at"], str) or not isinstance(row["http_date"], str):
        raise ValueError(f"{accession}: expected UTC acquisition and HTTP dates")
    try:
        retrieved = datetime.strptime(row["retrieved_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        http = parsedate_to_datetime(row["http_date"])
        if (retrieved.isoformat().replace("+00:00", "Z") != row["retrieved_at"]
                or format_datetime(http, usegmt=True) != row["http_date"]):
            raise ValueError("noncanonical timestamp")
    except (TypeError, ValueError, IndexError) as exc:
        raise ValueError(f"{accession}: expected UTC acquisition and HTTP dates") from exc
    return Capture(accession=accession, **row)


def _target(trait, row, captures):
    _pattern(trait, r"Pfam:PF[0-9]{5}", "Pfam trait ID")
    _keys(row, {field.name for field in fields(Target)}, trait)
    if not isinstance(row["accession"], str) or row["accession"] not in captures:
        raise ValueError(f"{trait}: target requires a known capture accession")
    for field in ("base", "blob"):
        _pattern(row[field], r"[0-9a-f]{40}", f"{trait} {field}")
    _pattern(row["sha256"], r"[0-9a-f]{64}", f"{trait} sha256")
    family = trait.removeprefix("Pfam:").lower()
    _pattern(row["path"], rf"data/traits/sequence/[a-z0-9_]+/pfam/[a-z0-9][a-z0-9_.-]*-{family}\.yaml",
             f"{trait} historical record path")
    return Target(**row)


def load_manifest(path=MANIFEST):
    """Validate the entire inventory before selecting a capture or target."""
    manifest = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object)
    _keys(manifest, {"version", "captures", "targets"}, "dated Pfam manifest")
    if type(manifest["version"]) is not int or manifest["version"] != 1:
        raise ValueError("unsupported dated Pfam manifest version")
    for name in ("captures", "targets"):
        if not isinstance(manifest[name], dict) or not manifest[name]:
            raise ValueError(f"manifest {name} must be a nonempty object")
    captures = {acc: _capture(acc, row) for acc, row in manifest["captures"].items()}
    targets = {trait: _target(trait, row, captures) for trait, row in manifest["targets"].items()}
    if set(captures) != {target.accession for target in targets.values()}:
        raise ValueError("each capture must have at least one target")
    return captures, targets
