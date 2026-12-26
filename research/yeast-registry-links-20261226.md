# Linking 25 existing yeast examples to PTM sequences

The [December 26 preflight](yeast-sequence-preflights-20261226.md)
identified 25 traits on 20 reviewed *Saccharomyces cerevisiae* S288C
proteins. The installation uses that exact roster. It excludes all 337
previously reserved traits, all 131 logged skips and every additional
lead from [#1902](https://github.com/CultureBotAI/proteintraitsmech/issues/1902).

Each identity comes from UniProt Consortium Swiss-Prot 2026_03
(CC BY 4.0). Checks included the primary accession, taxon, sequence,
length, version, digest, historical profile and namespace-specific
cross-reference. Each existing example gains three fields linking it to
the unchanged sequence registry. These are `uniprot_release`,
`sequence_version` and `sequence_sha256`. Its evidence status stays
`LEGACY_UNVERIFIED`. A sequence identity alone supplies no domain
coordinates, ISA detection or qualified occurrence.

## Verification

On the first real record, `CDD:cd05793` with `UniProtKB:P38912`, the
registered writer added three fields to one existing example. All four
siblings stayed unchanged. Independent readback verified the sequence
identity, a gain of one strictly covered trait, and exact reversal.
Repeating the writer made zero changes.

The second stage retained the first link and installed 24 more.
Readback covered all 125 examples on 18 CDD and seven InterPro traits.
All 100 siblings stayed unchanged. Each of the 25 traits gained its
first sequence-backed example, and all 25 original records were
recoverable byte for byte. The complete diff adds 75 lines and removes
none. The repeat wrote zero records and left the patch, file sizes,
inodes and modification times unchanged.

Scoped structural validation and semantic validation found zero errors.
A second checkout matched the patch and all 25 installed file hashes.
The coverage totals in [NEXT_TASKS](../NEXT_TASKS.md) apply these gains
to the last census. No new corpus-wide count was needed for the delta.

## Reproduction

The public test in `tests/test_yeast_registry_links.py` checks each
carrier against the registry independently of the other examples on
the trait. Reproducing the original write also requires the private
preflight ledgers, validation snapshots, archived release files, profiles
and dispatch records. Keep these outside the public repository.

Use a **separate historical clone** for the replay. Keep its local
`main` at the released base below, leaving the current project checkout
alone. Preserve each previous receipt and use a fresh output directory
for each stage group. The two source PRs are needed in addition to the
released tree.

* Fetch `refs/pull/1901/head` from the project remote and verify that
  it resolves to `9e38f165d317be0bf03d8181d7002e86ada71040`.
  This original review commit is outside the ancestry of the merged
  tree. The installer compares the two preflight helpers at both commits.
* Fetch the full history of `refs/pull/1905/head`. For the **original**
  installation, extract the following two blobs from its ancestor
  `4b6db3b85c519a39f8e7a7da323297ecf643fe7e` into the clean replay
  worktree below as unstaged files. Verify each SHA-256 before starting.
  Leave the records at their pre-installation versions.

| File | SHA-256 |
| --- | --- |
| `scripts/adhoc/m5_yeast_registry_install.py` | `4e1f2c20fc49c5c7d737fe3c797092f119f5a413a9ede38c972d15dba4f31ae6` |
| `tests/test_m5_yeast_registry_install.py` | `f0d7e20fefdcb6c4cbda43c5595f6e5e1461099b943d2cab90313b313e16ca41` |

Use branch `m5/yeast-registry-20261226` in
`yeast-rollout-20261226/registry/work` under the private work root.
The sibling `.temp` needs the original provisional control and the
rollout directory needs its original dispatch and preparation files.

* Start at `e882ea3c63595a389a10d2a4614b64b2275c9aae` in the assigned
  worktree with a second, complete validation checkout at the same commit.
  Check the original roster SHA-256 against
  `d5073070531981df5c18b11e3e5d826fb56892bfd6a0ee857047b2157cc2b111`.
* Use `scripts/adhoc/m5_yeast_registry_install.py` with the same interpreter,
  source paths, released base and launcher digest throughout. For scope
  `one`, inspect the saved `plan`, then run `apply`, `validate`, `repeat`
  and `check`. Only `plant_registry_link_apply.apply_eligible` writes records.
* Verify the first result independently before supplying its manifest
  digest to `--accepted-control-sha256`. Repeat the same five stages for
  scope `batch`, retaining the first record. Compare each persisted file
  with its projection and remove only the new fields in memory to check
  exact recovery of the original bytes and typed contents.

## Checking the saved receipts

The reviewed installer also checks the declared writer, exact carrier,
typed counters, complete readback and metadata of untouched records.
Use a fresh control and its own approval for any new installation with
that code. Keep the old receipts bound to the original helper hashes.

To check consistency of the archived writer receipts without any writes,
set `PTM_YEAST_RECEIPTS` to their private parent directory and supply
the independently recorded manifest digests in `PTM_YEAST_ONE_SHA256`
and `PTM_YEAST_BATCH_SHA256`. Run `pytest tests/test_yeast_registry_links.py`
from the reviewed checkout. This compares the sealed timestamps, sizes
and inodes across the recorded operations, including the handoff from the
control repeat to the batch. It checks the exact public carriers, common
plan fields and both readback summaries. It does not claim that a new
checkout has the original file metadata.
