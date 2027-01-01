# Native dry run for the archived Arabidopsis Rhea evidence

The 2026_03 O22527 control and **144 more empty Rhea traits** passed
native resolution and semantic checks in memory. The 144 additional
traits have one candidate each, covering 78 proteins. No example has
been installed. Every curator decision is blank.

## What changed after the archive screen

The [earlier screen](archived-function-replay.md) tested the absence of
REST membership and held examples at that boundary. The new preview
takes two specific review receipts as inputs. It never claims that
Swiss-Prot DAT was a UniProt REST response.

1. Verify the original receipt bytes against the frozen control and panel
   digests. Keep only unambiguous `review_reaction` observations. The native
   selector must return the exact original candidate IDs and contents.
   Exclude all GO annotations, held pairs and the 16 alternatives across
   eight traits with two passing proteins.
2. Verify the Git data snapshot, clean working data, helper code, discovery
   inventory and Rhea directions. Hash the DAT and FASTA streams. Rebuild
   the primary sequence, version, taxon, reference and complete assertion
   from the original files. Recheck the original rejection without the
   archive provider. Require an exact match to the selected observation.
3. In the isolated preview, resolve by primary accession, Rhea master,
   release and sequence checksum. Bind the source receipt, original
   assertion, DAT record, publication evidence and candidate identity.
   The reaction is a protein association without coordinates. It implies
   no span of the sequence. The preview records the nonfragment check
   in a private, deduplicated staging registry. Each provider pointer
   must match that file, its primary key and the exact enriched row.
   The existing registry remains unchanged.
4. Build an example in memory. Validate the record with qualification
   required, replay its membership and check the link to the evidence
   object. Bind the result to the native review template using the
   resolution digest. Verify that the normal production receipt check
   still refuses this input.

| Result | O22527 control | Single-candidate panel |
| --- | ---: | ---: |
| Selected traits | 1 | 144 |
| Distinct proteins | 1 | 78 |
| Passed native dry run | 1 | 144 |
| Installed examples | 0 | 0 |

The control concerns chlorophyllase-1 and RHEA:19605, with the archived
experimental assertion citing PMID:10611389. Its earlier release conflict
remains intact. The GO:0047746 annotation still needs evidence of the
original relation and qualifiers. The reaction result cannot resolve that
question.

## Reproduction

Use the exact 2026_03 compressed Swiss-Prot DAT and canonical FASTA, the
pinned Rhea directions, original discovery inventory and private control
and panel receipts. To regenerate the latter, run the historical
[archive replay at the merge commit](https://github.com/CultureBotAI/proteintraitsmech/blob/3710234ac3e286d26f5b4466361a1646659a010b/research/archived-function-replay.md)
in that revision's checkout. Its direct helper pins deliberately reject a
later membership implementation.

Run from the preview checkout, with Git history and the Rhea trait
directory available. Use an existing, private `OUT` directory outside
the checkout. Output subdirectories must be new. Keep the original
receipt and output paths stable since the native evidence includes its source paths.

```bash
set -euo pipefail
umask 077
export PYTHONPATH=scripts
tool=(uv run python -B scripts/adhoc/preview_archived_rhea.py)
sources=(--inventory "$INVENTORY" --dat "$DAT" --fasta "$FASTA"
         --directions "$DIRECTIONS" --control "$CONTROL" --panel "$PANEL")
"${tool[@]}" plan "${sources[@]}"
"${tool[@]}" control "${sources[@]}" --out "$OUT/control"
"${tool[@]}" control "${sources[@]}" --verify "$OUT/control"
"${tool[@]}" panel "${sources[@]}" --control-preview "$OUT/control" --out "$OUT/panel"
"${tool[@]}" panel "${sources[@]}" --control-preview "$OUT/control" --verify "$OUT/panel"
```

Inspect the control before the panel. The plan checks the cohort and
input paths. The real stages re-read the release members. Each writes
a private `preview.json`, `preview-source.jsonl` and unadjudicated
`preview.review.tsv`. Review flags identify preview-only rows and
surface the original release hold on O22527. The
panel replays the saved control before examining the wider group.
Verification compares all three artifacts byte for byte. The two hosts
independently reproduced the same files.

## Remaining decisions

The preview status `QUALIFIED` is the result of an in-memory test.
It grants no scientific approval. Review the original catalytic
assertion, chemistry and cited experiment on O22527 first.
[Issue #2006](https://github.com/CultureBotAI/proteintraitsmech/issues/2006)
remains open for a production route. That work must preserve prior
decisions, replay the exact source through promotion and installed
evidence validation, and obtain curator and owner approval. The normal
REST registry readers and promotion requirements stay in force.
