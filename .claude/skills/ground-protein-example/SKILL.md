---
name: ground-protein-example
description: Add a release-pinned canonical protein example, with source-asserted trait coordinates, to ProteinTraitsMech trait records through the fail-closed candidate to resolve to review to promote workflow. Use when asked to add/ground/qualify a protein exemplar for a record, to prefer a bacterial or archaeal exemplar, or to get trait coordinates onto a named trait. Audit and resolution write staging files. Promotion requires separate explicit human authorization.
allowed-tools: Bash, Read, Grep, Glob
metadata:
  category: grounding
  requires_database: false
  requires_internet: true
  version: 1.0.0
---

# Ground a protein example onto a trait record

Attach a UniProt exemplar to a `ProteinTraitRecord` such that the example is
`QUALIFIED` — a release-pinned accession, a checksummed sequence, and a
`TraitOccurrence` that locates *this record's* trait on *that* protein with
dereferenceable evidence. Anything short of that is a `LEGACY_UNVERIFIED`
example, which is not evidence that the record's trait occurs on the protein.

The authority for this workflow is
`research/uniprot-organism-protein-grounding-plan.md`. Read its current
execution checkpoint before starting; it records which batches are staged,
which durable claims are hard debt, and what is blocked.

## Boundaries

- **Coordinates are never computed here.** Every occurrence interval is copied
  from a source that already asserts it — InterPro match locations, a source's
  native UniProt-frame coordinates, or residue-by-residue SIFTS mapping. There
  is no local alignment, HMM scan, or regex-against-sequence route: see #655 for
  the three `TraitOccurrenceMappingMethodEnum` members that are validator-legal
  with no producer. Do not invent one to satisfy a request for "computed"
  coordinates; say which asserted route applies instead.
- **`seed_uniprot.py` is retired**, and `fetch_uniprot_examples.py` /
  `suggest_canonical_examples.py` write candidate ledgers only. A new canonical
  example enters the corpus solely through the workflow below.
- **Audit and resolve write staging files without `--apply`.**
  `--apply` on select, fetch, and finalize writes only
  gitignored staging under `reports/uniprot-grounding/` (`.gitignore:38`) plus
  its receipt. Only `promote --apply` mutates `data/traits/` and the durable
  registries under `data/grounding/`. Promotion requires explicit human
  authorization *in the current conversation* — general approval of the
  grounding task is not authorization to promote. Say plainly which stage you
  are about to make durable.
- **A batch is not a record.** The selector emits at most 1,000 unique trait
  records with at least 25 per available source (`MINIMUM_PER_SOURCE` at
  `scripts/select_uniprot_review_batch.py:75`, `MAX_REVIEW_BATCH` at `:76`).
  Grounding "one named record" means finding it inside a bounded batch, not
  carving it out.
- **Never edit `resolved.jsonl`, the evidence ledger, or the registries by hand.**
  They are content-addressed; an edited row breaks its `resolution_digest` and the
  promotion gate will reject it — correctly. What *is* curator-editable depends on
  the adjudication path (step 7): `.approved.tsv` on the direct path, the
  `--decisions` JSONL partitions on the finalize path. Never both for one batch.
- Record writes go through an audited route (`just audit-writers`). The promoter
  is a registered validated writer; nothing else may touch `canonical_examples`.
- **This skill stops at the review artifact.** Its toolset is deliberately
  read-only, so it carries the workflow through step 6 and hands back a
  `.review.tsv` as unresolved staging plus a structured observation of what
  was actually assessed (see Report below). Steps 7 and 8 document
  what happens next; performing them takes a human, or a follow-up run
  explicitly authorized to write. Say this at the hand-off rather than letting
  the reader discover it mid-batch, after the expensive fetch has run.

## Read before starting

- `CLAUDE.md` safety rules;
- `CanonicalExample`, `TraitOccurrence`, `GroundingEvidence`,
  `TraitOccurrenceMappingMethodEnum`, and `GroundingEvidenceProviderKindEnum` in
  `src/proteintraitsmech/schema/proteintraitsmech.yaml`;
- `data/grounding/README.md` and the durable registries beside it (the flat
  `protein_registry.jsonl`; the sharded `occurrence_evidence.jsonl.d/` and
  `qualified_record_bindings.jsonl.d/` directories). Never hand-merge their shards or
  manifests on a conflict: take `origin/main`'s `data/grounding/` and replay the
  promotion from its staging ledgers;
- the target record in full.

## Workflow

### 1. Baseline the record

```bash
just validate data/traits/<axis>/<category>/<slug>.yaml
grep -n "canonical_examples" -A 40 data/traits/<axis>/<category>/<slug>.yaml
```

State what is already there: no examples, `LEGACY_UNVERIFIED` examples (present
but unproven), or a `QUALIFIED` one (then the ask is a second exemplar, not a
first). Absence of `qualification_status` means `LEGACY_UNVERIFIED`.

### 2. Refresh the candidate queue

Check the local provider files first — all are gitignored and regenerable, so
a fresh checkout has none of them:

```bash
ls -l data/raw/align_cache/residue_frame.json \
      data/raw/align_cache/interpro_frame.json \
      data/raw/align_cache/interpro_grouped_locations.json \
      data/profiles/profiles.jsonl
```

The grouped file is optional for the audit. Producing missing inputs is the
network-bound part of this workflow — `fetch_interpro_frame.py`'s own docstring
puts its crawl at 15,120 protein calls. Regenerating them is a batch: canary one
before fanning out, and get authorization first.

The compact InterPro frame needs a complete organism-panel stamp. If the
grouped file is present, check that `_meta.release`, `target_set`, `targets`
and `targets_sha256` agree. Without it, multiple intervals on a `LOCALIZED`
match can trigger `UNGROUPED_INTERPRO_LOCATIONS`. That warning does not
apply to `WHOLE_PROTEIN` matches.

For an older finished crawl, run `just certify-interpro-frame` offline.
Certification requires **both** files, the same nonempty InterPro release,
each `_meta.count` matching its protein map, and every panel target in both.
Do not use `--accessions` for the panel. Finish any missing coverage first.
After a successful check, `just certify-interpro-frame --apply` stamps the
files and changes their byte digests. Reserve
`--allow-incomplete-interpro-frame` for diagnostics only.

```bash
just audit-uniprot-grounding
```

Check stderr for a stale panel digest even when the audit succeeds. The audit writes
`reports/uniprot-grounding/candidates.jsonl` (gitignored) from the provider
files and their release stamps. Candidacy is derived from what the providers
assert about the protein, not from sequence similarity.

### 3. Find the record's alternatives, and choose the organism

Each queue row is one (record, protein, source assertion) alternative and already
carries `taxon_id` / `taxon_label`:

```bash
python3 - <<'PY'
import json
TARGET = "data/traits/<axis>/<category>/<slug>.yaml"
for line in open("reports/uniprot-grounding/candidates.jsonl"):
    row = json.loads(line)
    if row.get("record_path") != TARGET:
        continue
    print(row["protein_id"], row["taxon_label"], row["mapping_method"],
          row["scope"], row.get("intervals"), row["evidence_source"],
          row["source_release"], sep="\t")
PY
```

**To prefer a bacterial or archaeal exemplar, ask the selector for it** (#656).
`--prefer-taxon` is repeatable and ranks matching alternatives first *within* each
record; it never drops one, so a record with no candidate from a preferred
organism keeps everything it had. Set `batch` to a new batch ID and `source`
to the source namespace. Preview the `ready-local` queue:

```bash
just select-uniprot-review-batch "$batch" --source "$source" \
  --prefer-taxon NCBITaxon:83333 \
  --prefer-taxon NCBITaxon:224308 \
  --prefer-taxon NCBITaxon:243232   # E. coli K-12, B. subtilis 168, M. jannaschii
```

Repeat `--prefer-taxon` in priority order. The first occurrence of each
organism determines its rank. In this example, E. coli K-12 comes first,
then B. subtilis 168, then M. jannaschii. The manifest records `preferred_taxon_ids` and
`shard_selected_records_led_by_preferred_taxon`, and the run prints the same
count, so a preference that matched nothing is visible before you `--apply`
rather than only to whoever opens the manifest later. Two things to be honest
about when reporting:

- the queue is drawn from a fixed organism panel, so "no prokaryotic candidate"
  means none *in the panel*, not none in UniProt. The panel enters the corpus
  through `build_swissprot_profiles.py:67-76`, whose `SWISSPROT_PROFILE`
  exemplars are what `fetch_interpro_frame.py` then crawls;
  `fetch_residue_frame.py:107` mirrors the same tuple. Widening the panel means
  changing it there and re-fetching, not filtering harder here;
- not every record has one. Measure it for the target rather than assuming, and
  say so if the only alternatives are eukaryotic.

### 4. Stage the same selection

Repeat the preview with exactly the same options and add only `--apply`.
The batch ID does not save the source, taxon preferences, shard or exclusions.

```bash
just select-uniprot-review-batch "$batch" --source "$source" \
  --prefer-taxon NCBITaxon:83333 \
  --prefer-taxon NCBITaxon:224308 \
  --prefer-taxon NCBITaxon:243232 --apply
```

For a bounded selection use `--shard-count` and `--shard-index`. Pass the four
exclusion inputs per previous batch on both runs. Approved records are
excluded. Fully rejected groups reopen by default. Use
`--defer-unchanged-all-rejected` only if the source and review rules have not
changed. Confirm the target record is in
`reports/uniprot-grounding/review-batches/<BATCH_ID>.candidates.jsonl`.

### 5. Fetch the release-pinned registry

```bash
just fetch-uniprot-review-batch <BATCH_ID> > reports/uniprot-grounding/review-batches/<BATCH_ID>.uniprot_fetch_plan.json
# review that plan, then, with authorization:
just fetch-uniprot-review-batch <BATCH_ID> --request-plan <that file> --apply
```

On a warm checkout this is the first stage that touches the network (step 2's
artifacts are the other), and it is the one that fails on credentials or sandbox
permissions. **Canary it**: run the plan-only form
first, and after `--apply` verify the registry JSONL exists, is non-empty, and
contains the target accession — an exit code of 0 is not evidence that anything
was written. The pinned release is fixed by the recipe (`--expect-release`); a
mismatch is a hard failure, not something to override.

### 6. Resolve into immutable review inputs

```bash
just resolve-uniprot-review-batch <BATCH_ID>
```

Writes `.resolved.jsonl`, `.review.tsv`, `.protein_registry.jsonl`, and
`.occurrence_evidence.jsonl`. Never modifies `data/traits/` or the durable
registries. Every resolved row binds a `resolution_digest`.

### 7. Adjudicate — pick one path

Reviewing, on either path, means checking that the source assertion is about
*this record's* trait: an `inheritance_path` that reaches the record through a
parent family, a `scope` of `LOCALIZED` with intervals that do not span the whole
protein, and a definition that actually matches. Rejecting is a normal outcome,
not a failed batch.

**Direct** — a batch adjudicated in one sitting. Copy `.review.tsv` to
`.approved.tsv` and edit *that copy*; `promote-uniprot-review-batch` reads it.

**Partitioned** — a batch split across reviewers or sessions. Write explicit
decision ledgers, each row copying its resolved row's `resolution_digest`
verbatim, then reconcile them:

```bash
just finalize-uniprot-review-batch <BATCH_ID> --decisions <partition>.jsonl
```

Dry-run unless `--apply`. Note the direction: finalize *emits* `.approved.tsv`
(its `--approved-out`), so on this path do not hand-edit that file — your
decisions are the `--decisions` rows, and finalize would overwrite the edit.

### 8. Promote, then prove it

```bash
just promote-uniprot-review-batch <BATCH_ID>            # preflight
just promote-uniprot-review-batch <BATCH_ID> --apply    # authorized only
```

Then gate it:

```bash
just validate data/traits/<axis>/<category>/<slug>.yaml
just validate-uniprot-grounding data/traits/<axis>/<category>/<slug>.yaml --require-qualified
just audit-writers
```

**Add `--hierarchy-traits data/traits` only if the occurrence carries an
`inheritance_path`** — that is, if its `source_trait_id` differs from its
`trait_id`, meaning the source asserted a descendant and the claim climbs to
this record. The validator defaults its inheritance edges to the *input* paths,
so in that case a single-file run cannot see the parent and a correct occurrence
fails.

When `source_trait_id` equals `trait_id` there is nothing to climb, and the flag
only costs: it walks the entire corpus, turning a seconds-long check into a
tens-of-minutes one. Do not pay that by default.

`--require-qualified` is the completion gate: it dereferences the example's
`sequence_sha256` against the registry and every occurrence fact against the
content-addressed evidence object. If it passes for the target and the durable
registries grew by the expected number of rows, the example is grounded.

## Report

Use [docs/record-reviews.md](../../../docs/record-reviews.md) and
[the native profile](../../../docs/record-review-profile.md) for the final
review. `resolve` emits deterministic, unadjudicated input ledgers, not a
completed scientific review. Preserve `.review.tsv`, approval/decision ledgers,
release receipts, resolution digests and all native promotion gates.

Before judging, use `uv run python scripts/record_review.py inspect --targets
<targets.yaml>` with `--input` for the inspected manifest, resolved rows,
source snapshots, receipts and schemas. Use exact row selectors and
algorithm-labelled semantic digests for native digest-bound targets. Persist
record/candidate membership, population, source strata, actually reviewed IDs,
rejected alternatives and limits. Record accession, taxon, release, coordinate
frame and evidence tier as evidence-linked dimensions. Proposed changes name
the maintained seeder/overlay or registered promoter, never generated Pages.

After source inspection, validate the `record` or `batch` observation with
`uv run python scripts/record_review.py validate <review.yaml>` and save it with
`uv run python scripts/record_review.py save --content <review.yaml>`. Link both
files under `reviews/structured/<timestamp>-<slug>/`. A resolver-only
observation uses `scientific_review: false`; missing scientific checks remain
partial/blocked. Valid structured output grants no approval or promotion.

Name the record, the accession and organism, the mapping method and the source
that asserted the coordinates, the pinned release, and the gate output. State
explicitly which stages ran dry and which were applied, and — if the exemplar is
not bacterial or archaeal — whether that was a preference the queue could not
satisfy or a choice.
