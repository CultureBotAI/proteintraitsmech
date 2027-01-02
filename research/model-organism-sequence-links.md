# Sequence links for 257 existing model-organism examples

The [cross-species preview](https://github.com/CultureBotAI/proteintraitsmech/pull/1884)
selected 310 InterPro and Pfam records. Replaying that selection on the
[merged registry](https://github.com/CultureBotAI/proteintraitsmech/commit/43bcadc0d42e1f1b1f6c8e33c3294fe9cd528072)
reproduced all 310 pair decisions. Only the input commit field changed.

The [installer](../scripts/adhoc/link_model_organism_examples.py) adds
`uniprot_release`, `sequence_version` and `sequence_sha256` to one existing
example on each of 200 InterPro and 57 Pfam traits. The links use 126 reviewed
proteins. The examples remain legacy observations. Qualification, features,
occurrence evidence and coordinates are unchanged. No new ISA call is implied.

All 53 held pairs lack the exact family ID in the structured historical
classification. The original importer kept only the first 12 classifications.
A note or another verified family on the same protein cannot clear that hold.

## Reproduce the private ledger

Run in a complete checkout of this change with the original Git history.
Use a separate private directory for `OUT`. Set `PTM_PROFILES` to the original
profile matrix and `PTM_DAT_GZ` and `PTM_FASTA_GZ` to the archived Swiss-Prot
2026_03 DAT and canonical FASTA. Use absolute paths. The preview verifies the
source hashes. Keep the source files, ledgers and row-level receipts private.

Fetch the selector independently of the branch used for the data. The pinned
selector commit remains the reference if the PR advances.

```bash
set -euo pipefail
umask 077
set -C
base=43bcadc0d42e1f1b1f6c8e33c3294fe9cd528072
selector=0679865c5cb43a7ccae71c27c7d68c9c5e0a45d5
git fetch --no-tags origin refs/pull/1884/head
git cat-file -e "$base^{commit}"
git cat-file -e "$selector^{commit}"
git worktree add --detach --no-checkout "$OUT/preview" "$selector"
git -C "$OUT/preview" sparse-checkout set --cone scripts src
git -C "$OUT/preview" checkout --quiet
preview=(uv run python "$OUT/preview/scripts/adhoc/preview_registry_cohort.py"
         --revision "$base" --profiles "$PTM_PROFILES")
sources=(--dat-gz "$PTM_DAT_GZ" --fasta-gz "$PTM_FASTA_GZ")
"${preview[@]}" --plan --limit 1000 > "$OUT/plan.json"
jq -e '.selected == 310' "$OUT/plan.json"
"${preview[@]}" "${sources[@]}" --limit 1 > "$OUT/one.json"
jq -e '.selected == 1 and .counts.verified_identity == 1 and
       .rows[0].protein_id == "UniProtKB:P32521"' "$OUT/one.json"
"${preview[@]}" "${sources[@]}" --limit 1000 > "$OUT/cohort.json"
jq -es '.[0].rows == .[1].rows[:1] and
        .[1].counts == {"held":53,"verified_identity":257}' "$OUT/one.json" "$OUT/cohort.json"
printf '%s  %s\n' '63053350227602f6553e85197e072ef511d4c04b9c2ef63f5365af96d22b53e6' "$OUT/cohort.json" | shasum -a 256 -c -
```

## Check the installed records

The installer requires the frozen registry and the exact private ledger.
It rejects a verified record unless its bytes match the original or the exact
three-field edit. Held records must match their original bytes. An unrelated
later edit requires a fresh review or a historical checkout.

```bash
check=(uv run python scripts/adhoc/link_model_organism_examples.py --ledger "$OUT/cohort.json")
"${check[@]}" --control > "$OUT/check-one.json"
jq -e '.before == {"already_linked":1}' "$OUT/check-one.json"
"${check[@]}" > "$OUT/check-all.json"
jq -e '.before == {"already_linked":257,"held":53}' "$OUT/check-all.json"
```

For a fresh installation, run the same commands on an isolated branch with
the installer present and the trait files at the base revision. Expect one
eligible control, then 257 eligible and 53 held in the full dry run. Apply
`--control --apply` first and verify the single edited record with
`just validate-all`. Then run `--apply` to install the remaining 256.
The audited writer checks each original immediately before replacement. Writes
are atomic per record. After an interruption, repeat the dry run before
resuming. Completed links are skipped. The final repeat application in this
run wrote zero files.

## Independent M5 checks

Three read-only helpers preserve the checks run separately from the installer.
They depend on the private M5 evidence layout, including the original preview
and exact receipts. The batch and post-install checks record per-pair results
in a private directory. Keep the helper files unchanged when verifying those
receipts because the plans include the helper digests.

Run the helpers in a separate checkout at the exact base. A later checkout
can have different validation rules. Keep the installed files in the
integration directory. From the reviewed revision, use a fresh path under
the private `OUT` directory and the original M5 input layout.

Set `PTM_WORK_ROOT` to the absolute path of the directory containing
`registry-stack-20261223`, `pfam-all-taxa-20261220` and
`registry-continuation-20261213`. Use the same `PTM_PROFILES` file as
in the ledger preview above.

```bash
set -euo pipefail
umask 077
base=43bcadc0d42e1f1b1f6c8e33c3294fe9cd528072
qa="$OUT/independent"
git worktree add --detach --no-checkout "$qa" "$base"
git -C "$qa" sparse-checkout set --cone scripts src schema
git -C "$qa" checkout --quiet
git archive HEAD -- scripts/adhoc/m5_registry_1884_control.py \
  scripts/adhoc/m5_registry_batch_qa.py scripts/adhoc/m5_registry_post_install.py |
  tar -xf - -C "$qa"
test "$(git -C "$qa" rev-parse HEAD)" = "$base"
git -C "$qa" --no-replace-objects diff --exit-code --no-ext-diff --no-textconv "$base" \
  -- scripts src schema pyproject.toml uv.lock
uv --directory "$qa" run --frozen python scripts/adhoc/m5_registry_1884_control.py --dry-run \
  --work-root "$PTM_WORK_ROOT" --profiles "$PTM_PROFILES"
```

The control creates `$qa/.temp/registry-1884.json` and refuses to replace it.
Check the saved row before continuing. Repeat the dependency diff above
before each batch or installation audit. The batch helper is itself
pinned by the historical receipt. Its `check` stage uses the original
paths and plans. Use fresh output directories for new runs.
See the [registry replay instructions](registry-replay-history.md)
for the historical commit and the module headers for the input paths and gates.

| Helper | Scope |
| --- | --- |
| [Yeast control](../scripts/adhoc/m5_registry_1884_control.py) | Compare the original profile, registry, DAT, FASTA and historical observations for P32521. |
| [Cohort audit](../scripts/adhoc/m5_registry_batch_qa.py) | Reconstruct the 310 decisions, check all 1,808 examples and project the eligible edits in memory. |
| [Installation audit](../scripts/adhoc/m5_registry_post_install.py) | Compare the 257 edited files and 53 holds with those projections, then check coverage, the grounding files and the validation logs. |

Sequence data from the UniProt Consortium, licensed under CC BY 4.0.
