# TIGRFAMs attribution and correction for earlier PTM records

ProteinTraitsMech adapted TIGRFAMs family annotations into 4,483 trait records.
The Institute for Genomic Research and its successor, the J. Craig Venter
Institute, developed TIGRFAMs. NCBI now maintains and distributes it. The
TIGRFAMs material in these records and PTM's adaptations of that material are
available under Creative Commons Attribution-ShareAlike 4.0. When sharing
them, retain the credit and license link, identify changes, and apply the
ShareAlike terms to adaptations you distribute.
[NCBI's source and attribution statement](https://www.ncbi.nlm.nih.gov/refseq/annotation_prok/tigrfams/) · [License](https://creativecommons.org/licenses/by-sa/4.0/)

## What the correction covers

The original July 2026 PTM import used the PGAP family metadata table.
PTM adopted product names, synonyms and selected family annotations,
mapped them to trait categories and composed definitions from the annotations.
The historical record license incorrectly described this material as
US government public domain. This notice also applies to earlier downloads
and to copies of these labels and descriptions in the PTM browser and exports.
For example, the cross-Mech protein inventory at commit `a19d571` copied
labels from 571 affected records into 661 `ptm_examples` entries. Other data
in these records and exports retain their respective source terms.
[Original import](https://github.com/CultureBotAI/proteintraitsmech/commit/f13d82c30479c85a99704384435759fbf6a21377) · [Enolase record in the October provenance snapshot](https://github.com/CultureBotAI/proteintraitsmech/blob/93c1a021d76a94fd299e0a1e3cf8f1b9671a3703/data/traits/function/protein_family/ncbifam/phosphopyruvate-hydratase-tigr01060.yaml)

The October snapshot is the Git tag `review-provenance-20261029T044503Z`.
Its 4,483 affected YAMLs all carry the original public-domain label. Apply this
notice when reusing those files or their exported text.
[Snapshot](https://github.com/CultureBotAI/proteintraitsmech/tree/review-provenance-20261029T044503Z) · [Cross-Mech inventory documentation](../data/cross_mech/README.md)

## How to identify affected records

Every affected record has a primary identifier of the form `NCBIfam:TIGR`
followed by digits. Each matched a row with source `JCVI` in the original
38,394-row PGAP table. The 4,483 records comprise 3,930 functional protein
families, 502 sequence domains, 25 homologous superfamilies and 26 repeats.
A TIGR accession appearing in another record's cross-references or example
annotations identifies a relationship. The primary record and the provenance
of any reproduced content determine which attribution applies.

To list all affected files as they appeared in the public provenance snapshot,
run this command from a clone containing that commit.

```sh
git grep -l -E '^identifier: NCBIfam:TIGR[0-9]+$' \
  93c1a021d76a94fd299e0a1e3cf8f1b9671a3703 -- data/traits
```

To verify current records against the archived import table, supply the
original `hmm_PGAP.tsv` (SHA-256
`972f910ac7c54c6373e286c0d96dee71f643f9abd576a019bcb05ec7f5834b7b`).
The checker also accepts `--list` to emit current identifiers and paths.
The historical import used NCBI's rolling table URL. The separate enolase
sequence control uses a numbered PGAP 20.0 model.
[Enolase sequence controls](../data/methods/sequence-controls.md)

```sh
uv run python scripts/repair_tigrfams_attribution.py --pgap-tsv /path/to/hmm_PGAP.tsv --check
```

Before changing a binding shard, `--apply` saves a verified copy of the binding
registry under `.temp/tigrfams-binding-preimages/<manifest SHA-256>/` in the
checkout. Retain that directory until the repair is verified. If the process
stops between shard replacements, repeat the same command and accession scope.
The repair checks each shard against the saved version and its intended
replacement before completing the install. An unexpected shard or an
unverified backup requires individual inspection.

Run historical replays in a dedicated checkout. The seeder, receipt
publisher and NCBIfam enrichment commands coordinate their writes there.
Use a separate checkout for manual changes or older one-off corpus
migrations that write YAML directly.
