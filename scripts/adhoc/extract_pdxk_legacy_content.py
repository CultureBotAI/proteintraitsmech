"""Extract PDXK preflight source facts for #1393/#821, 2026-12-06.

Inputs are full native releases, checksum-pinned by the repo's content gate, and
the three records in the isolated rehearsal. Output is attributed JSON for the
single PANTHER family and its integrating InterPro entry. The InterPro abstract
already retained by the family record is represented by its SHA-256.
"""

import argparse
import json
from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from pdxk_fixture_content_gate import projection  # noqa: E402
from pdxk_fixture_promotion import TARGET_RECORDS  # noqa: E402
from uniprot_record_content_gate import SourceConfig  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    config = SourceConfig(
        interpro_xml=args.raw_root / "interpro/interpro.xml.gz",
        panther_classifications=args.raw_root / "panther/PANTHER19.0_HMM_classifications",
    )
    records = [yaml.safe_load((ROOT / name).read_bytes()) for name in sorted(TARGET_RECORDS)]
    payload = projection(records, config)
    args.out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
