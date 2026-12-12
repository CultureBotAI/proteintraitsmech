# Selecting the Swiss-Prot ISA pilot cohort

Use the canonical reviewed FASTA member extracted from the numbered Swiss-Prot archive.
Verify the archive against the publisher's release manifest and record the SHA-256 of the
extracted FASTA member. The expected entry and residue counts below are the Swiss-Prot
2026_03 publisher totals. The selector also accepts a pinned subset with its own counts
for a single-record canary. [Release statistics](https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/knowledgebase/UniProtKB_SwissProt-relstat.html) · [Archive manifest](https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/knowledgebase/RELEASE.metalink)

~~~bash
just select-swiss-prot-pilot \
    --input uniprot_sprot.fasta.gz --input-sha256 "$member_sha256" \
    --release 2026_03 --expected-entries 575748 --expected-residues 209017843 \
    --size 10000 --output-dir reports/swiss-prot-pilot/2026_03
~~~

The selector ranks taxa and accessions by seeded SHA-256. It takes the highest-ranked
accession from each taxon in ranked taxon order, then the second accession from each
remaining taxon, until it reaches the requested size. This gives each taxon equal
opportunity in the first round. The cohort is suitable for testing the pipeline across
taxa. Estimating prevalence across Swiss-Prot requires a different sampling design.
Use the same seed and inputs to reproduce the selection. Final rows are ordered by
UniProt accession. The source must contain unique, reviewed canonical accessions with
taxon, sequence version and an amino acid sequence. Keep positive controls separate.

The output directory contains the PTM format protein_registry.jsonl, the corresponding
targets.fasta, a fragments.tsv flag per accession, and a manifest.json recording the
input digest, release, sampling parameters, source and cohort counts, length range and
all three result digests. The fragment flag follows the UniProt FASTA description suffix.
The command stages a verified copy of the source and an SQLite ranking database in
scratch space beside the output, then publishes the completed directory. Supply a fresh
output directory for each execution.

To project every accession, set the requested size equal to the verified input entry
count. The command streams all records in accession order. This mode uses the same
checks and files and skips the sampling sort.

The single-entry canary can be reproduced directly from the verified FASTA in Bash.
The recorded digest is for the extracted, uncompressed record.

~~~bash
set -euo pipefail
gzip -dc uniprot_sprot.fasta.gz | rg --no-filename -o -U \
    '^>sp\|O77206\|[^\n]*\n[A-Z]+(?:\n[A-Z]+)*' > O77206.release.fasta
just select-swiss-prot-pilot \
    --source-scope control --input O77206.release.fasta \
    --input-sha256 a92b37165ccc002665f75c402d82ea199a6292109fceb371a5a68351cf9f6106 \
    --release 2026_03 --expected-entries 1 --expected-residues 1241 \
    --size 1 --output-dir reports/swiss-prot-pilot/canary
~~~

The CLI requires a registered digest and entry/residue counts for the named release and
source scope. The default scope is the complete release FASTA. Use control scope for
registered subsets, whose pins are tied to the release from which they were extracted.
The second control uses the same extraction expression with accession alternation
`(O77206|P06733)` and contains 1,675 residues across two entries. Each manifest records
whether the output contains all of its input. Complete projections use accession order
and have a null seed. A complete projection of a control retains control scope.
