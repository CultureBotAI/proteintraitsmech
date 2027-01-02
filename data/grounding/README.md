# Grounding registries

This directory is the durable, reviewed half of the UniProt grounding workflow.
Generated audit, resolver, and review staging files live under the gitignored
`reports/uniprot-grounding/` directory.

Release-stamped JSONL registries accompany trait records containing a `QUALIFIED`
canonical example:

- `protein_registry.jsonl` contains one schema `ProteinReference` per exact UniProt
  accession or explicitly resolved isoform. A full sequence is stored once, with its
  UniProt release, sequence version, length, checksum, protein name, and organism.
- `occurrence_evidence.jsonl.d/` contains the normalized source snapshot for each
  qualified `TraitOccurrence`. Its content-addressed evidence identifier binds the record
  assertion to exact provider facts and release. It is sharded; see below.
- `qualified_record_bindings.jsonl.d/` holds one receipt per durable evidence row, keyed
  by the same `evidence_id`. A receipt binds the evidence to the trait record that
  carries it (`record_path`, `record_sha256`) and to the record-content gate projection
  that admitted it (`content_gate_projection`, `content_gate_digest`). The evidence and
  binding key sets must be equal: the promoter and the semantic validator both refuse
  an evidence row without a receipt, or a receipt without evidence. It is sharded too.
- `uniprot_memberships.jsonl` is present when a whole-protein occurrence is supported by
  an exact UniProt fact. Each content-addressed fact is captured from the same
  exact-accession response as its `ProteinReference` and is bound to that release and
  sequence checksum; a discovery query or generic search hit is never membership
  evidence. A fact is a signature or `ComplexPortal` cross-reference (`SOURCE_MEMBERSHIP`),
  a Rhea reaction inside a `CATALYTIC ACTIVITY` comment (`SOURCE_MEMBERSHIP`), or a `GO`
  cross-reference (`SOURCE_ANNOTATION`; UniProt's `GoEvidenceType` is kept in the stored
  object, and `ND` annotations are never captured). A Rhea fact keeps that reaction's
  `evidences`. Only facts with experimental or curator evidence qualify (the shared
  default-deny policy in `uniprot_membership_snapshot.fact_evidence_failure`), plus one
  narrow Swiss-Prot rule (#1004): on a reviewed entry, a GO term inferred from the
  curated EC number (`IEA:UniProtKB-EC`) and a catalytic activity curated without an
  evidence tag also qualify; such a fact records `uniprot_entry_type`. An EC-derived GO
  fact also records the entry's EC assignments (`uniprot_ec_evidence`) and qualifies only
  when none is inferred by similarity, sequence model, or automatic annotation (#1048). A ComplexPortal,
  Rhea, or GO fact is installed only from a verified network UniProt fetch receipt. The UniProt lane for ComplexPortal and Rhea records sits beside their
  source-native lanes, which stay receipt-locked; see
  [cross-Mech protein examples](../../research/cross-mech-protein-examples.md) (#652).
- `go_true_path_edges.jsonl` is present when a qualified GO occurrence inherits its
  record's term from an exact annotation to a descendant term (#1002). Each row is one
  `is_a` or `part_of` edge between live terms of one GO namespace, with the
  `go-basic.obo` release that proved it. The validator reads only this file, so every
  step of an `inheritance_path` must be a row here or a `parent_traits` edge;
  `just check-go-true-path` replays the rows against the local GO release;
  `just update-go-true-path` updates edges if GO changes an inheriting relation (#1046).
- `iedb_peptide_source_snapshot.json`, when present, contains native IEDB rows, the exact export
  and fetch-receipt checksums, complete ProteinReferences, and the meaning of each
  corresponding peptide trait. The provider checks a file checksum fixed in code. It qualifies a `PATTERN_MATCH` only for an unmodified
  peptide with one literal match on its exact existing parent protein. Overlapping
  repeats, changed parents, and conflicting native coordinates are rejected. The
  claim is limited to peptide identity and position on that sequence. Source and
  license metadata remain in the snapshot and trait records.
- `interpro_native/<sha256>.json`, when present, retains complete native InterPro response bodies,
  header receipts, acquisition plans, protein references and corresponding record
  meanings. The full snapshot and each acquisition have independently registered
  checksums. Each native location produces one occurrence and evidence row; a
  discontinuous location retains all its fragments in that occurrence. Validation
  requires the entire location set and rejects omitted or duplicate members.
- `mcsa_native_source_snapshot.json`, when present, retains the complete captured M-CSA entry
  set, acquisition manifest, complete ProteinReferences, and every non-example
  field of each corresponding trait record. Its file checksum is fixed in the provider.
  For M-CSA, `SOURCE_NATIVE_COORDINATES` requires the
  complete catalytic residue set from native `residue_sequences` rows marked
  `is_reference`, mapped to the exact existing UniProt accession. Every residue
  identity and position must agree with that release-pinned sequence, including
  selenocysteine. Discontinuous positions stay explicit. PDB chain numbering,
  offsets, homologues, and partial sites cannot satisfy this contract. The native
  source is attributed to [M-CSA, Thornton group, EMBL-EBI](https://www.ebi.ac.uk/thornton-srv/m-csa/)
  under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); source and
  license metadata remain in the snapshot and trait records.
- `elife109154_source_assertions.jsonl` records reviewed seed-alignment membership or
  explicit reference-BGC profile annotations from the pinned Zenodo 18866949 deposit.
  `elife109154_acquisition_receipt.json` binds those assertions to source archive and
  exact-accession UniProt response hashes. Its version 2 receipt also hashes the durable
  `data/curation/elife109154_example_decisions.jsonl` ledger and binds every assertion
  to an approved resolution with matching model, protein, and organism. Promotion
  installs that ledger transactionally and retains prior review coverage across batches.
  A version 1 receipt requires replay and approval of the complete existing panel to
  upgrade; ordinary validation does not accept an unbound legacy receipt.
  The source-specific contract accepts only
  whole-protein sequence families with exact source/UniProt sequence agreement; it
  does not qualify cropped domains without coordinates. `QUALIFIED` here describes
  sequence classification, not experimentally demonstrated activity. See the
  [publication analysis](../../research/elife-109154-metallophores.md) and use the
  registered `ground_uniprot_examples.py elife-promote` route for reviewed changes.
  Since #801, `elife-promote` cannot write qualified-record bindings, so it refuses any
  batch that would add evidence while the bindings registry exists (always, in this
  repository). It can still replay an unchanged panel; adding a new eLife example waits
  for eLife promotion to write bindings.

Do not hand-edit these registries. Build staging outputs from pinned providers, review the
source-stratified ledger, install the approved rows with the grounding promoter, and run
`just validate-all` before committing the registry and trait changes together. A
`QUALIFIED` record whose registry row is absent or inconsistent fails semantic validation.

## Sharded evidence and bindings registries (#801)

Every promotion grows the evidence and bindings registries, so each is a directory of
JSONL shards rather than one ever-growing file (layout `evidence-id-hex2`, version 1,
implemented in `scripts/grounding_registry_layout.py`). For current row counts and shard
sizes, run `just check-grounding-registries` rather than trusting a figure written here.
The layout rules:

- A row lives in `<hh>.jsonl`, where `<hh>` is the two hex digits right after
  `ug-evidence:` in its `evidence_id`, so there are at most 256 shards. Only non-empty
  shards exist.
- Every line is canonical JSON (sorted keys, compact separators, raw UTF-8) plus `\n`,
  and rows ascend strictly by `evidence_id`. There are no blank lines, no CR, and no BOM.
- `manifest.json` records each shard's bytes, rows, and sha256, the totals, and the
  registry's `logical_sha256`. It is a pure function of the shard bytes, so exactly one
  valid manifest exists for a set of shards, and it is written last: a directory whose
  manifest does not match its shards was torn or edited and fails closed.
- Joining the shards in name order reproduces the legacy flat file byte for byte, so the
  logical sha256 equals the flat file's sha256. Check any registry with:

  ```bash
  LC_ALL=C cat data/grounding/occurrence_evidence.jsonl.d/[0-9a-f][0-9a-f].jsonl | shasum -a 256
  ```

  The printed digest must equal that directory's `manifest.json` `logical_sha256`.
  `just check-grounding-registries` verifies both directories, their equal key sets, and
  the shard-size tripwire in one read-only pass.
- `X.jsonl` and `X.jsonl.d` never coexist. A leftover flat file beside its directory, or
  a flat path passed where the registry is sharded, is a `registry_layout_conflict`.
  The one-time conversion from the flat files is `just migrate-grounding-registries`.
  An absent evidence or bindings directory is an error for the promoter, never a fresh
  start; restore it from git.

`protein_registry.jsonl` stays one flat file: its sha256 is pinned as `registry_sha256`
in `data/biophysical/pilot.observations.manifest.json`. `uniprot_memberships.jsonl` stays
flat because its path is recorded in membership evidence (`provider_source`), so moving it
would change evidence identifiers.

**Never hand-edit a shard or a manifest**, and never regenerate a manifest to make an
edit verify. Every change goes through the grounding promoter, whose transaction plans
all shard writes before the first one, writes each manifest last, re-verifies the
installed directories, and rolls back on any in-process failure, Ctrl-C included. A
further Ctrl-C is held from the rollback's first step until it finishes, and a restore
that still fails is reported as an incomplete rollback naming its paths.

**Lock.** `promote --apply`, eLife `--apply`, and the migration hold an exclusive
advisory lock on the gitignored `data/grounding/.grounding-registries.lock`. When
`promote --apply` is pointed at other durable paths, it first validates them and then
locks `.grounding-registries.lock` in every directory it writes a durable registry
into; it never creates one inside a sharded registry or a trait tree. A second
writer fails fast with `registry_locked`, naming the holder's pid. The kernel releases
the lock when its holder exits, so a crashed writer never leaves it held; the lock file
itself is never deleted. A lock file another user created (mode 0644) is locked through
a read-only descriptor. If the file cannot be opened or locked at all (a symlink, no
permission, or a network filesystem without `flock` support), the writer stops with
`registry_lock_unavailable` before writing anything. Between machines sharing a network
checkout, `flock` exclusion is not guaranteed. Dry runs do not lock.

**Torn install recovery.** In-process failures roll back exactly. A power loss,
`kill -9`, or a signal Python does not turn into an exception (such as an unhandled
SIGTERM) mid-install is never rolled back. It can leave a manifest mismatch, a shard
the commit does not have, or hidden `.<hh>.jsonl.<random>` / `.manifest.json.<random>`
temporary files, which validation names as `registry_manifest_mismatch` or
"interrupted atomic write residue".
`git restore` alone brings back tracked files but never deletes an untracked shard,
residue file or directory, so after confirming no writer is running:

```bash
git restore --source=HEAD --staged --worktree -- data/grounding
git clean -n -d -- data/grounding   # review what would be removed
git clean -f -d -- data/grounding   # without -x, keeps the gitignored lock file
```

Then replay the promotion. An interrupted `just migrate-grounding-registries --apply`,
or one whose post-apply check failed after the install, recovers the same way: until
the migration is committed its `.jsonl.d` directories are untracked, so `git clean`
removes them and `git restore` brings back both flat files. The migration's refusal
prints these commands.

**Merge conflicts.** Registry shards, manifests, `protein_registry.jsonl`, and the
biophysical pilot pin are never hand-merged. When a branch conflicts under
`data/grounding/`, take `origin/main`'s `data/grounding/` unchanged and replay the
branch's promotions with the promoter from their retained staging ledgers.

## Optional grounding providers

**These three providers ship without their snapshots.** Preparation and
publication of native data remain on hold for source-specific decisions under
#517 and #795. The steps below describe how to use a future cleared snapshot.
Preparing a source installs files under `data/grounding/`. It does not approve
the data or add examples to records. The IEDB and M-CSA checksums identify
machine-checked captures. They do not establish human review or permission
to publish.

No end-to-end capture, snapshot builder and candidate staging workflow ships
for these providers (#823). InterPro has a capture command, but registration
requires a code change to the empty `SOURCES` table in
`scripts/interpro_native_sources.py`. The bounded `resolve-uniprot-review-batch`
recipe fixes the provider list and cannot select these providers. The provider
options below refer to `scripts/ground_uniprot_examples.py resolve`.

Native InterPro acquisition uses `just fetch-interpro-native` with `--registry`,
`--protein UniProtKB:<accession>`, `--expect-release`, `--expect-minor` and an
`--out data/raw/interpro_native/<run>/<accession>` directory. Save the dry-run JSON
plan and repeat with `--request-plan <plan.json> --apply` to capture that exact
reference. The route saves complete pagination and each response's body and
release headers, then replays the saved files before publishing `bundle.json`.
It preserves independent match locations and the fragments within each location.
Failed runs retain partial files with `failure.json`; use a new output directory
for a retry. These bundles do not qualify coordinates.

Prepare an independently registered portable snapshot with
`just prepare-interpro-native-source <snapshot.json>`, inspect the dry run, then
add `--apply`. Preparation installs only immutable source input. Resolve with
`--providers protein-registry,interpro-native`; each candidate identifies its
`native_source`, `native_location_set_sha256` and complete `native_locations`.
The resolver regenerates every occurrence and evidence row from the source.
Review all locations as one protein alternative, then use the central promoter.
The review table shows the grouped locations; separate evidence and record bindings
are written for every occurrence. Repeated promotion is idempotent, and incomplete
or conflicting sets fail before a record or registry write. Legacy flattened
InterPro locations retain their original restrictions.

Source registration does not approve a trait definition, biological scope or
publication license. Preserve member-database provenance and missing license
fields, complete source-specific review, and resolve release blockers before
publication.

Promotion accepts several approved proteins on one trait. Use
`--enrich-existing-examples` to restrict it to proteins already listed exactly
once. Approve at most one alternative per trait/protein pair in this mode.
Enrichment preserves order and generic features but updates protein and taxon
labels to the UniProt values. The 1,000-approval limit and validation checks apply.

Decide every alternative on each promoted record. The finalizer and selector
accept multiple approvals in one decision set. For the finalizer, set
`primary_review_candidate_id` on every row in the group to the first approved
candidate ID in lexical order. The default audit skips already qualified records
when looking for candidates. Use `--include-taxon` for taxon completion.

Prepare the pinned IEDB input with
`just prepare-iedb-peptide-source <snapshot.json>`; add `--apply` after inspecting the
dry run. Preparation creates no qualified evidence or coordinates. Resolve candidates
with `--providers protein-registry,iedb-peptide`, then review the candidates
before using the central promoter. Repeated preparation accepts only
identical bytes; a different native release requires review of its new fixed checksum.

Prepare the pinned M-CSA input with
`just prepare-mcsa-native-source <snapshot.json>` and inspect the dry run before
adding `--apply`. Preparation installs only the immutable source input. Resolve
with `--providers protein-registry,mcsa-native`, review the complete native residue
set for each existing example, and use the central promoter. Promotion replays the
current full record and reference, rechecks the source bytes, and updates the
evidence and record bindings transactionally. Other M-CSA assertions retain their
existing provider requirements.

The durable protein registry can contain proteins pinned to different UniProt releases.
Execution contracts that require one release, including SFLD HMMER receipts, must receive
a release-specific staging registry through `--registry`. The eLife ingest preserves the
126 existing `2026_02` protein rows and adds 33 `2026_03` rows; it does not upgrade the
older references or relax the SFLD single-release check.

## Review the MAN2B1 disulfide candidate

The [candidate and blank decision template](../curation/man2b1_disulfide_candidate.json) stage one bond in velmanase alfa, a recombinant human MAN2B1 product expressed in CHO cells. WHO assigns the bond to mature Cys219 and Cys224. The complete mature sequence matches residues 50–1011 of human UniProtKB O00754, placing the endpoints at precursor Cys268 and Cys273. EMA describes disulfide characterization of the product. The human UniProt feature separately attributes this pair to similarity with bovine Q29451. Endogenous occupancy and disease-variant effects are outside the evidence for this candidate.

In the JSON, `evidence_source` and `source_release` identify WHO's assignment in Recommended INN List 75. The coordinate projection maps the complete mature product onto the human precursor. The UniSave entry provides the independent precursor annotation and its bovine-similarity provenance. EMA provides aggregate characterization of the product. The staging projection is available for review before any qualified occurrence is installed.

To reproduce the packet, obtain the three originals identified by URL and SHA-256 in its source fields. The command uses Poppler's `pdftotext` to read the WHO sequence and disulfide table and the EMA characterization. Supply the archived **text** entry for O00754 version 235.

```sh
just stage-man2b1-disulfide \
  --who-pdf "$WHO_PDF" --ema-pdf "$EMA_PDF" --uniprot-entry "$O00754_TXT" \
  | cmp - data/curation/man2b1_disulfide_candidate.json
```

For adjudication, copy the `decision_template` object into a private JSON file. Preserve its candidate ID and resolution digest. Fill in `decision` (`APPROVED`, `DEFERRED`, or `REJECTED`), `reviewer`, `reviewed_at` (YYYY-MM-DD), and `review_notes`. Re-run the command with the same originals and `--decision /path/to/decision.json` to verify the decision against the regenerated candidate. A successful run prints the checked decision. Installation as a canonical example requires a separate reviewed promotion.

See [`research/uniprot-organism-protein-grounding-plan.md`](../../research/uniprot-organism-protein-grounding-plan.md)
for the state machine, evidence tiers, review protocol, and completion criteria.
