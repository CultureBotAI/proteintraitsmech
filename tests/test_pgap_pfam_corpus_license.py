"""Check the historical #1498 cohort offline, including renamed trait files."""

import csv
import hashlib
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from repair_tigrfams_attribution import inventory  # noqa: E402
from seed_ncbifam import member_terms  # noqa: E402


def test_pgap_pfam_records_keep_the_correct_source_family_and_terms():
    lookup = ROOT / "data/provenance/pgap-pfam-members.tsv"
    assert hashlib.sha256(lookup.read_bytes()).hexdigest() == (
        "8fa26e93a8edd000bd2aa3892eaf95d182c5c53d0828a9af565595bd31c41a0e"
    )
    with lookup.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    families = {row["ncbi_accession"].split(".")[0]: row["source_identifier"].split(".")[0]
                for row in rows}
    assert len(rows) == len(families) == 19444
    assert families["NF023289"] == "PF11861"
    paths = inventory(ROOT / "data/traits", set(families))
    errors = []
    for accession, path in paths.items():
        record = yaml.load(path.read_bytes(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        family = families[accession]
        license_tag, credit = member_terms(accession, "EBI-EMBL", family)
        if record.get("license") != license_tag or credit not in (record.get("source_attribution") or ""):
            errors.append(f"{accession} requires {license_tag} and the scoped credit to Pfam {family}")
    assert not errors, "\n".join(errors[:20])
