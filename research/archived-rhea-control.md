# One archived Swiss-Prot control for RHEA:19605

The only eligible association is Arabidopsis chlorophyllase-1 (O22527)
and the Rhea master reaction 19605 in 2026_03. It has no coordinates.
It makes no claim that every residue participates in the reaction.
The cited catalytic assertion is experimental and cites PMID:10611389.
A curator still needs to examine the original assertion, reaction,
paper and earlier release conflict. No real decision or installation is
part of this change.

## How replay works

* Start from the [original acquisition and screen](archived-function-replay.md).
  Verify the control receipt byte for byte and rerun the original selector,
  including its prior hold. Recompute the discovery pair, directions, primary
  DAT entry (including the terminator), canonical FASTA sequence and matching
  PTM reference. Read both compressed members through the end. The original
  2026_04 observation stays held. The 2026_03 reference stays unchanged.
* Use a separate `swissprot-dat-control-v1` membership type. The allowlist
  contains one content address. Its projection includes the acquisition,
  member digests, entry and original evidence binding, source record and
  reference digests, citations, candidate and prior status. The provider
  records no REST endpoint. Compute the address with the plan command below.
  An arbitrary archive observation cannot authorize itself by hashing its
  own content. Normal REST batches still require their verified fetch receipts.
* Preserve the privately staged original DAT entry. Reconstruct the
  resolution, fragment status, both registry projections, provider paths,
  membership, evidence and blank review form. Require exact agreement on
  replay. An approval for the [old preview](archived-rhea-preview.md) cannot
  be substituted. Keep the directory stable because paths are part of the
  resolution. The original review template stays blank. Record any human
  decision on a separate private copy using the native review protocol.
  Only decision, reviewer, reviewed date and notes may differ. Every
  displayed selection field and the complete original header must match.
* Check the primary checkout on each host for matching reviews and decisions,
  including ignored files. The only observation that can be acknowledged
  here is the [scientific review of this candidate](../reviews/structured/20270102T030233Z-o22527-rhea19605/review.md).
  Both saved files must match their committed bytes and pinned hashes. All
  other matching observations stop the run, including copies at other paths
  and committed matches missing from the local files.
  The promoter checks history again before installation and refuses even
  a formatting change to the protein registry. Reconcile decisions held
  outside the checkout separately with the owner.
* Public validation uses the pinned projection, exact registry row and
  reconstructed candidate ID alongside normal occurrence, evidence and
  qualified-record binding checks. It does not require publishing the raw
  DAT record or private TSV. Reproducing the source evidence itself needs
  the private inputs.

## Reproduce without approval

Use the original discovery inventory, archived control receipt from
[the first replay](archived-function-replay.md), pinned Rhea directions
and compressed Swiss-Prot members. Set `HISTORY` to the primary PTM checkout
with the review batches and the committed scientific review. Read the
review and confirm its scope before supplying its exact ID. For the
original control, use the private `STAGE` directory that the review
inspected. Its paths participate in the resolution digest. Moving the
stage or changing a provider requires a new review. Run from the
repository root.

```bash
set -euo pipefail
umask 077
export PYTHONPATH=scripts
REVIEW_ID=20270102T030233Z-o22527-rhea19605
tool=(uv run python -B scripts/adhoc/stage_archived_rhea_control.py
  --control "$CONTROL" --inventory "$INVENTORY" --history "$HISTORY"
  --acknowledge-archive-review "$REVIEW_ID"
  --dat "$DAT" --fasta "$FASTA" --directions "$DIRECTIONS")
"${tool[@]}" --plan
"${tool[@]}" --verify "$STAGE"
```

The plan checks the selector and history. Verification reconstructs
the exact reviewed resolution from the source bytes. It reopens seven
files, exercises the merged membership,
evidence, actual YAML splice and candidate binding in memory, then
confirms that the normal promoter refuses a blank decision. Only an
isolated synthetic test exercises an approved write and independent
readback. The real control still needs a reviewed promotion dry run.

## Decision boundary

The registered `ground_uniprot_examples.py promote` command takes
`--archived-rhea-control "$CONTROL" --archive-history "$HISTORY"` and
`--acknowledge-archive-review "$REVIEW_ID"` alongside
`--resolved "$STAGE/resolved.jsonl"`, a separately reviewed `--approved`
TSV and its independently supplied `--approved-sha256`. Supply the usual
pinned sources and historical proof inputs for existing durable bindings.
The review ID only identifies the observation being reconciled. It gives
no permission to write and cannot supply either decision. Do not combine
archive and REST inputs. The canonical PTM targets and
single selection are mandatory. Review the dry run before seeking explicit
owner authorization for that exact approval digest. The additional
`--archive-owner-cleared` switch records an operator attestation at apply
time. It cannot authenticate the owner or grant permission.

The 144 additional Rhea previews, GO:0047746 and any identity-only GO
link remain outside this route. Extending the allowlist needs separate
source replay, review and tests under [#2006](https://github.com/CultureBotAI/proteintraitsmech/issues/2006).
