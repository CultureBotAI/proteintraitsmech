# Pfam data in historical NCBIfam records

The July 2026 ProteinTraitsMech import labeled every record from NCBI's PGAP table
“US Government public domain”. For records whose source was Pfam, the Pfam consortium
provides the family data under CC0 1.0. This correction applies to earlier YAML
downloads and to the corresponding browser and export data. PGAP contributes its own
annotations, PTM composes trait descriptions, and other sources retain their respective
terms for separately sourced material. [Original PTM import](https://github.com/CultureBotAI/proteintraitsmech/commit/f13d82c30479c85a99704384435759fbf6a21377)
· [Pfam release 38.2, section 12](https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/relnotes.txt)
· [Downloadable Pfam data](https://interpro-documentation.readthedocs.io/en/latest/license.html)
· [NCBI's account of PGAP family models](https://www.ncbi.nlm.nih.gov/genome/annotation_prok/evidence/)

## Identify a record

Look up the primary NCBIfam accession in the [historical PGAP–Pfam crosswalk](../data/provenance/pgap-pfam-members.tsv).
It lists the original versioned NCBI and Pfam identifiers for 19,444 rows with contributor
`EBI-EMBL` and a Pfam family accession in `source_identifier`. PTM primary IDs omit
the accession version and remain usable after a file or trait label is renamed.
The original table came from NCBI's rolling PGAP download. Its SHA-256 is
`972f910ac7c54c6373e286c0d96dee71f643f9abd576a019bcb05ec7f5834b7b`.

## The Spb1 record

PGAP model `NF023289.7` points to Pfam family `PF11861.14`. The Pfam 38.2
metadata identifies it as `DUF3381`, a domain. The PTM record retains that short
name as a synonym. Its label uses PGAP's product name, “ribosomal RNA
methyltransferase Spb1 domain-containing protein”. PTM combines that name with the
PGAP accession and family type in its definition. The PGAP row also supplies two
publication identifiers, which PTM records as DOI citations. The correction changes
the license and source attribution while retaining those citations and the original
definition. [PTM record](../data/traits/sequence/domain/ncbifam/ribosomal-rna-methyltransferase-spb1-domain-containing-protein-nf023289.yaml)
· [Pfam 38.2 metadata](https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/Pfam-A.hmm.dat.gz)
· [Release checksums](https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/md5_checksums)

## Replay the correction

Run the member repair in a dedicated checkout with the original PGAP table.
Use `--accession NF023289` to restrict it to the Spb1 record. The default reports
pending changes. Use `--check` to make pending changes return a nonzero status and
`--apply` to install verified record and receipt changes.

```sh
uv run python scripts/repair_tigrfams_attribution.py --cohort pfam --pgap-tsv /path/to/hmm_PGAP.tsv
```

To reproduce the crosswalk, inspect rights fields at the original import, the October
provenance tag and the pre-correction main commit, and compare the repaired records
with their original bytes, run the read-only audit from a checkout with those commits.
The exported TSV below is a local comparison copy.

```sh
uv run python scripts/adhoc/audit_pgap_pfam_history.py --pgap /path/to/hmm_PGAP.tsv \
  --history --verify-working --crosswalk .temp/pgap-pfam-members.tsv
cmp .temp/pgap-pfam-members.tsv data/provenance/pgap-pfam-members.tsv
```
