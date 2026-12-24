# Algal Pfam matches from frozen InterPro 110.0

A release-indexed query found two reviewed algal protein candidates for the empty PetM trait, PF08041. InterPro 110.0, Pfam 38.2 and Swiss-Prot 2026_03 agree on the accessions, taxon, protein length and family. The row groups record the alignment positions on each full protein sequence. M5 independently reproduced all three alignment intervals below with HMMER 3.4 and the Pfam gathering thresholds. PsbX was the existing positive control. [InterPro release notes](https://ftp.ebi.ac.uk/pub/databases/interpro/releases/110.0/release_notes.txt) · [Original PsbX run](https://github.com/CultureBotAI/proteintraitsmech/pull/1594)

| Trait | Reviewed protein | Length | InterPro interval, inclusive | M5 domain bits |
|---|---|---:|---:|---:|
| PF06596 PsbX | P51197, *Porphyra purpurea* | 39 | 1–39 | 65.9 |
| PF08041 PetM | P51275, *Porphyra purpurea* | 32 | 4–32 | 52.5 |
| PF08041 PetM | Q42496, *Chlamydomonas reinhardtii* | 99 | 64–91 | 30.3 |

Both PetM matches integrate into IPR012595. The local alignment for Q42496 has an HMMER envelope of 61–92. The provider fragment and native alignment both cover 64–91. This pilot counts one distinct trait with new provider-coordinate leads and two protein–trait pairs relative to the retained seven-model panel. The canonical and ISA records remain at their input counts. The [PetM trait at the input revision](https://github.com/CultureBotAI/proteintraitsmech/blob/16a6d533cb14575df83f758ab80e5e9608abdad5/data/traits/sequence/family/pfam/petm-pf08041.yaml) has an empty example list and a subunit discrepancy awaiting review. [Curation issue #1778](https://github.com/CultureBotAI/proteintraitsmech/issues/1778) · [Previous photosystem panel](https://github.com/CultureBotAI/proteintraitsmech/pull/1602)

Across the frozen release, PF08041 has 42 reviewed protein–trait pairs across 42 taxon IDs, with one distinct location per protein. The two verified examples above are included. A [subsequent native search](petm-reviewed-provider-cohort.md) checked the complete reviewed cohort. To reproduce the counts, create a DuckDB view named `petm_shard` reading the original InterPro 110.0 shard 21 and run the [PetM count query](../scripts/adhoc/count_interpro110_petm.sql). The archive footer places every PF08041 occurrence in group 171, so the same query also works with a sparse view containing the original header, footer and group 171 at their original offsets.

## Replay one group at a time

The [frozen release directory](https://ftp.ebi.ac.uk/pub/databases/interpro/releases/110.0/parquet/) distributes a 5,588-byte Parquet manifest. Signature bounds in that manifest select shard 21 for both families. The shard has 592,791,411 bytes and its archived HTTP ETag was `"23554773-65a58d3f58eba"`. Reading its footer establishes the matching row group and all compressed column offsets. The table gives inclusive request ranges within that shard. The digest checks bind the bytes actually read for this pilot; a full-shard checksum was not computed.

| Local input file | Provider file or byte range | SHA-256 |
|---|---|---|
| uniprotkb_matches_manifest.snappy.parquet | Complete [manifest](https://ftp.ebi.ac.uk/pub/databases/interpro/releases/110.0/parquet/uniprotkb_matches_manifest.snappy.parquet) | `7d82cd3c2184a3d77900f248c6d0dcee88e5127c51162f5bb9c9ecad3262ff4c` |
| shard21-footer.bin | 592357519–592791410 | `08c2d7b15f3f74c58e1c4af29b84e8480a0eb13c601abc8df7ae623aa3d9714a` |
| rg58.bin | 191028323–194148573, PsbX | `4096fac4fdf2d4442c3de3e4567003f1e122f8a46773edfd98ee2d3ae1844f06` |
| rg171.bin | 507717498–510480576, PetM | `f0adf5628fc37e13fa57d90d917bead7eff3306965c890eeb43c52a29bab4227` |

Download the manifest and the required ranges from [shard 21](https://ftp.ebi.ac.uk/pub/databases/interpro/releases/110.0/parquet/uniprotkb_matches_00021.snappy.parquet) into the same private directory. Use HTTP Range, If-Match with the quoted ETag above, and a transfer cap equal to the range length. Verify HTTP 206 and Content-Range for each partial response. Keep the original range bytes. Total input for both queries is 6,322,810 bytes including the manifest, excluding HTTP headers, retries and the already frozen FASTA.

Run the read-only [offline replayer](../scripts/adhoc/replay_interpro110_algal_pfam.py) with Python, PyYAML and PyArrow (tested with PyArrow 24.0.0). Supply the complete frozen Swiss-Prot 2026_03 FASTA gzip used by PTM.

```sh
python scripts/adhoc/replay_interpro110_algal_pfam.py --source /path/to/ranges --pilot psbx --fasta /path/to/uniprot_sprot.fasta.gz
python scripts/adhoc/replay_interpro110_algal_pfam.py --source /path/to/ranges --pilot petm --fasta /path/to/uniprot_sprot.fasta.gz
```

The program verifies each required input digest, checks the manifest release and shard, derives the unique matching group from its footer, then reads that group from a temporary sparse file. For every selected reviewed accession it verifies taxon and length against the frozen FASTA, and reports full-sequence and interval SHA-256 values. This Parquet distribution does not include a protein sequence checksum or source score. Agreement with the independent native search on the full frozen sequence provides a second check on the coordinates. The producing programs use the same model family, so this agreement measures reproducibility.

## Reproduce the three native controls

The [input extractor](../scripts/adhoc/prepare_algal_pfam_native_inputs.py) verifies both complete compressed sources and the selected FASTA and model records. Supply the [Pfam 38.2 library](https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/Pfam-A.hmm.gz) with SHA-256 `2d82087b6c5c60d762cc767f98e8260b273134c215ab7efccf7440614a4e5dab` and the frozen Swiss-Prot 2026_03 canonical FASTA gzip with SHA-256 `a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536`.

Use Python with PyYAML and HMMER 3.4 (Aug 2023) with `hmmfetch` and `hmmsearch` on PATH. The extractor passes each original archive record to `hmmfetch - ACCESSION` on standard input and saves the serialized model that HMMER searched. Both stages have separate SHA-256 checks. The M5 hmmsearch binary SHA-256 was `7feb5e85de675ba5db6d9abf6e0edeb13b173f8d944de484b157e825b37cce98`.

| Model | Archive record SHA-256 (`.archive.hmm`) | hmmfetch output SHA-256 (`.hmm`) | Sequence / domain GA (bits) |
|---|---|---|---|
| PF06596.17 | `c130b2990623ba1e817324b6b2aa3f658918e552437e8f99b68b7ed8d5cb258d` | `b335c296a6ce2e2cf2616387384c4b26eb926abff68e10a298d1308e8af0ee36` | 25.00 / 25.00 |
| PF08041.17 | `dedad630ad796f8dd811b9aae83dc94277084828f0215f7ff94a61c80222ac7f` | `451efc6cb010543b2ea6bcef5a14dedbe1dfb2491a1ad810e0532f9af62218d1` | 25.10 / 25.10 |

```sh
python scripts/adhoc/prepare_algal_pfam_native_inputs.py --pfam "$PFAM_LIBRARY" --fasta "$SWISSPROT_FASTA" --output native-controls
cd native-controls
hmmsearch --domtblout P51197.tbl --noali --cut_ga PF06596.17.hmm P51197.fasta > P51197.out
# Check the PsbX control against the first row before running PetM.
hmmsearch --domtblout P51275.tbl --noali --cut_ga PF08041.17.hmm P51275.fasta > P51275.out
hmmsearch --domtblout Q42496.tbl --noali --cut_ga PF08041.17.hmm Q42496.fasta > Q42496.out
```

All three native searches reported one domain. HMM alignment, target alignment and target envelope refer to one-based inclusive coordinates. The score column is the individual domain score. The published hashes below identify whole original FASTA records including their headers, line wrapping and trailing newlines.

| Accession | FASTA file SHA-256 | HMM alignment | Target alignment | Target envelope | Domain bits |
|---|---|---:|---:|---:|---:|
| P51197 | `0e40735ed076e8653151a8236414af36c211910ea4336ca518ad87bffb2f5c6d` | 1–39 | 1–39 | 1–39 | 65.9 |
| P51275 | `b057bebad54ec7875daa589b790330f0e1efa92e1e59b670f2090cdd649487c5` | 2–30 | 4–32 | 3–32 | 52.5 |
| Q42496 | `6947b8fab3b5c803a7891b89689509d12bb4279bcc419fe314adc966e0cd2c41` | 2–28 | 64–91 | 61–92 | 30.3 |
