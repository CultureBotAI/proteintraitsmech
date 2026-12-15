"""Extract the three native controls for #1788 from frozen Pfam and Swiss-Prot (2026-12-15).

Inputs: the complete Pfam-A 38.2 HMM and Swiss-Prot 2026_03 FASTA gzip files.
Output: the two archive models, their HMMER serializations and three original FASTA records.
"""

import argparse
import gzip
from pathlib import Path
import subprocess

from run_enolase_specificity_panel import PFAM_SHA256, model_records, profile_header
from verify_plant_carbon_evidence import HASHES, check, digest, verified_stream

# For each accession, the original Pfam record and its hmmfetch 3.4 serialization.
MODELS = {
    "PF06596.17": (
        "c130b2990623ba1e817324b6b2aa3f658918e552437e8f99b68b7ed8d5cb258d",
        "b335c296a6ce2e2cf2616387384c4b26eb926abff68e10a298d1308e8af0ee36",
    ),
    "PF08041.17": (
        "dedad630ad796f8dd811b9aae83dc94277084828f0215f7ff94a61c80222ac7f",
        "451efc6cb010543b2ea6bcef5a14dedbe1dfb2491a1ad810e0532f9af62218d1",
    ),
}
FASTAS = {
    "P51197": "0e40735ed076e8653151a8236414af36c211910ea4336ca518ad87bffb2f5c6d",
    "P51275": "b057bebad54ec7875daa589b790330f0e1efa92e1e59b670f2090cdd649487c5",
    "Q42496": "6947b8fab3b5c803a7891b89689509d12bb4279bcc419fe314adc966e0cd2c41",
}


def inputs(pfam_gz, fasta_gz, hmmfetch):
    found = {}
    archived = {}
    with verified_stream(pfam_gz, PFAM_SHA256) as raw, gzip.open(raw, "rb") as stream:
        for profile in model_records(stream):
            acc = profile_header(profile.split(b"\nHMM ", 1)[0], "ACC")
            if acc in MODELS:
                check(acc not in found, f"{acc}: duplicate model")
                archived_sha, native_sha = MODELS[acc]
                check(digest(profile) == archived_sha, f"{acc}: unexpected archived record")
                native = subprocess.run([str(hmmfetch), "-", acc], input=profile,
                                        stdout=subprocess.PIPE, check=True).stdout
                check(digest(native) == native_sha, f"{acc}: unexpected hmmfetch serialization")
                found[acc] = native
                archived[acc] = profile
    check(found.keys() == MODELS.keys(), "incomplete frozen model selection")

    records = {}
    selected = None
    with verified_stream(fasta_gz, HASHES["fasta"]) as raw, gzip.open(raw, "rb") as stream:
        for line in stream:
            if line.startswith(b">"):
                prefix, accession, _ = line.split(b"|", 2)
                accession = accession.decode("ascii")
                selected = accession if accession in FASTAS else None
                if selected:
                    check(prefix == b">sp" and selected not in records, f"{selected}: FASTA identity")
                    records[selected] = bytearray()
            if selected:
                records[selected].extend(line)
    check(records.keys() == FASTAS.keys(), "incomplete frozen sequence selection")
    for accession, data in records.items():
        check(digest(data) == FASTAS[accession], f"{accession}: unexpected FASTA record")
    return {**{acc + ".hmm": data for acc, data in found.items()},
            **{acc + ".archive.hmm": data for acc, data in archived.items()},
            **{acc + ".fasta": data for acc, data in records.items()}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("pfam", "fasta", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--hmmfetch", default="hmmfetch")
    args = parser.parse_args()
    files = inputs(args.pfam, args.fasta, args.hmmfetch)
    args.output.mkdir()
    for name, contents in sorted(files.items()):
        (args.output / name).write_bytes(contents)
        print(digest(contents), name)
