# A frozen Swiss-Prot example for the oleosin family

The [oleosin record](../data/traits/sequence/family/pfam/oleosin-pf01277.yaml) contains eight historical Arabidopsis protein examples from July 27, 2026. The second example, Oleosin 18.5 kDa (P29525), now carries release 2026_03, sequence version 1 and the checksum of its 173 canonical residues. It was the only one of the eight accessions in PTM’s frozen registry. Its family membership is explicit in the historical example, the original Swiss-Prot profile matrix and the native Swiss-Prot DAT entry. The profile does not provide a residue interval. The example retains its legacy qualification.

M5 compared the full DAT sequence with the canonical FASTA and the registry. The source records agree on the organism, accession, sequence and version. The [dry-run receipt](../data/provenance/plant_profile_reconciliation/oleosin-pf01277.json) identifies the original profile, registry and DAT rows by SHA-256 and dates the last sequence change to April 1, 1993. The [one-row cohort](../data/methods/oleosin-pfam-registry-cohort.tsv) fixes the exact historical example.

## Reproduce the checks

Set `PROFILES` to the retained ten-organism profile matrix, `DAT` to the compressed Swiss-Prot 2026_03 DAT and `FASTA` to the release’s compressed canonical FASTA. Use the exact input hashes from the receipt and verifier. A fresh run on the installed record reports `already_linked`. To reproduce the pre-installation dry run and single write, use commit `5648ed2a25a61d3bfdccc73d2fbbe5a0ce06b954` in an isolated checkout. Run the first command there and compare its output to the public receipt, then append `--apply-eligible`. Repeating the writer reports zero further writes.

```sh
uv run python scripts/adhoc/reconcile_plant_registry_batch.py \
  --cohort --cohort-name oleosin-pfam --trait Pfam:PF01277 \
  --profiles "$PROFILES" --dat-gz "$DAT"

uv run python scripts/adhoc/verify_plant_carbon_evidence.py \
  --cohort-name oleosin-pfam \
  --receipt data/provenance/plant_profile_reconciliation/oleosin-pf01277.json \
  --profiles "$PROFILES" --dat "$DAT" --fasta "$FASTA"
```

The second command checks the installed file against the source rows and all eight original examples. Removing the three inserted fields reproduces the original YAML byte for byte.
