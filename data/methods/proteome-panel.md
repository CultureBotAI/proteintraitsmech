# Swiss-Prot and eight reference proteomes

Use `unique.fasta` to search each distinct amino acid sequence once. Use
`targets.fasta` for one target per UniProtKB accession or explicit isoform ID.
The two target counts give different search spaces for statistical scoring.
Keep the input hash with each search. This is a discovery collection. The
[reviewed-only ISA selector](swiss-prot-pilot.md) has its own input contract.

## What is included

All inputs come from the UniProt Consortium's 2026_04 release, distributed under
[CC BY 4.0](https://www.uniprot.org/help/license). The baseline is the
[canonical Swiss-Prot FASTA](https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/complete/)
with 576,073 records. Each selected [reference proteome](https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/reference_proteomes/README)
contributes its primary protein FASTA and the additional isoform and variant
FASTA where supplied. The table counts source rows before merging. The final
column counts identifiers absent from Swiss-Prot.

| Organism | Proteome | Primary | Additional | New IDs |
| --- | --- | ---: | ---: | ---: |
| Human | UP000005640 | 20,652 | 265,365 | 265,603 |
| Mouse | UP000000589 | 21,872 | 215,508 | 220,101 |
| Maize | UP000007305 | 39,346 | 23,916 | 62,431 |
| Sorghum | UP000000768 | 34,043 | 7,370 | 41,276 |
| E. coli K-12 | UP000000625 | 4,403 | 23 | 23 |
| P. putida KT2440 | UP000000556 | 5,527 | 0 | 4,782 |
| S. cerevisiae S288c | UP000002311 | 6,066 | 32 | 31 |
| N. crassa 74-OR23-1A | UP000001805 | 9,759 | 507 | 9,285 |

The merge reconciled 50,857 repeated identifiers. It retained 1,179,605 distinct
identifiers, including 30,699 with explicit isoform suffixes. The
1,006,274 distinct sequences span 398,618,360 residues. Fragment records are
retained. The additional files include some ordinary accession IDs.

## Reproduce the collection

The sample commands use a private, ignored directory and a fresh destination for
each build. The plan runs offline. The fetch step reuses checked files and fetches
only missing inputs. The publisher's URLs rotate. If the checksums in
[download.yaml](../../download.yaml) no longer match, use the original pinned
files. A different release needs new source and count verification.

```sh
root=.temp/proteome-panel-2026_04
just proteome-panel plan "$root/inputs" --canary
just fetch-proteome-panel "$root/inputs" --canary
just proteome-panel build "$root/inputs" --canary --output "$root/pilot"
just proteome-panel verify "$root/inputs" --canary --output "$root/pilot"
```

Check the three input hashes and the pilot result of 576,104 identifiers for
Swiss-Prot plus yeast. Then run the complete panel.

```sh
just proteome-panel plan "$root/inputs"
just fetch-proteome-panel "$root/inputs"
just proteome-panel build "$root/inputs" --output "$root/full"
just proteome-panel verify "$root/inputs" --output "$root/full"
```

Verification rebuilds all outputs from the pinned inputs in temporary storage
and compares their bytes. Allow space for both copies during verification.

## Interpreting hits

The merger checks sequence, taxon, database and sequence version for repeated
IDs. It compares the full amino acid strings when selecting representatives,
preferring a Swiss-Prot baseline record, then a reviewed entry, then an ID
without an isoform suffix. Accession order breaks ties.

Use the `representative_id` column of `accessions.tsv` to recover the matching
`protein_id` values. Each row retains its own source files, taxon, database,
length and sequence digest. A blank version means UniProt omitted it from the
header. The `fragment` flag is set if any source marks the entry as a fragment.
Compare `fragment_files` with `source_files` for the individual observations.
For example, 14 maize IDs carry a marker only in Swiss-Prot. The absence of a
marker does not establish completeness. Keep isoform coordinates on that isoform.
Sequence equality does not
establish taxon-specific function or authorize a canonical example. The
collection builder writes no trait records, registry entries or ISA assertions.
