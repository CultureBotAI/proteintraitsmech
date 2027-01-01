# Replaying archived Swiss-Prot associations in Arabidopsis

**152 empty Rhea traits have at least one candidate for curator inspection.**
The screen found 160 protein–reaction pairs across 87 proteins. All remain
unqualified. No canonical example, registry reference, curator decision or
evidence ledger changed.

## What the pilot established

[The earlier screen](functional-example-screen.md) compared chlorophyllase-1
(O22527) with a later UniProt record. Its two release conflicts remain on
hold. On 31 December 2026 we tested the original 2026_03 archive on the
same control and then on a separate panel. The PTM snapshot is
`eae48ba61c67236fcc4a2f77cf34cc91d8e5d39e`.

* **Control.** The original O22527 reaction RHEA:19605 has matching
  chemistry and an experimental assertion citing PMID:10611389.
  GO:0047746 has an IDA cross-reference. Its qualifier is unresolved.
  Both sequence identities agree with the existing reference. The native
  resolver rejected both candidates for missing exact UniProt membership.
* **Panel.** Select Arabidopsis primary accessions with at least one screened
  pair in each queue. Exclude the control protein and both control traits.
  Retain all alternatives. The resulting 147 proteins cover 277 empty
  Rhea traits and 243 GO traits with existing accession-only examples.

| First outcome for a pair | Pairs | Distinct traits |
| --- | ---: | ---: |
| Rhea reaction ready for inspection | 160 | 152 |
| Hold for reaction field or evidence scope | 72 | 60 |
| Hold for equation differences | 61 | 60 |
| Hold for additional evidence in the master field | 5 | 5 |
| Hold GO pending the original annotation qualifiers | 254 | 243 |
| **All** | **552** | **520** |

Of the 152 Rhea traits, 144 have a single passing candidate. Eight have
two each. Keep both for review. The first pass had accepted five more
pairs because it checked selected tokens alone. Checking the complete
field moved those five to hold for manual interpretation.

The same panel receipt replayed on M5 and matched M1 byte for byte.
All 552 attempts at native resolution stopped at
`missing:exact_uniprot_membership`. These are protein associations without
coordinates. PTM's `WHOLE_PROTEIN` scope leaves residue coverage unspecified.
Do not infer a site, a whole-sequence interval or ISA evidence.

## What is bound to the claim

1. The original acquisition receipt identifies the exact [release archive](https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/knowledgebase/uniprot_sprot-only2026_03.tar.gz).
   The audit pins that receipt, its requested and resolved URL, archive
   size and SHA-256, and the two compressed members. The pins document
   the local acquisition and provide no publisher signature. A second
   host can replay the two pinned members without transferring the
   archive or the private acquisition record.
2. The screen hashes both streams to EOF and checks unique primary,
   reviewed status, fragment flags, taxon, version, sequence and registry
   identity. The discovery hash excludes the DAT delimiter. The replay
   digest covers the entry from `ID` through the terminating `//` and
   newline. The pinned discovery inventory preserves prior exclusions
   and holds. Results describe this historical snapshot only.
3. Each Rhea claim needs one catalytic block, the exact master in the
   release-141 directions table, matching reaction text after whitespace
   normalization, matching ChEBI participant sets and compatible EC when
   both supply one. Every token on the master must be a distinct
   publication-backed ECO:0000269 token with a corresponding entry citation.
   The optional direction field must be well formed and refer to a child
   of the same master. The screen makes no physiological direction claim.
   A direction alone cannot support a master. A held equation may reflect a
   naming difference. Never silently convert it to a match.
4. GO DR lines omit annotation qualifiers. Even an exact IDA match stays
   on hold until the original annotation establishes positive polarity,
   relation, provider, evidence and reference for this precise protein
   and term. A sequence identity link would be a separate decision.
5. Each row records the native candidate identity, trait bytes, registry
   projection, complete DAT record digest, scoped evidence and prior
   status. Use the full canonical receipt for replay. A candidate ID alone
   cannot distinguish evidence edits. The dry run checks the reference
   merge and invokes PTM's resolver with an empty membership provider.
   It requires the same candidate ID and exactly the expected rejection.
   The receipt pins the script and eight direct helper implementations.
   Changed helpers or changed data require a new assessment.
   The archive produces no REST fact and cannot authorize promotion.

## Next decision

Review the O22527 reaction first, then prioritize the 144 traits with
one candidate each. For [#2006](https://github.com/CultureBotAI/proteintraitsmech/issues/2006),
a production archive provider would have to replay the receipt and actual
source assertion in resolution, promotion and installed-evidence audits.
Bind any review decision to that specific evidence and recheck current
exclusions, existing decisions and trait bytes before use. Obtain separate
curator and owner clearance. Preserve the existing cross-release guard.

Keeping 2026_03 avoids rewriting shared references. A release migration
would require same-release acquisitions, enumerating every dependent
example and evidence record, checking sequence, taxon and annotation
changes and replaying the dependent decisions. A newer matching sequence
alone cannot establish the older functional assertion. No migration was
attempted.

## Offline replay

Use the original private inventory from the earlier screen, compressed
DAT and FASTA, and PTM's pinned Rhea directions file. Run the archive
audit on the host holding the original tarball and fetch receipt.
Use a new private output directory on each host. The tool reads historical
Git blobs, so a sparse checkout with the Git history is sufficient.

```bash
set -euo pipefail
umask 077
set -C
export PYTHONPATH=scripts
tool=(uv run python -B scripts/adhoc/replay_archived_functions.py)
"${tool[@]}" archive "$TARBALL" "$FETCH_RECEIPT" > "$OUT/archive.json"
inputs=(--inventory "$INVENTORY" --dat "$DAT" --fasta "$FASTA" --directions "$DIRECTIONS")
"${tool[@]}" plan "${inputs[@]}"
"${tool[@]}" control "${inputs[@]}" > "$OUT/control.json"
"${tool[@]}" control "${inputs[@]}" --replay "$OUT/control.json"
"${tool[@]}" panel "${inputs[@]}" --control "$OUT/control.json" > "$OUT/panel.json"
"${tool[@]}" panel "${inputs[@]}" --control "$OUT/control.json" --replay "$OUT/panel.json"
```

The plan checks the cohort and paths. Only a full replay verifies the
source bytes. Keep receipts private. No download or external API is needed.
