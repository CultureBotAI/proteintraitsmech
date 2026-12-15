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
