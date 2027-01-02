"""The audit must distinguish a verified fragment from missing evidence."""

import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/adhoc"))


def test_only_verified_whole_protein_fragments_are_reported_as_such():
    import audit_whole_protein_fragments as audit

    def entry(pid, flag=b""):
        return (b"ID   Test Reviewed;\nAC   " + pid + b";\nDT   01-JAN-2026, sequence version 1.\n"
                + flag + b"OX   NCBI_TaxID=123;\nSQ   SEQUENCE\n     MAAC")

    flag = b"DE   Flags: Precursor; Fragment;\n"
    raw = [entry(b"P11111", flag), entry(b"P22222"), entry(b"P33333", flag)]
    ref = dict(uniprot_release=audit.RELEASE, reviewed=True, sequence_version=1,
               sequence_length=4, sequence_sha256=hashlib.sha256(b"MAAC").hexdigest(),
               taxon_id="NCBITaxon:123")
    refs = {"UniProtKB:P" + str(n)*5: dict(ref) for n in range(1, 5)}
    refs["UniProtKB:P33333"]["sequence_sha256"] = "0"*64
    evidence = {i: dict(scope="WHOLE_PROTEIN", protein_id=pid, trait_id="T:1")
                for i, pid in enumerate(refs)}
    evidence[4] = dict(evidence[0], scope="LOCALIZED")
    evidence[5] = dict(evidence[0], trait_id="T:2")
    bindings = {i: {"record_path": f"{i}.yaml"} for i in evidence}
    assert list(audit.findings(raw, refs, evidence, bindings)) == [
        ("FRAGMENT", "0.yaml", "T:1", "UniProtKB:P11111"),
        ("UNVERIFIED", "2.yaml", "T:1", "UniProtKB:P33333"),
        ("UNVERIFIED", "3.yaml", "T:1", "UniProtKB:P44444"),
        ("FRAGMENT", "5.yaml", "T:2", "UniProtKB:P11111"),
    ]
