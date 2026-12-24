# A frozen Swiss-Prot example for the oleosin family

Before reproducing the historical selection or first installation, [fetch and verify the full registry replay history](registry-replay-history.md).

The [oleosin record](../data/traits/sequence/family/pfam/oleosin-pf01277.yaml) contains eight historical Arabidopsis protein examples from July 27, 2026. The second example, Oleosin 18.5 kDa (P29525), now carries release 2026_03, sequence version 1 and the checksum of its 173 canonical residues. It was the only one of the eight accessions in PTM’s frozen registry. Its family membership is explicit in the historical example, the original Swiss-Prot profile matrix and the native Swiss-Prot DAT entry. The profile does not provide a residue interval. The example retains its legacy qualification.

M5 compared the full DAT sequence with the canonical FASTA and the registry. The source records agree on the organism, accession, sequence and version. The [dry-run receipt](../data/provenance/plant_profile_reconciliation/oleosin-pf01277.json) identifies the original profile, registry and DAT rows by SHA-256 and dates the last sequence change to April 1, 1993. The [one-row cohort](../data/methods/oleosin-pfam-registry-cohort.tsv) fixes the exact historical example.

## Reproduce the checks

Set `PROFILES` to the retained ten-organism profile matrix, `DAT` to the compressed Swiss-Prot 2026_03 DAT and `FASTA` to the release’s compressed canonical FASTA. Use the exact input hashes from the receipt and verifier. A fresh run on the installed record reports `already_linked`. To reproduce the initial dry run, make a disposable worktree at the revision containing this guide. In that worktree, restore only the original input record from main history. Keep the current reconciliation code and manifest.

```sh
git restore --source 0c385ecd239d018aa5ff4f04dbbfd985c055754f -- \
  data/traits/sequence/family/pfam/oleosin-pf01277.yaml
```

Run the first command below in the disposable worktree and compare its output to the public dry-run receipt. Append `--apply-eligible` for the single write. Repeating the writer reports zero further writes.

```sh
uv run python scripts/adhoc/reconcile_plant_registry_batch.py \
  --cohort --cohort-name oleosin-pfam --trait Pfam:PF01277 \
  --profiles "$PROFILES" --dat-gz "$DAT"

uv run python scripts/adhoc/verify_plant_carbon_evidence.py \
  --cohort-name oleosin-pfam --include-historical-examples \
  --receipt data/provenance/plant_profile_reconciliation/oleosin-pf01277.json \
  --profiles "$PROFILES" --dat "$DAT" --fasta "$FASTA"
```

The second command checks the installed file against the source rows and all eight original examples, and lists every historical accession found in the frozen registry. Compare its output with the [native verification receipt](../data/provenance/plant_profile_reconciliation/oleosin-pf01277-witness.json). Removing the three inserted fields reproduces the historical YAML byte for byte. The offline regression test also verifies all eight reviewed rows and permits new examples. Deliberate curation of an existing historical row needs an updated review of its evidence.
