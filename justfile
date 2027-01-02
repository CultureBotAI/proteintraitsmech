# ProteinTraitsMech - protein sequence & structure trait knowledge base

set dotenv-load := true
# Needed by the shebang recipes that forward user arguments verbatim (new-history).
# `{{args}}` splices the raw string into the shell, so a summary containing parentheses
# or quotes is re-parsed as shell syntax -- `--summary "a (b)"` is a syntax error, which
# is exactly how the first version of new-history failed. `"$@"` preserves argv.
# Verified safe for the other 156 recipes: none reads a shell positional parameter (the
# only `$3` in this file is inside a single-quoted awk program).
set positional-arguments := true

uniprot_grounding_release := "2026_03"
# InterPro release the DUF discovery-lead lane requires of its own InterPro sidecar.
interpro_grounding_release := "110.0"

# ============== Deep Research ==============

# eLife 109154: immutable, CC-BY-4.0 article and supplementary release.
fetch-elife-metallophores:
    python3 scripts/fetch_source.py https://zenodo.org/api/records/18866949 data/raw/elife_metallophores/zenodo-18866949.json --min-bytes 1000 --contains 'files'
    python3 scripts/fetch_source.py https://zenodo.org/api/records/18866949/files/nrp-metallophore-SI.zip/content data/raw/elife_metallophores/nrp-metallophore-SI.zip --min-bytes 270000000 --prefix-hex 504b --max-time 600
    python3 scripts/fetch_source.py https://cdn.elifesciences.org/articles/109154/elife-109154-v2.pdf data/raw/elife_metallophores/elife-109154-v2.pdf --min-bytes 3000000 --prefix-hex 25504446
    python3 scripts/fetch_source.py https://cdn.elifesciences.org/articles/109154/elife-109154-supp1-v2.xlsx data/raw/elife_metallophores/elife-109154-supp1-v2.xlsx --min-bytes 2800000 --prefix-hex 504b
    python3 scripts/fetch_source.py https://zenodo.org/api/records/18866949/files/enterobactin-NZ_LXER01000006.1285930..305256.zip/content data/raw/elife_metallophores/enterobactin-NZ_LXER01000006.1285930..305256.zip --min-bytes 700000 --prefix-hex 504b
    python3 scripts/fetch_source.py https://zenodo.org/api/records/18866949/files/marinobactin-NZ_MDTQ01000001.12281029..2315030.zip/content data/raw/elife_metallophores/marinobactin-NZ_MDTQ01000001.12281029..2315030.zip --min-bytes 700000 --prefix-hex 504b
    python3 scripts/fetch_source.py https://zenodo.org/api/records/18866949/files/ornicorrugatin-NZ_CP034725.12703749..2753526.zip/content data/raw/elife_metallophores/ornicorrugatin-NZ_CP034725.12703749..2753526.zip --min-bytes 1000000 --prefix-hex 504b

seed-elife-metallophores *args:
    uv run python scripts/seed_elife_metallophores.py {{args}}

acquire-elife-metallophore-examples *args:
    uv run python scripts/acquire_elife_metallophore_examples.py --expect-release 2026_03 {{args}}

resolve-elife-metallophore-examples *args:
    uv run python scripts/ground_uniprot_examples.py elife-resolve {{args}}

promote-elife-metallophore-examples *args:
    uv run python scripts/ground_uniprot_examples.py elife-promote {{args}}

analyze-elife-metallophores *args:
    uv run python scripts/analyze_elife_metallophores.py {{args}}


research_dir := "research"
templates_dir := "templates"

# Provider-based research for one protein trait path, slug, identifier, or label.
research-protein-trait provider target *args="":
    uv run --extra dev python scripts/research_protein_trait.py \
      --provider {{quote(provider)}} --target {{quote(target)}} \
      --template {{templates_dir}}/protein_trait_mechanism_research.md \
      --research-dir {{research_dir}} {{args}}

# Raw deep-research-client provider availability/parameter listing.
research-providers:
    uv run --extra dev deep-research-client providers

# Raw deep-research-client availability/parameter listing for one provider.
research-provider provider:
    uv run --extra dev deep-research-client providers --provider {{quote(provider)}}

# Non-billing provider checks; see docs/DEEP_RESEARCH_PROVIDERS.md.
deep-research-canary provider="all" *args="":
    uv run --extra dev python scripts/deep_research_contract.py {{quote(provider)}} {{args}}

# Rank providers for mechanism or family-grounding work.
deep-research-providers focus="mechanism" *args="":
    uv run --extra dev python scripts/deep_research_provider.py \
      --config conf/deep_research_provider.yaml --focus {{quote(focus)}} {{args}}

# Show one provider's focus-specific fit, capabilities, and availability.
deep-research-provider provider focus="mechanism" *args="":
    uv run --extra dev python scripts/deep_research_provider.py \
      --config conf/deep_research_provider.yaml --provider {{quote(provider)}} \
      --focus {{quote(focus)}} {{args}}

default:
    @just --list --unsorted

# Install package + dev tools
install:
    uv sync --extra dev

# Validate immutable review bundles, including hidden/ignored ones.
check-record-reviews:
    uv run python scripts/record_review.py check

# Check native routes and the shared synthetic save/validation contract.
test-record-reviews:
    uv run --extra dev python -m pytest tests/test_record_review_contract.py -q

# Deterministic machine-readable corpus + generated-site metrics. Does not depend on a
# current Pages build; missing docs/data artifacts are reported as zero.
# Pass flags straight through. A leading positional bound the first flag to
# --output, so `just corpus-stats --workers 4` became `--output '--workers' 4`
# and argparse rejected it confusingly (#539). The script already defaults
# --output to "-", so write `--output FILE` when a file is wanted.
corpus-stats *args:
    uv run python scripts/corpus_stats.py {{args}}

# Audit a built Pages tree against conf/pages_budgets.json.
audit-pages *args:
    uv run python scripts/audit_pages_size.py {{args}}

# Generate Python dataclasses from LinkML schema
gen-schema:
    uv run gen-pydantic src/proteintraitsmech/schema/proteintraitsmech.yaml > src/proteintraitsmech/schema/proteintraitsmech_dataclasses.py

# Bounded research acquisition; dry-run unless --apply, no trait/registry writes.
fetch-amino-acid-properties *args:
    uv run python scripts/fetch_amino_acid_properties.py {{args}}

build-amino-acid-properties *args:
    uv run --extra molecular python scripts/build_amino_acid_properties.py {{args}}

check-amino-acid-properties:
    uv run --extra molecular python scripts/amino_acid_properties.py

fetch-slc10-pilot *args:
    uv run python scripts/fetch_slc10_pilot.py {{args}}

fetch-slc10-models *args:
    uv run --extra molecular python scripts/fetch_slc10_models.py {{args}}

validate-molecular-evidence file:
    uv run --extra molecular python scripts/validate_molecular_evidence.py {{quote(file)}}

build-slc10-pilot *args:
    uv run --extra molecular python scripts/build_slc10_pilot.py {{args}}

build-slc10-docs *args:
    python3 scripts/build_slc10_docs.py {{args}}

consume-molecular-evidence *args:
    uv run --extra molecular python scripts/consume_molecular_evidence.py {{args}}

# Stream single-record diagnostics without replacing the full validation report.
validate file:
    uv run python scripts/validate_strict.py --workers 1 --out - {{quote(file)}}

# Reference LinkML CLI diagnostics (OPEN mode: not the data gate; unknown slots may pass).
validate-reference file:
    uv run linkml-validate -s src/proteintraitsmech/schema/proteintraitsmech.yaml \
      --target-class ProteinTraitRecord {{quote(file)}}

# Validate every YAML under data/traits/. Runs both validate-strict (closed-mode,
# rejects unknown top-level and nested fields) and the migration-safe UniProt
# grounding validator (dereferences every explicit QUALIFIED assertion). Previous
# open-mode implementation ran linkml-validate per
# file via the CLI (scripts/validate_linkml.py, still present for anyone who
# wants the reference-CLI diagnostics), which silently accepted unknown
# fields. See #485.
# Scope to a subset with a path/glob: just validate-all data/traits/sequence/motif
validate-all *args:
    @just validate-strict {{args}}
    @just validate-uniprot-grounding {{args}}

# Strict in-process validation in *closed* mode (rejects unknown fields).
# Emits reports/instance_validation_failures.tsv and exits 1 on any ERROR.
validate-strict *args:
    uv run python scripts/validate_strict.py {{args}}

# Alias — same runner as validate-all; kept for scripts referencing the
# CLI's name directly.
validate-linkml *args:
    @just validate-strict {{args}}

# Cross-object/sequence validation for release-pinned UniProt grounding. Legacy
# examples remain LEGACY_UNVERIFIED during migration; --require-qualified is the
# corpus-completion gate. Durable registries default under data/grounding/: the flat
# protein_registry.jsonl plus the sharded occurrence_evidence.jsonl.d/ and
# qualified_record_bindings.jsonl.d/ directories (#801).
validate-uniprot-grounding *args:
    uv run python scripts/validate_uniprot_grounding.py {{args}}

# Fast structural check of the two sharded grounding registries (#801): listing,
# row placement/order/canonical form, manifests, evidence == bindings key sets, and
# the MAX_SHARD_BYTES tripwire. Rows are not semantically validated; that is
# validate-uniprot-grounding. --root points it at another directory.
# Read-only; prints each registry's logical sha256 (equal to the legacy flat file's).
check-grounding-registries *args:
    uv run python scripts/grounding_registry_layout.py check {{args}}

# One-time (#801): split the flat occurrence_evidence.jsonl and
# qualified_record_bindings.jsonl into their .jsonl.d shard directories, byte-identical
# in logical content. Dry-run by default: prints the JSON plan and round-trip proofs and
# writes nothing. --apply needs a clean data/grounding, holds the registry lock, installs
# both directories and deletes both flat files in one rolled-back transaction, re-checks
# the result, and writes reports/uniprot-grounding/registry-layout-migration-801.json.
# Pin the inputs with --expect-evidence-sha256 / --expect-bindings-sha256. A re-run
# after migration reports "already migrated"; a mixed or partial state is refused.
#
# Shard the flat evidence and bindings registries (#801); dry-run unless --apply
migrate-grounding-registries *args:
    #!/usr/bin/env bash
    set -euo pipefail
    exec uv run python scripts/migrate_grounding_registry_layout.py "$@"

# ============== Curation history (#484) ==============

claw_src := env_var_or_default("CLAW_SRC", "../culturebotai-claw/src")

# Scaffold an append-only history record. NEVER hand-write one: the filename carries a
# collision-free shortid, and the skeleton is schema-valid by construction.
#   just new-history --kind record --slug aak-1-aro3006863 --event EDIT \
#       --outcome changed --summary "..."
#
# Claw's scaffolder is PREFERRED when a checkout is available, so the canonical shape
# keeps being produced across the fleet; scripts/new_history_record.py is the fallback.
# Both write against the same vendored schema that validate-history and CI check.
#
# Scaffold an append-only curation-history record
new-history *args:
    #!/usr/bin/env bash
    set -euo pipefail
    if [ -d "{{claw_src}}/kg_microbe_history" ]; then
      PYTHONPATH="{{claw_src}}" uv run python -m kg_microbe_history new "$@"
    else
      echo "note: no claw checkout at {{claw_src}}; using the local scaffolder." >&2
      uv run python scripts/new_history_record.py "$@"
    fi

# Validate history records against the vendored schema. PRESENCE is advisory (see
# history/README.md); VALIDITY is not -- a record that exists and is malformed fails here
# and in CI.
#
# Validate curation-history records (validity hard, presence advisory)
validate-history *args:
    #!/usr/bin/env bash
    set -euo pipefail
    # `"${1:-history}"`, and NOT a just interpolation of a `target` parameter. An
    # interpolation splices its argument into the shell as raw text, so
    # `just validate-history 'x"; echo pwned; :"'` executed it, and `his$HOME` silently
    # expanded. The `new-history` recipe above carries a comment about exactly that
    # hazard -- and this recipe still had the bug, which is how a lesson gets written
    # down and not applied one screen later.
    # (The comment cannot name the old form literally: doubled braces are interpolation
    # syntax even inside a comment, which is its own small demonstration of the point.)
    target="${1:-history}"
    if [ ! -e "$target" ]; then
      echo "validate-history: '$target' does not exist." >&2
      exit 2
    fi
    if [ -d "$target" ]; then
      if [ -z "$(find "$target" -name '*.yaml' -print -quit)" ]; then
        echo "No history records under '$target'."
        exit 0
      fi
      find "$target" -name '*.yaml' -print0 \
        | xargs -0 uv run linkml-validate \
            --schema src/proteintraitsmech/schema/history.yaml --target-class HistoryRecord
    else
      uv run linkml-validate \
        --schema src/proteintraitsmech/schema/history.yaml --target-class HistoryRecord "$target"
    fi

# Drift check for the files vendored BYTE-IDENTICAL from canonical claw at the immutable
# commit in scripts/.vendored_canon_ref. The claw manifest is the sole artifact list; a
# local edit to any governed path fails here so the fleet's shared modules cannot fork
# silently. Standard-library Python only, with no project dependency installation.
#
# Fail if a governed vendored file has drifted from canonical claw
check-vendored-sync:
    bash scripts/check_vendored_sync.sh

# How far do node labels drift from the ontology's own? (#493)
# MEASUREMENT, not a gate. 15.8% of checked (id, label) pairs mismatch. The largest
# actionable block is corpus-internal: 5,543 of 5,799 `proteintraitsmech:` groundings
# disagree with the record they point at, and that check needs no data/raw, so it is the
# one that could run in CI. See research/id-label-drift-measurement.md -- including two
# corrections where an earlier version of this tool inflated its own headline.
# LOCAL ONLY -- reads data/raw (aro.obo, go.obo, chebi/*.tsv.gz).
measure-id-label-drift *args:
    uv run python scripts/measure_id_label_drift.py {{args}}

# Fleet id-label adapter over causal nodes and canonical examples. Report-first:
# requires locally installed OAK sqlite adapters and emits the known drift backlog.
report-id-labels *args:
    uv run python scripts/validate_id_label_correspondence.py --report reports/id_label_drift.tsv {{args}}

# Blocking, offline subset: proteintraitsmech: node labels resolve against this corpus.
# Pins mismatch count AND identity, so an equal-count swap still fails.
validate-internal-id-labels *args:
    uv run python scripts/validate_internal_id_labels.py {{args}}

# Who may write a trait record, and by what route? (#492)
# Three legitimate routes -- a bulk seeder through record_io.write_record, a registered
# in-place editor through atomic write_validated_record, or a declared bypass with a
# reason -- and anything else is a finding.
# Needs no data/raw: it reads scripts/ and the guard test. CI-able.
audit-writers *args:
    uv run python scripts/audit_writers.py {{args}}

# Check class reachability, axis rules and dangling ranges. Report possible
# string typing issues and unused enum values across traits and profiles.
audit-schema *args:
    uv run python scripts/audit_schema.py "$@"

# Unit tests for the pure helpers (scripts/record_io.py and friends). These do NOT
# touch data/traits - `validate-all` and `audit-graphs` are the data gates.
# Run the unit tests
# -rfEx lists every failed test by name at the end (#500), and prints why a test was
# an expected failure (e.g. a stage pin tracked in an issue),
# which plain -q reduces to an "x".
test *args:
    uv run --extra dev --extra molecular python -m pytest tests/ -rfEx {{args}}

# Static checks over the Python. Gated at ZERO rather than ratcheted from a baseline:
# the 63 pre-existing errors were all trivial (semicolons, `l` as a variable name,
# unused locals, f-strings without placeholders) and are fixed, so there is no number
# to remember and no reason for the count to be anything but zero. See #107.
# Lint the Python
lint *args:
    uv run ruff check scripts/ tests/ {{args}}

# Enforce download.yaml and scripts/source_helpers.yaml as the source/script registry.
# Restrictive terms require an explicit review state; pending #517 decisions are notices.
# Govern the trait-category vocabulary: unknown categories in download.yaml, and
# tokens shared with TraitMech that have drifted apart in meaning (#581). Advisory:
# it reports and exits 0. Pass --fail-on any to make findings blocking.
audit-cross-mech-categories *args:
    uv run python scripts/audit_cross_mech_categories.py {{args}}

# Track the protein examples sibling Mechs carry (#652). The fleet comes from claw's
# manifest; each sibling is read from git objects at origin/main, never its working
# tree. Dry-run by default; --apply replaces the tracked data/cross_mech/ snapshot.
# Pass --fetch to `git fetch` every sibling first. See research/cross-mech-protein-examples.md.
scan-cross-mech-proteins *args:
    uv run python scripts/cross_mech_proteins.py scan {{args}}

# Resolve the snapshot against data/traits: one status per (protein, trait) pair
# (QUALIFIED / LEGACY / ABSENT on the exact record, trait absent, or not a corpus
# namespace) -> reports/cross-mech/. Read-only; writes no trait record.
audit-cross-mech-proteins *args:
    uv run python scripts/cross_mech_proteins.py audit {{args}}

# Protein-first linked examples and available annotated sequences. Includes ignored
# trait records. Projection only: never qualifies proteins or mutates trait YAML.
build-cross-mech-inventory *args:
    uv run python scripts/build_cross_mech_inventory.py {{args}}

# LOCAL ONLY -- reads data/raw/go-basic.obo. Replay every tracked GO true-path edge
# (data/grounding/go_true_path_edges.jsonl) against the local GO release it names, so a
# re-fetched or edited OBO cannot silently disagree with a qualified inheritance (#1002).
check-go-true-path *args:
    uv run python scripts/go_true_path.py check {{args}}

# LOCAL ONLY -- update tracked GO true-path edges whose relation changed in the
# local GO release (e.g. part_of -> is_a). Dry-run by default; pass --apply to write (#1046).
update-go-true-path *args:
    uv run python scripts/go_true_path.py update {{args}}

# Verify the tracked snapshot offline. --local compares sibling checkouts and
# --remote the live default branches and fleet manifest; drift is a NOTICE unless
# --fail-on-drift.
check-cross-mech-proteins *args:
    uv run python scripts/cross_mech_proteins.py check {{args}}

# Read each cross-Mech candidate protein's exact sequence identity from the pinned
# UniProt release (anonymous exact-accession requests). Dry-run plans only; --apply
# reads UniProt and writes reports/uniprot-grounding/cross-mech/discovery.jsonl. This
# is identity, not evidence: the selector-bound registry fetch re-verifies it.
discover-cross-mech-sequences *args:
    uv run python scripts/fetch_cross_mech_proteins.py \
      --uniprot-release {{uniprot_grounding_release}} {{args}}

# Turn every sibling (protein, trait) pair the audit places on an existing record --
# protein absent or unqualified there -- into one grounding-funnel candidate. Dry-run;
# --apply writes reports/uniprot-grounding/cross-mech/candidates.jsonl (ignored).
# Nothing here qualifies: candidates still go select -> fetch -> resolve -> review ->
# promote, and a sibling claim is provenance, never evidence.
stage-cross-mech-candidates *args:
    uv run python scripts/cross_mech_proteins.py candidates \
      --uniprot-release {{uniprot_grounding_release}} {{args}}

# Select one bounded review batch from the cross-Mech queue with the ordinary selector;
# the fetch/resolve/finalize/promote-uniprot-review-batch recipes then apply unchanged.
select-cross-mech-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    uv run python scripts/select_uniprot_review_batch.py \
      --queue reports/uniprot-grounding/cross-mech/candidates.jsonl \
      --batch cross-mech --batch-id {{quote(batch_id)}} "$@"

# DUF discovery-lead lane (research/duf-discovery-leads.md). DUFMech's frozen UniProt
# candidates for Pfam DUF families, pinned by commit and SHA-256 and read from git objects
# in the sibling DUFMech checkout, are discovery leads -- never evidence. Join them to the
# exact Pfam trait records that lack a QUALIFIED example (with the pinned record-content
# gate). Dry-run; --apply writes reports/uniprot-grounding/duf-leads/ (ignored).
audit-duf-leads *args:
    uv run python scripts/duf_leads.py audit {{args}}

# Choose a bounded, deterministic set of target records (--max-records, default 100; keep it equal to the batch bound) and
# read each lead's exact sequence identity from the pinned UniProt release (anonymous
# exact-accession requests). Dry-run plans only; --apply also writes accessions.txt for
# the InterPro crawl below.
discover-duf-leads *args:
    uv run python scripts/duf_leads.py discover \
      --uniprot-release {{uniprot_grounding_release}} {{args}}

# Crawl InterPro for exactly the planned lead accessions into the lane's own sidecar
# (data/raw/align_cache/duf-leads/, ignored), never into the organism-panel frame.
# Dry-run unless --apply; resumable; canary with --limit 1 --apply first.
fetch-duf-interpro-frame *args:
    #!/usr/bin/env bash
    set -euo pipefail
    for argument in "$@"; do
      case "$argument" in
        --accessions|--accessions=*|--out|--out=*|--grouped-out|--grouped-out=*)
          echo "ERROR: DUF crawl argument is fixed by the recipe: $argument" >&2
          exit 2
          ;;
      esac
    done
    python3 scripts/fetch_interpro_frame.py \
      --accessions reports/uniprot-grounding/duf-leads/accessions.txt \
      --out data/raw/align_cache/duf-leads/interpro_frame.json \
      --grouped-out data/raw/align_cache/duf-leads/interpro_grouped_locations.json "$@"

# Turn each planned lead into a funnel candidate only where the pinned InterPro sidecar
# asserts an exact match of the record's own Pfam signature; everything else is a
# reported rejection. Dry-run; --apply writes candidates.jsonl and rejected.jsonl.
stage-duf-candidates *args:
    #!/usr/bin/env bash
    set -euo pipefail
    for argument in "$@"; do
      case "$argument" in
        --interpro-frame|--interpro-frame=*|--interpro-grouped-frame|--interpro-grouped-frame=*|--interpro-release|--interpro-release=*|--uniprot-release|--uniprot-release=*|--out|--out=*)
          echo "ERROR: DUF staging argument is fixed by the recipe: $argument" >&2
          exit 2
          ;;
      esac
    done
    uv run python scripts/duf_leads.py candidates \
      --uniprot-release {{uniprot_grounding_release}} \
      --interpro-release {{interpro_grounding_release}} "$@"

# Select one bounded review batch from the DUF queue with the ordinary selector; then
# fetch-uniprot-review-batch, resolve-duf-review-batch, and the ordinary review,
# finalize and promote recipes. Keep the first batches modest (--max-records 100).
select-duf-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    for argument in "$@"; do
      case "$argument" in
        --queue|--queue=*)
          echo "ERROR: DUF queue is fixed by the recipe" >&2
          exit 2
          ;;
      esac
    done
    uv run python scripts/select_uniprot_review_batch.py \
      --queue reports/uniprot-grounding/duf-leads/candidates.jsonl \
      --batch duf-leads --batch-id {{quote(batch_id)}} "$@"

# Validate the data-source registry
sources-check:
    uv run python scripts/check_sources.py

# Structural-integrity audit of causal graphs
audit-graphs *args:
    uv run python scripts/audit_causal_graphs.py {{args}}

# Identity gate for known strict causal-graph warnings. Lets curated, deliberately
# local label-only nodes remain while failing on warning swaps or new warning sites.
audit-graphs-warnings *args:
    uv run python scripts/audit_causal_graphs.py \
        --warning-baseline audit/causal-graph-warning-baseline.json {{args}}

# Score and rank graph-bearing records by causal-graph completeness and evidence quality
score-graphs *args:
    uv run python scripts/score_causal_graphs.py {{args}}

# Fail on reversible damage and unapplied errata. Count remaining lossy marks separately.
audit-text *args:
    uv run python scripts/audit_text_quality.py {{args}}

# Preview the errata sweep. --apply validates each change and leaves curated records for review.
repair-text *args:
    uv run python scripts/repair_text.py {{args}}

# Audit whether definitions read as prose (#149). Fails on definitions WE composed;
# reports, without failing, the same defects in curator-written source abstracts we
# reproduce faithfully.
audit-prose *args:
    uv run python scripts/audit_prose_quality.py {{args}}

# LLM review of InterPro's unreviewed LLM abstracts (issue #92). Dry-run by default;
# --apply calls the reviewer and appends to data/reviews/. Resumable: a candidate that
# already has a verdict is skipped, so an interrupted run costs only its current batch.
# Run several in parallel with --shard i/n --out <file>.
# Review unpromoted LLM abstracts
review-abstracts *args:
    uv run python scripts/review_llm_abstracts.py review {{args}}

# Applies the PROMOTE verdicts: the abstract becomes `definition`, provenance records
# that it is LLM-generated and LLM-reviewed but NOT curator-reviewed, and the status
# becomes PROPOSED. Deterministic and idempotent - safe to re-run as verdicts arrive.
# Promote reviewed abstracts to definitions
promote-abstracts *args:
    uv run python scripts/review_llm_abstracts.py promote {{args}}

# Review the trait categories each source contributes + flag mis-modelled records
review-categories *args:
    python3 scripts/review_source_categories.py {{args}}

# Seed data/traits/structure/ from the LinkML valuesets LocalStructuralFeature enum.
# Dry-run by default; re-run with --apply to write. Stdlib-only, no uv required.
seed-lsf *args:
    python3 scripts/seed_localstructuralfeature.py {{args}}

# Download the current PROSITE release into data/raw/. The files are
# gitignored — regenerate any time with this recipe.
fetch-prosite:
    mkdir -p data/raw
    python3 scripts/fetch_source.py ftp://ftp.expasy.org/databases/prosite/prosite.dat data/raw/prosite.dat --max-time 300 --min-bytes 1000
    python3 scripts/fetch_source.py ftp://ftp.expasy.org/databases/prosite/prorule.dat data/raw/prorule.dat --max-time 120 --min-bytes 1000
    python3 scripts/fetch_source.py ftp://ftp.expasy.org/databases/prosite/prosite.doc data/raw/prosite.doc --max-time 300 --min-bytes 1000
    python3 scripts/fetch_source.py ftp://ftp.expasy.org/databases/prosite/ps_reldt.txt data/raw/ps_reldt.txt --max-time 30 --min-bytes 10
    @cat data/raw/ps_reldt.txt

# Seed data/traits/ from PROSITE patterns / profiles / ProRules.
# Requires `just fetch-prosite` first. Dry-run by default; --apply to write.
seed-prosite *args:
    python3 scripts/seed_prosite.py {{args}}

# Materialize Pfam clan + PROSITE PDOC grouping nodes (fix dangling parents)
seed-pfam-clans *args:
    python3 scripts/seed_pfam_clans.py {{args}}

seed-prosite-pdoc *args:
    python3 scripts/seed_prosite_pdoc.py {{args}}

# Download the TED (Encyclopedia of Domains) novel + high-symmetry fold
# catalogues from Zenodo (DOI:10.5281/zenodo.13908086, CC-BY 4.0).
fetch-ted:
    mkdir -p data/raw
    python3 scripts/fetch_source.py https://zenodo.org/records/13908086/files/novel_folds_set.domain_summary.tsv.gz data/raw/ted_novel_folds.tsv.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    python3 scripts/fetch_source.py https://zenodo.org/records/13908086/files/high_symmetry_folds_set.domain_summary.tsv.gz data/raw/ted_high_symmetry_folds.tsv.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    @ls -la data/raw/ted_*.tsv.gz

# Seed data/traits/structure/fold/ from the TED novel + high-symmetry fold
# catalogues. Requires `just fetch-ted` first. Dry-run by default.
seed-ted *args:
    python3 scripts/seed_ted.py {{args}}

# Seed data/traits/sequence/disorder/ from DisProt (Tosatto lab).
# CC-BY-4.0. First run fetches the full search JSON and caches to
# data/raw/disprot.entries.json; subsequent runs replay the cache.
seed-disprot *args:
    python3 scripts/seed_disprot.py {{args}}

# Seed data/traits/structure/active_site/mcsa/ from M-CSA (Thornton lab,
# EBI). CC-BY-4.0. First run fetches the paginated JSON API and caches
# to data/raw/mcsa.entries.jsonl; subsequent runs replay the cache.
# Dry-run by default; --apply to write.
seed-mcsa *args:
    python3 scripts/seed_mcsa.py {{args}}

# Seed data/traits/structure/{class,fold,homologous_superfamily,domain}/
# from SCOPe (Berkeley SCOP extension). The berkeley.edu server is
# behind an anti-bot challenge that rejects plain HTTP clients — the
# `fetch-scope` recipe will fail; download the files manually from
# https://scop.berkeley.edu/downloads/ (dir.des.scope.*.txt and
# dir.hie.scope.*.txt) and drop them into data/raw/scope/.
seed-scope *args:
    python3 scripts/seed_scope.py {{args}}

# Download the current ECOD domain list (~689 MB) from UT Southwestern.
# The archive is regenerated weekly on PDB sync; every fetch pulls the
# then-current version. Not gitignored yet; add to .gitignore if it
# grows past 1 GB.
fetch-ecod:
    mkdir -p data/raw
    python3 scripts/fetch_source.py http://prodata.swmed.edu/ecod/distributions/ecod.latest.domains.txt data/raw/ecod.latest.domains.txt --max-time 1800 --min-bytes 1000000
    @ls -la data/raw/ecod.latest.domains.txt

# Seed data/traits/structure/{architecture,homologous_superfamily,
# topology,fold/ecod}/ from the ECOD hierarchy. Emits one record per
# distinct A/X/H/T/F node (~20-30K total) with parent_traits chaining
# through the levels. Requires `just fetch-ecod`.
seed-ecod *args:
    python3 scripts/seed_ecod.py {{args}}

# Reactome pathways (CC0) -> FUNC_PATHWAY.
fetch-reactome:
    mkdir -p data/raw/reactome
    python3 scripts/fetch_source.py https://reactome.org/download/current/ReactomePathways.txt \
      data/raw/reactome/ReactomePathways.txt --max-time 120 --min-bytes 100000 --contains R-HSA-
    python3 scripts/fetch_source.py https://reactome.org/download/current/ReactomePathwaysRelation.txt \
      data/raw/reactome/ReactomePathwaysRelation.txt --max-time 120 --min-bytes 100000 --contains R-HSA-

seed-reactome *args:
    python3 scripts/seed_reactome.py {{args}}

fetch-tcdb:
    mkdir -p data/raw/tcdb
    python3 scripts/fetch_source.py https://www.tcdb.org/cgi-bin/projectv/public/families.py \
      data/raw/tcdb/families.tsv --max-time 120 --min-bytes 10000 --contains 1.A.
    python3 scripts/fetch_source.py https://www.tcdb.org/cgi-bin/substrates/getSubstrates.py \
      data/raw/tcdb/substrates.tsv --max-time 120 --min-bytes 10000 --contains CHEBI:

seed-tcdb *args:
    python3 scripts/seed_tcdb.py {{args}}

# Download the MetalPDB bulk flat file (per-PDB metal sites; CERM, Univ.
# Florence). NO explicit reuse licence — seeded records are flagged; confirm
# terms with CERM before redistribution. ~40 MB gzip, gitignored.
fetch-metalpdb:
    mkdir -p data/raw/metalpdb
    python3 scripts/fetch_source.py "https://metalpdb.cerm.unifi.it/download?t=flatdb&id=flat_db_file.xml.gz" data/raw/metalpdb/flat_db_file.xml.gz --max-time 600 --min-bytes 1000 --prefix-hex 1f8b
    @ls -la data/raw/metalpdb/flat_db_file.xml.gz

# Seed data/traits/structure/metal_site/metalpdb/ — one STRUCT_METAL_SITE class
# per (metal element, nuclearity), aggregated from MetalPDB per-PDB sites.
# Requires `just fetch-metalpdb`. Dry-run by default; --apply to write.
seed-metalpdb *args:
    python3 scripts/seed_metalpdb.py {{args}}

# 3did domain-domain interaction interfaces (IRB Barcelona; no explicit open
# license, FLAGGED) -> STRUCT_INTERFACE. One class per Pfam-pair interface, with
# representative PDBs. Dry-run by default; --apply.
fetch-3did:
    mkdir -p data/raw/3did
    python3 scripts/fetch_source.py https://3did.irbbarcelona.org/download/current/3did_flat.gz data/raw/3did/3did_flat.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    @ls -la data/raw/3did/3did_flat.gz

seed-3did *args:
    python3 scripts/seed_3did.py {{args}}

# BioLiP2 non-redundant ligand-binding-site flat file + ligand table + readme
# (Yang/Zhang group). Free for academic use, no explicit open license (FLAGGED).
fetch-biolip:
    mkdir -p data/raw/biolip
    python3 scripts/fetch_source.py https://zhanggroup.org/BioLiP/download/BioLiP_nr.txt.gz data/raw/biolip/BioLiP_nr.txt.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    gunzip -f data/raw/biolip/BioLiP_nr.txt.gz
    python3 scripts/fetch_source.py https://zhanggroup.org/BioLiP/data/ligand.tsv.gz data/raw/biolip/ligand.tsv.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    gunzip -f data/raw/biolip/ligand.tsv.gz
    python3 scripts/fetch_source.py https://zhanggroup.org/BioLiP/download/readme.txt data/raw/biolip/readme.txt --max-time 60 --min-bytes 100
    @wc -l data/raw/biolip/BioLiP_nr.txt data/raw/biolip/ligand.tsv

fetch-biolip-sifts *args:
    uv run python scripts/fetch_biolip_residue_sifts.py {{args}}

# Read-only, stdout-only BioLiP source residue to SIFTS UniProt mapping stage.
stage-biolip-sifts-mappings *args:
    uv run python scripts/stage_biolip_sifts_mappings.py {{args}}

# Replay the MAN2B1 product evidence or check a curator's decision on the resulting candidate.
stage-man2b1-disulfide *args:
    #!/usr/bin/env bash
    exec uv run python scripts/stage_man2b1_disulfide.py "$@"

# Reproduce the single PDXK variant/site candidate from private, pinned inputs.
stage-pdxk-site-canary *args:
    #!/usr/bin/env bash
    extra=()
    for arg in "$@"; do
        case "$arg" in
            --pdxk-receipt-root|--pdxk-receipt-root=*) extra=(--extra molecular);;
        esac
    done
    exec uv run "${extra[@]}" python scripts/stage_pdxk_site_canary.py "$@"

# Fetch release-pinned UniProt references for BioLiP/SIFTS mapping candidates.
fetch-biolip-sifts-uniprot *args:
    uv run python scripts/fetch_biolip_sifts_uniprot_references.py \
      --expect-release {{uniprot_grounding_release}} {{args}}

# Aggregate BioLiP rows into ligand-keyed STRUCT_BINDING_SITE classes.
# Requires `just fetch-biolip` first. Dry-run by default; --apply to write.
seed-biolip *args:
    python3 scripts/seed_biolip.py {{args}}

fetch-cog:
    mkdir -p data/raw/cog
    python3 scripts/fetch_source.py https://ftp.ncbi.nlm.nih.gov/pub/COG/COG2020/data/cog-20.def.tab \
      data/raw/cog/cog-20.def.tab --max-time 120 --min-bytes 100000 --contains COG
    python3 scripts/fetch_source.py https://ftp.ncbi.nlm.nih.gov/pub/COG/COG2020/data/fun-20.tab \
      data/raw/cog/fun-20.tab --max-time 60 --min-bytes 300 --contains Translation

seed-cog *args:
    python3 scripts/seed_cog.py {{args}}

# SEED subsystems via BV-BRC subsystem_ref (US Gov public domain) -> FUNC_PATHWAY.
fetch-seed-subsystems:
    mkdir -p data/raw/seed_subsystems
    python3 scripts/fetch_source.py 'https://www.bv-brc.org/api/subsystem_ref/?limit(25000)&http_accept=application/json' \
      data/raw/seed_subsystems/subsystem_ref.json --max-time 300 --min-bytes 100000 --header 'Accept: application/json' --contains subsystem_id

seed-seed-subsystems *args:
    python3 scripts/seed_seed_subsystems.py {{args}}

fetch-rhea:
    mkdir -p data/raw/rhea
    python3 scripts/fetch_source.py 'https://www.rhea-db.org/rhea?query=&columns=rhea-id,equation,chebi-id,ec&format=tsv' \
      data/raw/rhea/rhea-reactions.tsv --max-time 300 --min-bytes 1000000 --contains RHEA:

# Exact release-141 direction quartet used by cross-Mech and native Rhea grounding.
# Recover from the historical archive; a changed live export cannot replace the pin.
fetch-rhea-directions:
    python3 scripts/fetch_rhea_directions.py

seed-rhea *args:
    python3 scripts/seed_rhea.py {{args}}

fetch-ec:
    mkdir -p data/raw/ec
    python3 scripts/fetch_source.py https://ftp.expasy.org/databases/enzyme/enzyme.dat \
      data/raw/ec/enzyme.dat --max-time 120 --min-bytes 1000000 --contains 'ID   '
    python3 scripts/fetch_source.py https://ftp.expasy.org/databases/enzyme/enzclass.txt \
      data/raw/ec/enzclass.txt --max-time 60 --min-bytes 10000 --contains Oxidoreductases

seed-ec *args:
    python3 scripts/seed_ec.py {{args}}

fetch-chebi:
    mkdir -p data/raw/chebi
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/chebi/flat_files/compounds.tsv.gz data/raw/chebi/compounds.tsv.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/chebi/flat_files/chemical_data.tsv.gz data/raw/chebi/chemical_data.tsv.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/chebi/flat_files/structures.tsv.gz data/raw/chebi/structures.tsv.gz --max-time 600 --min-bytes 1000 --prefix-hex 1f8b
    # relation.tsv.gz (is_a / has_role edges) drives the cofactor role subtree
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/chebi/flat_files/relation.tsv.gz data/raw/chebi/relation.tsv.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b

# Build docs/data/chebi.json (name/formula/InChIKey for referenced ChEBI ids)
build-chebi:
    python3 scripts/build_chebi_sidecar.py

# Seed cofactor-requirement traits from the ChEBI `cofactor` role subtree
# (CHEBI:23357) -> FUNC_COFACTOR_REQUIREMENT. Requires `just fetch-chebi`.
# Then align with the sibling projects' cofactor vocabularies (MicroGrowAgents +
# PFAS) and write data/mappings/cofactor_crosswalk.tsv. Dry-run by default.
seed-cofactor *args:
    @: "${MICROGROWAGENTS_ROOT:?Set MICROGROWAGENTS_ROOT to the MicroGrowAgents checkout containing data/references/cofactors_*.tsv}"
    python3 scripts/seed_chebi_cofactor.py {{args}}
    python3 scripts/seed_cofactor_alignment.py {{args}}

# Curated stable complexes from the EBI Complex Portal (CC0, per-species
# ComplexTAB) -> FUNC_INTERACTION_PARTNER (members as has_part edges).
fetch-complexportal:
    mkdir -p data/raw/complexportal
    base=https://ftp.ebi.ac.uk/pub/databases/intact/complex/current/complextab; \
    for f in $(curl -sSLf --max-time 60 $base/ | grep -oE '[0-9_a-z]+\.tsv'); do \
      curl -sSLf --max-time 60 -o data/raw/complexportal/$f $base/$f; done
    @ls data/raw/complexportal/*.tsv | wc -l

seed-complexportal *args:
    python3 scripts/seed_complexportal.py {{args}}

# Apply the accession-scoped scientific erratum; dry-run unless --apply.
repair-complexportal-errata *args:
    uv run python scripts/repair_complexportal_errata.py {{args}}

# Bounded source-reviewed structural fields; dry-run unless --apply.
curate-structural-traits *args:
    uv run python scripts/curate_structural_traits.py {{args}}

# --- Round-4 sources (research/protein-trait-sources-round4.md) ---

# UniProtKB controlled-vocabulary Keywords (CC-BY 4.0) -> class-level
# FUNC_BINDING_CAPACITY (Ligand) / FUNC_ENVIRONMENTAL_RESPONSE / SEQ_TARGETING_SIGNAL.
fetch-uniprot-keywords:
    mkdir -p data/raw/uniprot_keywords
    python3 scripts/fetch_source.py https://ftp.uniprot.org/pub/databases/uniprot/current_release/knowledgebase/complete/docs/keywlist.txt \
      data/raw/uniprot_keywords/keywlist.txt --max-time 120 --min-bytes 100000 --contains KW-
    @wc -l data/raw/uniprot_keywords/keywlist.txt

seed-uniprot-keywords *args:
    python3 scripts/seed_uniprot_keywords.py {{args}}

# OPM membrane-protein classification (CC-BY 3.0) -> MIXED_TRANSMEMBRANE / STRUCT_CLASS.
# Fetches the OPM REST backend JSON (types + per-classtype detail with nested
# superfamilies). Seeds the classification terms, not the per-PDB instances.
fetch-opm:
    mkdir -p data/raw/opm
    base=https://opm-back.cc.lehigh.edu/opm-backend; \
    curl -sSLf --max-time 30 -o data/raw/opm/types.json "$base/types"; \
    curl -sSLf --max-time 30 -o data/raw/opm/classtypes.json "$base/classtypes?pageSize=50"; \
    for id in $(python3 -c "import json;print(' '.join(str(o['id']) for o in json.load(open('data/raw/opm/classtypes.json'))['objects']))"); do \
      curl -sSLf --max-time 30 -o data/raw/opm/classtype_$id.json "$base/classtypes/$id"; done
    @ls data/raw/opm/classtype_*.json | wc -l

seed-opm *args:
    python3 scripts/seed_opm.py {{args}}

# OrthoDB v12 orthologous groups (CC-BY 4.0) -> FUNC_ORTHOLOG_GROUP. Scoped by
# --level (default broad domain clades) + capped (--limit); the OGs table is ~128 MB.
fetch-orthodb:
    mkdir -p data/raw/orthodb
    python3 scripts/fetch_source.py https://data.orthodb.org/v12/download/odb_data_dump/odb12v2_OGs.tab.gz data/raw/orthodb/odb12v2_OGs.tab.gz --max-time 600 --min-bytes 1000 --prefix-hex 1f8b
    python3 scripts/fetch_source.py https://data.orthodb.org/v12/download/odb_data_dump/odb12v2_levels.tab.gz data/raw/orthodb/odb12v2_levels.tab.gz --max-time 60 --min-bytes 1000 --prefix-hex 1f8b
    @ls -la data/raw/orthodb/*.gz

seed-orthodb *args:
    python3 scripts/seed_orthodb.py {{args}}

# OMA hierarchical orthologous groups (CC-BY 4.0) -> FUNC_ORTHOLOG_GROUP. The
# seeder pages the OMA REST API (level-scoped, named HOGs) and caches to
# data/raw/oma/; no separate fetch step. Overlaps OrthoDB (downstream dedup).
seed-oma *args:
    python3 scripts/seed_oma.py {{args}}

# IEDB linear-peptide epitopes (CC-BY 4.0) -> SEQ_EPITOPE. Aggregates the
# ~2M-row epitope export (1 GB) to UniProt-grounded epitope classes, capped.
fetch-iedb:
    mkdir -p data/raw/iedb
    python3 scripts/fetch_source.py "https://www.iedb.org/downloader.php?file_name=doc/epitope_full_v3.zip" data/raw/iedb/epitope_full_v3.zip --max-time 300 --min-bytes 1000000 --prefix-hex 504b
    cd data/raw/iedb && unzip -o -q epitope_full_v3.zip
    @ls -la data/raw/iedb/epitope_full_v3.csv

seed-iedb *args:
    python3 scripts/seed_iedb.py {{args}}

# Validate data/methods/methods.yaml + build docs/data/methods.json (detection methods)
build-methods:
    python3 scripts/build_methods.py

# Build data/equivalence/cross_source.tsv — biolink:close_match edges from the
# InterPro member-DB integration (Phase 1 of research/entry-merge-methods-round1).
# Reads docs/data/records.*.json (run `just build-docs` first) + interpro.xml.gz.
build-equivalence:
    python3 scripts/build_equivalence.py

# Build data/equivalence/function.tsv — cross-source biolink:close_match edges
# for FUNCTION records sharing an ontology anchor (EC leaf / RHEA / ARO / TCDB /
# MI), same-category + cross-source only (cross-source-comparison-review-1 §4).
build-function-equivalence:
    python3 scripts/build_function_anchor_equivalence.py

# Build data/equivalence/orthology.tsv — cross-source biolink:close_match edges
# relating OrthoDB / OMA / COG / KOG FUNC_ORTHOLOG_GROUP records that share a
# functional name (relate-only, never merge; issue #20). Generic names capped.
build-orthology-equivalence *args:
    python3 scripts/build_orthology_equivalence.py {{args}}

# Build the residue-frame alignment overlays: seq_struct_alignment.tsv (signature/
# domain/fold edges) + seq_struct_func_sites.tsv (Path 1 — residue-localized
# FUNCTION sites ↔ each other and ↔ the SEQ signatures / STRUCT folds that host
# them). Records sharing an exact canonical-example protein_id whose coordinates
# overlap on the shared UniProt residue frame; relate-only, never a merge
# (research/sequence-structure-function-alignment-analysis-1.md §2 path 1).
#   --providers stored           offline default (pattern hits + own-category FT)
#   --providers stored,interpro,sifts,biolip   full crawl (queries EBI APIs,
#       caches to data/raw/align_cache/; `biolip` maps BioLiP binding residues →
#       UniProt via SIFTS — the ~5.5k STRUCT_BINDING_SITE workhorse)
#   --dry-run for stats; --selftest for offline unit tests.
build-seq-struct-alignment *args:
    python3 scripts/build_sequence_structure_alignment.py {{args}}

# Build data/equivalence/seq_struct_comembership.tsv — Path 2 (whole-protein
# co-membership). SEQUENCE signatures and STRUCT_FOLD records share NO exemplar
# proteins, so the residue-frame path (above) can't connect them. This links a
# signature to the CATH structural-classification record its exemplar proteins are
# consistently classified into (family_classifications CATH id → a STRUCTURE record
# grounded to that CATH). Entity-level `biolink:related_to`, relate-only, never a
# merge. Offline. --min-fraction / --max-cath / --anchor-cap tune the quality gate.
build-seq-struct-comembership *args:
    python3 scripts/build_seq_struct_comembership.py {{args}}

# Build data/equivalence/pathway.tsv — SEED↔Reactome FUNC_PATHWAY equivalence
# from two parallel signals: shared GO biological-process anchor (close_match)
# and constituent EC-set Jaccard (overlaps / close_match). Requires the pathway
# records to be GO-BP / EC grounded first.
build-pathway-equivalence:
    python3 scripts/build_pathway_overlap_equivalence.py

# GO → ChEBI mapping (go-plus logical-definition cross-products) → data/mappings/
# go2chebi.tsv. The .obo/current/snapshot go-plus endpoints 403 to bots; the JSON
# 200s. The tiny TSV is tracked so the docs build needs no 135 MB refetch.
build-go2chebi:
    curl -sSLf -A "Mozilla/5.0" --max-time 300 -o data/raw/go-plus.json https://purl.obolibrary.org/obo/go/extensions/go-plus.json
    python3 scripts/build_go2chebi.py

# Seed the secondary-structure (2°) trait taxonomy — elements / arrangements /
# turns / local + super-secondary motifs — with topology-string representations
# (research/cross-source-comparison-review-1.md). Dry-run by default.
seed-secondary-structure *args:
    python3 scripts/seed_secondary_structure.py {{args}}

# Bounded, evidence-reviewed new structural classes; dry-run by default.
# See research/structural-discovery-20261028/ and writer findings #1204.
seed-structural-discovery *args:
    uv run python scripts/seed_structural_discovery.py {{args}}

# Phase 2 — member-set (Jaccard) overlap between un-integrated signatures.
# Fetches Swiss-Prot member sets from UniProt (cached), blocks on shared
# members, emits data/equivalence/member_overlap.tsv + MERGE candidates.
# Bound a run with --category / --limit; whole-corpus is a long batched job.
build-member-overlap *args:
    python3 scripts/build_member_overlap.py {{args}}

# Phase 3 — structural (Foldseek TM-score) equivalence across CATH/SCOPe/ECOD/
# TED. `--enrich-ted --apply` writes structural_geometry_representations onto TED
# records (no tools); `--derive-ted` builds the representative manifest; the
# default run needs `foldseek` on PATH + AlphaFold model downloads.
build-structural-equivalence *args:
    python3 scripts/build_structural_equivalence.py {{args}}

# Secondary-structure (2°) equivalence — compares STRUCT_SECONDARY entries by
# their topology_string / DSSP-string representation → data/equivalence/
# secondary_structure.tsv. Cross-source by default; --allow-same-source explores.
build-secondary-structure-equivalence *args:
    python3 scripts/build_secondary_structure_equivalence.py {{args}}

# Text-embed every record into a 1024-d vector with a local model (needs the
# `embed` extra: uv sync --extra embed). Reads the docs shards → writes
# data/embeddings/ (gitignored). ~10 min for the full corpus on Apple-Silicon.
embed *args:
    python3 scripts/embed_records.py {{args}}

# Nearest-neighbor "related traits" from the embeddings → docs/data/neighbors.*
# (browser) + Tier-5 semantic merge candidates. Run `just embed` first.
embed-neighbors *args:
    python3 scripts/embed_neighbors.py {{args}}

# UMAP 2-D corpus map + clusters from the embeddings → docs/data/corpus_map.json.
embed-map *args:
    python3 scripts/embed_map.py {{args}}

# ESM-2 (650M, pinned revision) sequence embeddings of every canonical-example
# protein → data/embeddings/esm2/ (gitignored). Issue #508. FP32 on MPS; long
# sequences are windowed, never truncated. Cached by sequence SHA-256, so a
# re-run only embeds new sequences. ~1 h for the full corpus on Apple-Silicon.
#   just embed-sequences --limit 5 --verify-cpu 5    # canary first
embed-sequences *args:
    python3 scripts/embed_sequences.py {{args}}

# Taxon + domain of life for the embedded example proteins, from UniProt's accessions
# endpoint → data/raw/uniprot_lineage/ (gitignored). Labels for the sequence map only;
# writes no record. Dry-run plan by default. Run `just embed-sequences` first. (#712)
#   just fetch-uniprot-lineage --apply --limit 25    # canary first
fetch-uniprot-lineage *args:
    python3 scripts/fetch_uniprot_lineage.py {{args}}

# PaCMAP 2-D sequence-similarity map of the canonical-example proteins from the
# ESM-2 embeddings → docs/data/sequence_map.json, coloured by domain of life. Run
# `just embed-sequences` and `just fetch-uniprot-lineage --apply` first (or pass
# --colour axis). --prep / --pca / --neighbors defaults come from `just sweep-sequence-map`.
sequence-map *args:
    python3 scripts/build_sequence_map.py {{args}}

# Which preprocessing and layout settings keep the most structure? Grid over prep ×
# PCA width × neighbours, ranked on CATH superfamily with EC reported as the label
# not used to choose, and a multi-seed comparison of the default against the best.
# Read-only apart from --out. ~10 min. (#711)
sweep-sequence-map *args:
    python3 scripts/sweep_sequence_map.py {{args}}

# Does the sequence map recover CATH structure better than the trait-based
# protein map? Neighbour-purity lifts (organism / CATH class / CATH superfamily /
# EC class / EC sub-subclass) on the proteins both maps share, in the raw,
# centred, layout-input and 2-D spaces. --control-map adds a protein map built with
# `build_protein_map.py --exclude-prefix CATH`; --protein-space / --control-space add
# the trait map's own SVD space (`build_protein_map.py --dump-space DIR`);
# --breakdown adds bootstrap intervals by domain count and sequence length. Read-only.
measure-sequence-map *args:
    python3 scripts/measure_sequence_map.py {{args}}

fetch-repeatsdb:
    mkdir -p data/raw/repeatsdb
    python3 scripts/fetch_source.py https://repeatsdb.org/api/production/classification \
      data/raw/repeatsdb/classification.json --max-time 60 --min-bytes 1000 --contains '"name"'

seed-repeatsdb *args:
    python3 scripts/seed_repeatsdb.py {{args}}

# Per-structure annotations → classification→member-PDB index (pages the whole
# /api/production/annotations set; ~475 requests). Feeds enrich_repeatsdb_member_reps.
fetch-repeatsdb-annotations:
    python3 scripts/fetch_repeatsdb_annotations.py

# CAZy family classification + resource content (scrapes ~537 per-family cazy.org
# pages: clan, mechanism, fold, activities/EC). © CAZy — academic use, FLAGGED.
fetch-cazy-families:
    python3 scripts/fetch_cazy_families.py

seed-cazy *args:
    python3 scripts/seed_cazy.py {{args}}

fetch-ncbifam:
    mkdir -p data/raw/ncbifam
    python3 scripts/fetch_source.py https://ftp.ncbi.nlm.nih.gov/hmm/current/hmm_PGAP.tsv \
      data/raw/ncbifam/hmm_PGAP.tsv --max-time 120 --min-bytes 1000000 --contains ncbi_accession

# Install the PGAP 20.0 enolase family model for the one-protein control.
fetch-ncbifam-enolase-model:
    python3 scripts/fetch_source.py https://ftp.ncbi.nlm.nih.gov/hmm/20.0/hmm_PGAP.HMM/TIGR01060.2.HMM data/raw/ncbifam/20.0/TIGR01060.2.HMM --sha256 0971ed766819f2fa39f6576ef0c45a7327ae2bb25be5952e39e5ab2fc5913216

# Install the full release of individually addressable PGAP profiles as a compressed archive.
fetch-ncbifam-models:
    python3 scripts/fetch_source.py https://ftp.ncbi.nlm.nih.gov/hmm/20.0/hmm_PGAP.HMM.tgz data/raw/ncbifam/20.0/hmm_PGAP.HMM.tgz --max-time 900 --prefix-hex 1f8b --sha256 dda5bf4a12916704374b04254e296ded647a89429d26d5bba6d16b149d7e50cc

seed-ncbifam *args:
    python3 scripts/seed_ncbifam.py {{args}}

# ORDER MATTERS: the two round-16 builders must run before the round-17 M-CSA
# join, which appends a second graph to records they create. Each builder skips on
# its own graph_id, so a wrong order no longer locks a record out, but it would
# still leave the reaction chemistry missing until re-run.
# Build the Rhea/EC reaction-chemistry graphs and the M-CSA residue join, in order
build-reaction-graphs *args:
    python3 scripts/build_rhea_causal_graphs.py {{args}}
    python3 scripts/build_ec_causal_graphs.py {{args}}
    python3 scripts/build_rhea_mcsa_residue_graphs.py {{args}}

fetch-panther:
    mkdir -p data/raw/panther
    python3 scripts/fetch_source.py http://data.pantherdb.org/ftp/hmm_classifications/current_release/PANTHER19.0_HMM_classifications \
      data/raw/panther/PANTHER19.0_HMM_classifications --max-time 900 --min-bytes 1000000 --contains PTHR

seed-panther *args:
    python3 scripts/seed_panther.py {{args}}

fetch-cdd:
    mkdir -p data/raw/cdd
    python3 scripts/fetch_source.py https://ftp.ncbi.nlm.nih.gov/pub/mmdb/cdd/cddid_all.tbl.gz \
      data/raw/cdd/cddid_all.tbl.gz --max-time 120 --min-bytes 1000000 --prefix-hex 1f8b
    python3 scripts/fetch_source.py https://ftp.ncbi.nlm.nih.gov/pub/mmdb/cdd/family_superfamily_links \
      data/raw/cdd/family_superfamily_links --max-time 60 --min-bytes 100000 --contains cl

seed-cdd *args:
    python3 scripts/seed_cdd.py {{args}}

fetch-ideal:
    mkdir -p data/raw/ideal
    python3 scripts/fetch_source.py https://www.ideal-db.org/IDEAL.xml.gz \
      data/raw/ideal/IDEAL.xml.gz --max-time 90 --min-bytes 100000 --prefix-hex 1f8b

seed-ideal *args:
    python3 scripts/seed_ideal.py {{args}}

fetch-elm:
    mkdir -p data/raw/elm
    python3 scripts/fetch_source.py http://elm.eu.org/elms/elms_index.tsv \
      data/raw/elm/elm_classes.tsv --max-time 60 --min-bytes 10000 --contains ELMIdentifier
    python3 scripts/fetch_source.py 'http://elm.eu.org/instances.tsv?q=*' \
      data/raw/elm/elm_instances.tsv --max-time 90 --min-bytes 100000 --contains InstanceLogic

seed-elm *args:
    python3 scripts/seed_elm.py {{args}}

# Read-only, stdout-only ELM source-native occurrence and ProteinReference stage.
stage-elm-source-native *args:
    uv run python scripts/stage_elm_source_native_grounding.py {{args}}

# Read-only, stdout-only DisProt IDPO source-native candidate stage.
stage-disprot-source-native *args:
    uv run --frozen --offline --no-sync python scripts/stage_disprot_source_native_grounding.py {{args}}

# Read-only, stdout-only ComplexPortal candidate and ProteinReference-request stage.
stage-complexportal-source-native *args:
    uv run --frozen --offline --no-sync python scripts/stage_complexportal_grounding_candidates.py {{args}}

# Read-only, stdout-only SCOPe SQ candidate and ProteinReference-request stage.
stage-scope-source-native *args:
    uv run --frozen --offline --no-sync python scripts/stage_scope_sq_grounding_candidates.py {{args}}

# Read-only, stdout-only CATH annotation-discovery, native-blocker, and ProteinReference-request stage.
stage-cath-grounding-discovery *args:
    uv run --frozen --offline --no-sync python scripts/stage_cath_grounding_candidates.py {{args}}

fetch-merops:
    mkdir -p data/raw/merops
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/merops/current_release/pepunit.lib \
      data/raw/merops/pepunit.lib --max-time 300 --min-bytes 1000000
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/merops/current_release/Substrate_search.txt \
      data/raw/merops/Substrate_search.txt --max-time 300 --min-bytes 1000000

# Seed protease cleavage-site specificity from MEROPS Substrate_search.txt →
# one SEQ_CLEAVAGE_SITE class per peptidase (P4–P4' consensus). Requires
# `just fetch-merops`. Dry-run by default; --apply / --min-cleavages N.
seed-merops-cleavage *args:
    python3 scripts/seed_merops_cleavage.py {{args}}

seed-merops *args:
    python3 scripts/seed_merops.py {{args}}

# Curated RiPP leader-peptide classes (no fetch)
seed-ripp *args:
    python3 scripts/seed_ripp.py {{args}}

# UniProt peptide feature-type classes (SIGNAL/TRANSIT/PROPEP/… + protein examples)
seed-uniprot-peptides *args:
    python3 scripts/seed_uniprot_peptide_classes.py {{args}}

# Curated foundational sequence/structural/mixed protein trait classes + GO cross-Mech resolution
seed-foundational-traits *args:
    uv run python scripts/seed_foundational_traits.py {{args}}

# ARO (Antibiotic Resistance Ontology, CC-BY) -> FUNC_RESISTANCE (seed-obo aro).
fetch-aro:
    mkdir -p data/raw/aro
    python3 scripts/fetch_source.py https://raw.githubusercontent.com/arpcard/aro/master/src/ontology/aro.obo \
      data/raw/aro/aro.obo --max-time 120 --min-bytes 1000000 --contains 'id: ARO:'

# Enrich ARO determinant records with inherited drug-class + mechanism relations
# (CARD confers_resistance_to_drug_class / participates_in, walked up the is_a
# ancestry) as trait_relations — so causal-graph rounds can transcribe the
# resistance shape instead of researching each gene. Idempotent (skips records that
# already have trait_relations); dry-run by default, --apply to write. Needs aro.obo.
enrich-aro-resistance *args:
    python3 scripts/enrich_aro_resistance.py {{args}}

# Auto-DRAFT determinant→mechanism→phenotype causal graphs for ARO records from
# their enriched trait_relations (round-4). Drafts stay SEEDED and carry no verbatim
# snippets (curator adds those before REVIEWED); `audit-graphs --strict` flags them.
# Skips records that already have a hand-curated causal_graphs block. --apply to write.
draft-aro-causal-graphs *args:
    python3 scripts/draft_aro_causal_graphs.py {{args}}

# Curator promotion pass: turn a whole AMR gene family's auto-DRAFT graphs into
# REVIEWED graphs by attaching the family's verbatim literature snippets (one curated
# evidence set promotes every family member). Snippets live in FAMILY_SNIPPETS in the
# script, keyed by family ARO id. --apply to write; --family <ARO:id> required.
# e.g. just promote-family-drafts --family ARO:3000059 --apply   (KPC beta-lactamase)
# --repromote includes prior promotions. --repromote-edited also allows replacing
# edits and other families' graphs. --force-repromote lifts only the count limit.
promote-family-drafts *args:
    python3 scripts/promote_family_drafts.py {{args}}

# Check every family config's claims against the records it would promote (#201).
# Ancestry says the records are RELATED; it does not say the config's MECHANISM is true
# of each one, and three rounds shipped or nearly shipped graphs where it was not --
# every one of them schema-valid, fully grounded and snippet-cited. Two checks: every KB
# CURIE a config grounds a node to must resolve to a record, and each family's optional
# `precondition` must hold for every candidate. Writes nothing; exits non-zero on any
# problem. ~1 minute for all families (the corpus index is built once).
# LOCAL ONLY -- needs data/raw/aro/aro.obo for ancestry, and data/raw is gitignored, so
# this cannot run in CI. Run it before a promotion round, not as a merge gate.
verify-family-drafts *args:
    python3 scripts/promote_family_drafts.py --verify-all {{args}}

# Download the CATH classification names (C/A/T/H hierarchy nodes; CC-BY 4.0).
fetch-cath:
    python3 scripts/fetch_source.py \
      https://download.cathdb.info/cath/releases/all-releases/v4_4_0/cath-classification-data/cath-names-v4_4_0.txt \
      data/raw/cath/cath-names.txt \
      --min-bytes 400000 \
      --sha256 9a7b68548a4b755ceda673cfcaba3f19733e1d571f6fafca34e54f62675cdd3a \
      --contains 'CATH VERSION: v4.4.0'
    @wc -l data/raw/cath/cath-names.txt

# Seed the CATH structural hierarchy (Class/Architecture/Topology/Homologous
# superfamily). Requires `just fetch-cath`. Dry-run by default; --apply.
seed-cath *args:
    python3 scripts/seed_cath.py {{args}}

# Download the SCOPe parseable files (des + hie; the berkeley host serves
# these fine over https now). Then `just seed-scope --apply`.
fetch-scope-parse:
    mkdir -p data/raw/scope
    python3 scripts/fetch_source.py https://scop.berkeley.edu/downloads/parse/dir.des.scope.2.08-stable.txt \
      data/raw/scope/dir.des.scope.2.08-stable.txt --max-time 120 --min-bytes 1000000
    python3 scripts/fetch_source.py https://scop.berkeley.edu/downloads/parse/dir.hie.scope.2.08-stable.txt \
      data/raw/scope/dir.hie.scope.2.08-stable.txt --max-time 120 --min-bytes 1000000
    # dir.com carries the fold-level structural descriptions (enrich_scop_structural_defs.py)
    python3 scripts/fetch_source.py https://scop.berkeley.edu/downloads/parse/dir.com.scope.2.08-stable.txt \
      data/raw/scope/dir.com.scope.2.08-stable.txt --max-time 120 --min-bytes 10000
    @ls -la data/raw/scope/

# Download InterPro entries + hierarchy (public domain). Only the small
# entry/abstract/hierarchy files — NOT the multi-TB match files.
fetch-interpro:
    mkdir -p data/raw/interpro
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/interpro/current_release/entry.list data/raw/interpro/entry.list --max-time 120 --min-bytes 1000
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/interpro/current_release/ParentChildTreeFile.txt data/raw/interpro/ParentChildTreeFile.txt --max-time 120 --min-bytes 1000
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/interpro/current_release/interpro.xml.gz data/raw/interpro/interpro.xml.gz --max-time 600 --min-bytes 1000000 --prefix-hex 1f8b
    @ls -la data/raw/interpro/

# Fetch InterPro member-database signature lists (PIRSF/PRINTS/SSF/SFLD/SMART/HAMAP)
# from the EBI API. The FTP has no per-member-DB file, and SUPERFAMILY has no name
# at all in interpro.xml.gz -- see the script docstring. Dry-run by default.
fetch-interpro-members *args:
    uv run python scripts/fetch_interpro_members.py {{args}}

# Replay the exact allowlisted PRINTS API/KDAT/hierarchy/InterPro-XML snapshot.
# No network; dry-run unless --apply installs the canonical derived manifest files.
verify-prints-snapshot *args:
    uv run python scripts/prints_snapshot.py {{args}}

# Replay the pinned SFLD HMM/profile-site/hierarchy source model.
# No network; dry-run unless --apply installs its canonical ignored manifest.
verify-sfld-release *args:
    uv run python scripts/sfld_release.py {{args}}

# Install the three release-4 inputs used by the direct SFLD search.
fetch-sfld-models:
    #!/usr/bin/env bash
    set -euo pipefail
    base=https://ftp.ebi.ac.uk/pub/databases/interpro/databases/sfld/4
    dest=data/raw/interpro_members
    python3 scripts/fetch_source.py "$base/sfld.hmm" "$dest/sfld.hmm" --sha256 e011a4139e6477a526710b32e8aeaa68203329c799305b015ec35c3b6d09672f
    python3 scripts/fetch_source.py "$base/sfld_sites.annot" "$dest/sfld_sites.annot" --sha256 60ee2408e5bb2bed2eba4ee2101e219b74dcee7abb2bc03aba9e3e905dcf8c66
    python3 scripts/fetch_source.py "$base/sfld_hierarchy_flat.txt" "$dest/sfld_hierarchy_flat.txt" --sha256 e9d379421227fb9eb3c5eb259d2a925c321a7bf1e697055d361f7397b53f86b9

# Private, release-pinned search targets. Keep separate from the reviewed ISA selector.
fetch-proteome-panel *args:
    #!/usr/bin/env bash
    exec uv run python scripts/adhoc/prepare_proteome_panel.py fetch "$@"

proteome-panel *args:
    #!/usr/bin/env bash
    exec uv run python scripts/adhoc/prepare_proteome_panel.py "$@"

# Select a deterministic, release-pinned Swiss-Prot pilot cohort for ISA scans.
select-swiss-prot-pilot *args:
    #!/usr/bin/env bash
    exec uv run python scripts/select_swiss_prot_pilot.py "$@"

# Project one registered protein and record which parent-registry bytes supplied it.
project-sequence-registry *args:
    #!/usr/bin/env bash
    exec uv run python scripts/adhoc/project_sequence_registry.py "$@"

# Print a plan, or execute a previously saved plan with --execution-plan and --apply.
run-sfld-hmmsearch *args:
    #!/usr/bin/env bash
    exec uv run python scripts/run_sfld_hmmsearch.py "$@"

# Replay an installed SFLD receipt using the input and output copies in the run.
verify-sfld-hmmsearch run_dir:
    #!/usr/bin/env bash
    exec uv run python scripts/validate_sfld_hmmsearch_receipt.py \
      --receipt "$1/selected-domain.receipt.json" --executable "$1/hmmsearch" \
      --version-stdout "$1/hmmsearch-version.stdout" --version-stderr "$1/hmmsearch-version.stderr" \
      --hmm "$1/sfld.hmm" --hierarchy "$1/sfld_hierarchy_flat.txt" --sites "$1/sfld_sites.annot" \
      --registry "$1/protein_registry.jsonl" --fasta "$1/targets.fasta" \
      --main-output "$1/hmmsearch.stdout" --stderr-output "$1/hmmsearch.stderr" \
      --alignment-output "$1/hits.sto" --domtblout "$1/hits.domtblout"

# Scan the pinned Pfam library on human alpha-enolase and report both domain matches.
run-pfam-enolase-control *args:
    #!/usr/bin/env bash
    exec uv run python scripts/adhoc/run_pfam_enolase_control.py "$@"

# Plan, run (--apply), or replay (--verify) a pinned Pfam ISA partition offline.
scan-pfam-isa *args:
    #!/usr/bin/env bash
    exec uv run python scripts/scan_pfam_isa.py "$@"

# Measure the four enolase profiles on the registered specificity controls.
run-enolase-specificity-panel *args:
    #!/usr/bin/env bash
    exec uv run python scripts/adhoc/run_enolase_specificity_panel.py "$@"

# Seed data/traits/ from an InterPro member database. Requires
# `just fetch-interpro` and `just fetch-interpro-members --db <db> --apply`.
# Dry-run by default; --apply to write. PRINTS apply and all SFLD invocations
# fail closed pending dedicated source-model migrations.
seed-interpro-members *args:
    python3 scripts/seed_interpro_members.py {{args}}

# Diagnose member-signature records that still equal the historical
# 1,800-character InterPro-abstract slice. Source review proved that applying
# this to PRINTS would preserve an identity error: PRINTS has its own complete
# source-native descriptions. The script is diagnostic-only and refuses --apply.
repair-interpro-member-truncations *args:
    uv run python scripts/repair_interpro_member_truncations.py {{args}}

# Seed data/traits/ from InterPro entries (Domain, Homologous_superfamily,
# Repeat, Conserved_site, Active/Binding_site, PTM; Family excluded by
# default). Requires `just fetch-interpro`. Dry-run by default; --apply.
seed-interpro *args:
    python3 scripts/seed_interpro.py {{args}}

# Download the current PSI-MOD OBO release (HUPO-PSI/psi-mod-CV, CC-BY-4.0).
fetch-psimod:
    mkdir -p data/raw
    python3 scripts/fetch_source.py https://raw.githubusercontent.com/HUPO-PSI/psi-mod-CV/master/PSI-MOD.obo \
      data/raw/PSI-MOD.obo --max-time 120 --min-bytes 100000 --contains 'id: MOD:'
    @ls -la data/raw/PSI-MOD.obo

# Seed data/traits/sequence/{modified_residue,glycosylation,lipidation,
# crosslink,ptm_ontology}/ from PSI-MOD. Requires `just fetch-psimod`.
# Dry-run by default; --apply to write. Idempotent.
seed-psimod *args:
    python3 scripts/seed_psi_mod.py {{args}}

# Download the pinned Gene Ontology release consumed by seed-obo and go_true_path.
# Pinned to release 2026-06-19 (data-version releases/2026-06-15) with recorded SHA-256 (#1039).
fetch-go:
    mkdir -p data/raw
    python3 scripts/fetch_source.py \
      https://release.geneontology.org/2026-06-19/ontology/go-basic.obo \
      data/raw/go-basic.obo \
      --min-bytes 32000000 \
      --sha256 c72fc198a86983d55e43aac585d1ffdbeb6e3601475b3f18b6045acdc0a0734c \
      --contains 'data-version: releases/2026-06-15' \
      --max-time 300
    @ls -la data/raw/go-basic.obo

# Download the OBO ontologies consumed by seed-obo (PSI-MI, PATO, METPO, GO;
# all CC-BY-4.0). Files land gitignored in data/raw/.
fetch-obo:
    mkdir -p data/raw
    python3 scripts/fetch_source.py https://raw.githubusercontent.com/HUPO-PSI/psi-mi-CV/master/psi-mi.obo \
      data/raw/PSI-MI.obo --max-time 120 --min-bytes 100000 --contains 'id: MI:'
    python3 scripts/fetch_source.py https://raw.githubusercontent.com/pato-ontology/pato/master/pato.obo \
      data/raw/PATO.obo --max-time 120 --min-bytes 100000 --contains 'id: PATO:'
    python3 scripts/fetch_source.py https://raw.githubusercontent.com/berkeleybop/metpo/main/metpo.obo \
      data/raw/METPO.obo --max-time 120 --min-bytes 10000 --contains 'id: METPO:'
    @just fetch-go
    @ls -la data/raw/PSI-MI.obo data/raw/PATO.obo data/raw/METPO.obo data/raw/go-basic.obo

# Seed ProteinTraitRecords from branch-scoped OBO ontologies. Requires
# `just fetch-obo`. Pass a source (psimi | pato | metpo | all). Dry-run
# by default; --apply to write. Idempotent.
#   just seed-obo psimi
#   just seed-obo all --apply
seed-obo *args:
    python3 scripts/seed_obo.py {{args}}

# Install the scannable Pfam 38.2 library matching PTM's clan and family metadata.
fetch-pfam-models:
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/Pfam-A.hmm.gz data/raw/pfam/38.2/Pfam-A.hmm.gz --max-time 900 --prefix-hex 1f8b --sha256 2d82087b6c5c60d762cc767f98e8260b273134c215ab7efccf7440614a4e5dab

# Download Pfam-A + mappings (public domain). Pfam-B is discontinued (Pfam 28).
fetch-pfam:
    mkdir -p data/raw/pfam data/raw/mappings
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/Pfam/current_release/Pfam-A.clans.tsv.gz data/raw/pfam/Pfam-A.clans.tsv.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    python3 scripts/fetch_source.py https://ftp.ebi.ac.uk/pub/databases/Pfam/current_release/Pfam-A.hmm.dat.gz data/raw/pfam/Pfam-A.hmm.dat.gz --max-time 300 --min-bytes 1000 --prefix-hex 1f8b
    gzcat data/raw/pfam/Pfam-A.hmm.dat.gz | awk '/^#=GF AC/{ac=$3; sub(/\\..*/,"",ac)} /^#=GF TP/{print ac"\\t"$3}' > data/raw/pfam/pfam_types.tsv
    python3 scripts/fetch_source.py https://current.geneontology.org/ontology/external2go/pfam2go data/raw/mappings/pfam2go --max-time 120 --min-bytes 1000
    @echo 'pfam2interpro.tsv is derived from data/raw/interpro/interpro.xml.gz (run fetch-interpro)'
    @echo 'NOTE (#344): that TSV is AMBIGUOUS — it mixes "PF is a member signature of IPR"'
    @echo '  with "IPR abstract mentions PF", and 467 accessions carry both. Nothing reads'
    @echo '  it for that question any more; seed-pfam, enrich_pfam_definitions and'
    @echo '  migrate_mapped_xrefs all take member_list straight from interpro.xml.gz.'

# Seed Pfam-A families (Domain/Family/Repeat/Coiled-coil/Disordered/Motif),
# GO- + InterPro-grounded. Requires `just fetch-pfam`. Dry-run by default.
seed-pfam *args:
    python3 scripts/seed_pfam.py {{args}}

# Pass the trait-onto-map checkout or set TRAIT_ONTO_MAP. With neither,
# use TRAITONTOMAP_CATALOG (a file) or the sibling ENIGMA checkout.
fetch-traitontomap source=env_var_or_default("TRAIT_ONTO_MAP", ""):
    #!/usr/bin/env bash
    set -euo pipefail
    catalog="${TRAITONTOMAP_CATALOG:-../../ENIGMA/trait-onto-map/data/catalog/trait_catalog.tsv}"
    if [[ -n "$1" ]]; then catalog="$1/data/catalog/trait_catalog.tsv"; fi
    [[ -f "$catalog" ]] || { echo 'Pass a trait-onto-map folder or set TRAITONTOMAP_CATALOG to trait_catalog.tsv' >&2; exit 1; }
    mkdir -p data/raw/traitontomap
    cp "$catalog" data/raw/traitontomap/trait_catalog.tsv
    ls -la data/raw/traitontomap/

# Seed data/traits/function/enzymatic_activity/traitontomap/ from the ENIGMA
# trait-onto-map catalogue — EC-grounded enzyme activities only. Requires
# `just fetch-traitontomap`. Dry-run by default; --apply.
seed-traitontomap *args:
    python3 scripts/seed_traitontomap.py {{args}}

# Seed data/traits/evolution/ with evolutionary / pangenome traits
# (conserved, clade-specific, variable; pangenome core/soft-core/shell/
# cloud/persistent/singleton). Curator-minted. Dry-run by default; --apply.
seed-evolution *args:
    python3 scripts/seed_evolution.py {{args}}

# Seed data/traits/structure/stability/conditions/ with condition-specific
# structural-stability traits (thermal/oxidative/saline/pH/osmotic/pressure/
# desiccation/chemical/proteolytic/mechanical × increased/decreased). Curator-
# minted, parented to the PATO stability terms. Dry-run by default; --apply.
seed-stability *args:
    python3 scripts/seed_stability.py {{args}}

# Seed data/traits/ from UniProtKB FT lines. Accepts flags:
#   --accession <ACC>     fetch from UniProt REST (repeat for many)
#   --from-file <path>    one accession per line
#   --input <path>        local flat file (may hold many entries)
# Dry-run by default; --apply to write. Idempotent.
seed-uniprot *args:
    python3 scripts/seed_uniprot.py {{args}}

# Ground `trait_category` values to authoritative ontology terms (SO,
# GO, MOD) via a curated mapping. Uses OAK's sqlite:obo adapter by
# default (--source oak) or the OLS4 REST API (--source ols) to verify
# each CURIE. --audit prints the resolved table; --apply adds the
# resolved CURIEs to each record's xrefs (idempotent).
#   just ground-categories --audit
#   just ground-categories --apply
ground-categories *args:
    uv run python scripts/ground_categories.py {{args}}

# Discover candidate proteins by querying UniProtKB for exact anchoring
# signatures. Writes only a candidate JSONL ledger under reports/; it never
# writes trait records and deliberately rejects the retired --apply route.
#   just fetch-examples data/traits/sequence/pattern/1433-1.yaml --limit 5
#   just fetch-examples data/traits/sequence/motif --limit 3
fetch-examples *args:
    uv run python scripts/fetch_uniprot_examples.py {{args}}

# Full read-only UniProt grounding audit and deterministic candidate/blocked ledgers.
# Uses the release stamps carried by the three local provider artifacts.
audit-uniprot-grounding *args:
    #!/usr/bin/env bash
    set -euo pipefail
    uv run python scripts/audit_uniprot_grounding.py \
      --traits data/traits \
      --residue-frame data/raw/align_cache/residue_frame.json \
      --interpro-frame data/raw/align_cache/interpro_frame.json \
      --interpro-grouped-frame data/raw/align_cache/interpro_grouped_locations.json \
      --profiles data/profiles/profiles.jsonl \
      --out reports/uniprot-grounding "$@"

# Join normalized iModulonDB component-gene rows to the local UniProt registry
# and canonical examples. Dry-run by default; pass --apply to write
# reports/imodulondb/candidates.jsonl, blocked.tsv, and summary.md.
stage-imodulondb *args:
    uv run python scripts/stage_imodulondb_uniprot_candidates.py {{args}}

# Select a deterministic source-stratified review batch (<=1,000 unique trait
# records, >=25 per available source, and every recognized special case). Dry-run
# by default; --apply writes only ignored staging artifacts and their manifests.
# --prefer-taxon NCBITaxon:<id> (repeatable) ranks that organism's alternatives
# first WITHIN each record without dropping any, so asking for an organism a
# record lacks costs no coverage (#656). The manifest records the preference.
# Prior exclusions are positional quadruples, repeated per batch:
#   --exclude-reviewed-candidates B.candidates.jsonl --exclude-reviewed-manifest B.manifest.json
#   --exclude-reviewed-resolved B.resolved.jsonl --exclude-decisions B.review-decisions.jsonl
# Add --defer-unchanged-all-rejected to suppress only all-rejected groups whose
# current data/traits bytes still match every resolved row's bound record_sha256.
# Omit that opt-in after a source snapshot, content gate, provider, or resolver
# change: record-byte comparison cannot detect those repairs.
# Select one batch with exact candidate/manifest/resolved/decision exclusion bundles.
select-uniprot-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    uv run python scripts/select_uniprot_review_batch.py \
      --queue reports/uniprot-grounding/candidates.jsonl \
      --batch ready-local --batch-id {{quote(batch_id)}} "$@"

# Build a selector-bound, release-stamped request plan for one exact canonical
# candidate queue. Save stdout, review it, then supply that exact file together
# with --apply; only ignored staging outputs and a receipt can be installed.
fetch-uniprot-registry queue selector_manifest batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift 3
    request_plan=""
    apply=false
    while (($#)); do
      case "$1" in
        --request-plan)
          [[ -z "$request_plan" && $# -ge 2 ]] || { echo "invalid duplicate/missing --request-plan" >&2; exit 2; }
          [[ -n "$2" ]] || { echo "empty --request-plan" >&2; exit 2; }
          request_plan="$2"
          shift 2
          ;;
        --apply)
          [[ "$apply" == false ]] || { echo "duplicate --apply" >&2; exit 2; }
          apply=true
          shift
          ;;
        *)
          echo "unsupported fetch option: $1 (only --request-plan FILE --apply is allowed)" >&2
          exit 2
          ;;
      esac
    done
    [[ "$apply" == false && -z "$request_plan" ]] || \
      [[ "$apply" == true && -n "$request_plan" ]] || \
      { echo "--request-plan FILE and --apply must be supplied together" >&2; exit 2; }
    if [[ "$apply" == true ]]; then
      uv run python scripts/fetch_uniprot_registry.py \
        --queue {{quote(queue)}} \
        --selector-manifest {{quote(selector_manifest)}} \
        --batch {{quote(batch_id)}} \
        --expect-release {{uniprot_grounding_release}} --request-plan "$request_plan" --apply
    else
      uv run python scripts/fetch_uniprot_registry.py \
        --queue {{quote(queue)}} \
        --selector-manifest {{quote(selector_manifest)}} \
        --batch {{quote(batch_id)}} \
        --expect-release {{uniprot_grounding_release}}
    fi

# Plan the exact accessions selected for one bounded review batch. Example:
#   just fetch-uniprot-review-batch B > reports/.../B.uniprot_fetch_plan.json
# Review that plan, then repeat with:
#   --request-plan reports/.../B.uniprot_fetch_plan.json --apply
# The selector manifest is mandatory; the receipt is installed last.
fetch-uniprot-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    request_plan=""
    apply=false
    while (($#)); do
      case "$1" in
        --request-plan)
          [[ -z "$request_plan" && $# -ge 2 ]] || { echo "invalid duplicate/missing --request-plan" >&2; exit 2; }
          [[ -n "$2" ]] || { echo "empty --request-plan" >&2; exit 2; }
          request_plan="$2"
          shift 2
          ;;
        --apply)
          [[ "$apply" == false ]] || { echo "duplicate --apply" >&2; exit 2; }
          apply=true
          shift
          ;;
        *)
          echo "unsupported fetch option: $1 (offline fixtures and option overrides are forbidden)" >&2
          exit 2
          ;;
      esac
    done
    [[ "$apply" == false && -z "$request_plan" ]] || \
      [[ "$apply" == true && -n "$request_plan" ]] || \
      { echo "--request-plan FILE and --apply must be supplied together" >&2; exit 2; }
    if [[ "$apply" == true ]]; then
      uv run python scripts/fetch_uniprot_registry.py \
        --queue reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.candidates.jsonl \
        --selector-manifest reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.manifest.json \
        --batch {{quote(batch_id)}} \
        --expect-release {{uniprot_grounding_release}} \
        --out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_registry.jsonl \
        --membership-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_memberships.jsonl \
        --blocked reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.registry_blocked.tsv \
        --receipt reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_receipt.json \
        --request-plan "$request_plan" --apply
    else
      uv run python scripts/fetch_uniprot_registry.py \
        --queue reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.candidates.jsonl \
        --selector-manifest reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.manifest.json \
        --batch {{quote(batch_id)}} \
        --expect-release {{uniprot_grounding_release}} \
        --out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_registry.jsonl \
        --membership-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_memberships.jsonl \
        --blocked reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.registry_blocked.tsv \
        --receipt reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_receipt.json
    fi

# Prepare the independently reviewed IEDB source input; dry-run unless --apply.
# This installs source facts only. Coordinates use the reviewed grounding promoter.
prepare-iedb-peptide-source snapshot *args:
    uv run python scripts/ground_uniprot_examples.py iedb-prepare-source --snapshot {{quote(snapshot)}} {{args}}

# Prepare the independently reviewed M-CSA native input; dry-run unless --apply.
# This installs source facts only. Coordinates use the reviewed grounding promoter.
prepare-mcsa-native-source snapshot *args:
    uv run python scripts/ground_uniprot_examples.py mcsa-prepare-source --snapshot {{quote(snapshot)}} {{args}}

# Prepare an independently registered complete InterPro capture; dry-run by default.
prepare-interpro-native-source snapshot *args:
    uv run python scripts/ground_uniprot_examples.py interpro-native-prepare-source --snapshot {{quote(snapshot)}} {{args}}

# Resolve one exact candidate batch without modifying traits. The source registry
# is the official API snapshot; normalized promotion inputs remain staging outputs.
resolve-uniprot-grounding *args:
    #!/usr/bin/env bash
    set -euo pipefail
    uv run python scripts/ground_uniprot_examples.py resolve \
      --allow-unreceipted-inputs \
      --queue reports/uniprot-grounding/candidates.jsonl \
      --providers protein-registry,interpro,uniprot-membership \
      --protein-registry reports/uniprot-grounding/uniprot_registry.jsonl \
      --membership-registry reports/uniprot-grounding/uniprot_memberships.jsonl \
      --batch ready-local "$@"

# Resolve one selected review batch into immutable review/digest/evidence inputs.
# This never modifies data/traits or the durable data/grounding registries.
resolve-uniprot-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    for argument in "$@"; do
      case "$argument" in
        --queue|--queue=*|--selector-manifest|--selector-manifest=*|--fetch-request-plan|--fetch-request-plan=*|--fetch-receipt|--fetch-receipt=*|--providers|--providers=*|--protein-registry|--protein-registry=*|--membership-registry|--membership-registry=*|--sifts-registry|--sifts-registry=*|--durable-membership-registry|--durable-membership-registry=*|--registry-blocked|--registry-blocked=*|--expect-uniprot-release|--expect-uniprot-release=*|--batch|--batch=*|--out|--out=*|--review|--review=*|--registry-out|--registry-out=*|--evidence-out|--evidence-out=*|--replace-staging-outputs|--replace-staging-outputs=*|--limit|--limit=*|--interpro-grouped-frame|--interpro-grouped-frame=*|--allow-unreceipted-inputs|--allow-unreceipted-inputs=*|--allow-offline-uniprot-fixture|--allow-offline-uniprot-fixture=*|--allow-offline-sifts-fixtures|--allow-offline-sifts-fixtures=*)
          echo "ERROR: bounded review resolver argument is fixed by the recipe: $argument" >&2
          exit 2
          ;;
      esac
    done
    uv run python scripts/ground_uniprot_examples.py resolve \
      --queue reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.candidates.jsonl \
      --selector-manifest reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.manifest.json \
      --fetch-request-plan reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_plan.json \
      --fetch-receipt reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_receipt.json \
      --providers protein-registry,interpro,uniprot-membership \
      --interpro-grouped-frame data/raw/align_cache/interpro_grouped_locations.json \
      --protein-registry reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_registry.jsonl \
      --membership-registry reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_memberships.jsonl \
      --registry-blocked reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.registry_blocked.tsv \
      --expect-uniprot-release {{uniprot_grounding_release}} \
      --batch {{quote(batch_id)}} \
      --out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.resolved.jsonl \
      --review reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.review.tsv \
      --registry-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.protein_registry.jsonl \
      --evidence-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.occurrence_evidence.jsonl \
      --replace-staging-outputs \
      "$@"

# Resolve one DUF discovery-lead review batch exactly like resolve-uniprot-review-batch,
# except that the InterPro evidence comes from the lane's own release-stamped sidecar
# (just fetch-duf-interpro-frame), not the organism-panel frame. Never modifies
# data/traits or the durable registries. See research/duf-discovery-leads.md.
resolve-duf-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    for argument in "$@"; do
      case "$argument" in
        --queue|--queue=*|--selector-manifest|--selector-manifest=*|--fetch-request-plan|--fetch-request-plan=*|--fetch-receipt|--fetch-receipt=*|--providers|--providers=*|--protein-registry|--protein-registry=*|--membership-registry|--membership-registry=*|--sifts-registry|--sifts-registry=*|--durable-membership-registry|--durable-membership-registry=*|--registry-blocked|--registry-blocked=*|--expect-uniprot-release|--expect-uniprot-release=*|--batch|--batch=*|--out|--out=*|--review|--review=*|--registry-out|--registry-out=*|--evidence-out|--evidence-out=*|--replace-staging-outputs|--replace-staging-outputs=*|--limit|--limit=*|--interpro-frame|--interpro-frame=*|--interpro-grouped-frame|--interpro-grouped-frame=*|--allow-unreceipted-inputs|--allow-unreceipted-inputs=*|--allow-offline-uniprot-fixture|--allow-offline-uniprot-fixture=*|--allow-offline-sifts-fixtures|--allow-offline-sifts-fixtures=*)
          echo "ERROR: bounded review resolver argument is fixed by the recipe: $argument" >&2
          exit 2
          ;;
      esac
    done
    uv run python scripts/ground_uniprot_examples.py resolve \
      --queue reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.candidates.jsonl \
      --selector-manifest reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.manifest.json \
      --fetch-request-plan reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_plan.json \
      --fetch-receipt reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_receipt.json \
      --providers protein-registry,interpro,uniprot-membership \
      --interpro-frame data/raw/align_cache/duf-leads/interpro_frame.json \
      --interpro-grouped-frame data/raw/align_cache/duf-leads/interpro_grouped_locations.json \
      --protein-registry reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_registry.jsonl \
      --membership-registry reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_memberships.jsonl \
      --registry-blocked reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.registry_blocked.tsv \
      --expect-uniprot-release {{uniprot_grounding_release}} \
      --batch {{quote(batch_id)}} \
      --out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.resolved.jsonl \
      --review reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.review.tsv \
      --registry-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.protein_registry.jsonl \
      --evidence-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.occurrence_evidence.jsonl \
      --replace-staging-outputs \
      "$@"

# Reconcile disjoint, explicit decision ledgers with one immutable resolved batch.
# Every partition row must copy the exact resolved-row resolution_digest. Dry-run
# example: `just finalize-uniprot-review-batch B --decisions B.part-1.jsonl
# --decisions B.part-2.jsonl`; add --apply only after independent review.
# Finalize digest-bound explicit review partitions; dry-run unless --apply is passed.
finalize-uniprot-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    uv run python scripts/finalize_uniprot_review_batch.py \
      --candidates reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.resolved.jsonl \
      --review-tsv reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.review.tsv \
      --decisions-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.review-decisions.jsonl \
      --approved-out reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.approved.tsv \
      "$@"

# Dry-run promotion of explicitly reviewed rows. Pass --apply only after source-
# stratified review and all strict/semantic preflight gates succeed.
promote-uniprot-grounding *args:
    #!/usr/bin/env bash
    set -euo pipefail
    uv run python scripts/ground_uniprot_examples.py promote \
      --resolved reports/uniprot-grounding/resolved.jsonl \
      --approved reports/uniprot-grounding/approved.tsv "$@"

# Preflight or apply one explicitly reviewed bounded batch. Copy/edit the emitted
# .review.tsv as .approved.tsv; never edit the resolved/evidence ledgers.
promote-uniprot-review-batch batch_id *args:
    #!/usr/bin/env bash
    set -euo pipefail
    shift
    for argument in "$@"; do
      case "$argument" in
        --fetch-request-plan|--fetch-request-plan=*|--fetch-receipt|--fetch-receipt=*|--allow-offline-uniprot-fixture)
          echo "ERROR: the batch's fetch receipt is fixed by the recipe: $argument" >&2
          exit 2
          ;;
      esac
    done
    uv run python scripts/ground_uniprot_examples.py promote \
      --resolved reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.resolved.jsonl \
      --approved reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.approved.tsv \
      --protein-registry reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.protein_registry.jsonl \
      --evidence-registry reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.occurrence_evidence.jsonl \
      --membership-registry reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_memberships.jsonl \
      --fetch-request-plan reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_plan.json \
      --fetch-receipt reports/uniprot-grounding/review-batches/{{quote(batch_id)}}.uniprot_fetch_receipt.json \
      "$@"

# Build per-protein discovery PROFILES from UniProtKB (reviewed by default): for each entry,
# which corpus trait classes it carries (matched via Pfam/InterPro/CATH/PROSITE/
# SMART/CDD/NCBIfam/EC/GO) + its GO/EC — the protein×trait matrix for trait↔GO
# correlation + multi-trait-family clustering. --query / --limit bound the slice;
# --apply publishes profiles.jsonl, optional YAMLs, trait_index.json and acquisition.json
# together in a NEW directory. Existing outputs and the index cache are never replaced.
#   just build-profiles --query "reviewed:true AND organism_id:9606" --limit 1000 --out-dir reports/profiles-human-sample --apply
# --query repeats for a multi-organism matrix; --organisms is shorthand for the
# standard ten reviewed exact taxa and --limit caps per query (0 explicitly uncaps).
# --expect-release pins the release; --require-complete refuses a capped query.
# Broader discovery requires a reviewed acquisition plan; these are not qualified examples.
#   just build-profiles --organisms --limit 25000 --require-complete --jsonl-only --out-dir reports/profiles-ten-taxa --apply
build-profiles *args:
    python3 scripts/build_swissprot_profiles.py {{args}}

# Held-out-organism replication test for the phase-3/4 cross-axis rules (issue #7,
# phase 6): mine on one organism, recompute each rule's confidence on the others.
# Answers "are these rules biology or an artefact of the human proteome?".
# Needs a multi-organism matrix (see build-profiles --organisms). Stdlib-only.
#   just test-rule-generalization --train 9606
test-rule-generalization *args:
    python3 scripts/test_rule_generalization.py {{args}}

# 2-D map of the protein×trait matrix → docs/data/protein_map.json (issue #7,
# phase 8), rendered by the "Proteins" tab on docs/map.html. One point per
# Swiss-Prot protein, positioned by the corpus traits it carries, coloured by
# organism and filterable by CATH class. Needs numpy/scipy/scikit-learn/pacmap —
# run with system python3 (as here), not uv.
#   just protein-map --sample 20000
protein-map *args:
    python3 scripts/build_protein_map.py {{args}}

# Multi-trait families (issue #7): DiviK-style divisive clustering of the
# protein×trait matrix — top-down splits with local feature re-selection at each
# node, per doi:10.1186/s12859-022-05093-z. Emits data/families/trait_families.tsv
# with each family's core traits. Clusters with no shared core are reported as
# unassigned rather than called families. Needs numpy/scipy/scikit-learn.
#   just cluster-families --max-depth 40 --min-silhouette 0.02 --apply
cluster-families *args:
    python3 scripts/cluster_trait_families.py {{args}}

# Test what a corpus map actually organises by (issue #7, phase 9). The browser
# colours by trait axis; this measures neighbour purity for axis vs SOURCE
# DATABASE, in the embedding and in the 2-D map, plus a full-corpus retrieval
# counter-test on known cross-source equivalent pairs. Read-only.
# Also reports 2-D layout degeneracy, which purity cannot see — use --layout-only
# for maps with no text embedding (protein_map.json), which needs no --emb-dir.
#   just measure-map --map corpus_map_definitions.json --emb-dir data/embeddings/definition
#   just measure-map --map protein_map.json --layout-only
measure-map *args:
    python3 scripts/measure_map_structure.py {{args}}

# Residue-frame sidecar for the exemplar proteins (issue #7, phase 10): UniProt
# sequence + FT intervals routed to trait categories, keyed by accession, so the
# Path 1 aligner can localize records on their SWISSPROT_PROFILE exemplars
# without inlining a sequence into every record. Gitignored + regenerable.
#   just fetch-residue-frame --organisms --apply
# All three align_cache sidecars carry a provenance header (issue #57): source
# database + release + build date. The fetchers refuse to resume across a release
# change unless --allow-stale, because resuming would mix coordinates from two
# releases into one overlay and nothing downstream could tell.
fetch-residue-frame *args:
    python3 scripts/fetch_residue_frame.py {{args}}

# InterPro match sidecar (issue #7, phase 11): every member-DB signature match
# with coordinates, per protein, for the exemplar proteins that could actually
# yield a residue-frame edge. Localizes domain/family records, which the residue
# frame cannot (a UniProt DOMAIN interval says "a domain is here", not which
# signature). Crawls per protein, not per (signature, protein) — 15,120 calls
# instead of 63,718. Resumable + checkpointed; gitignored.
#   just fetch-interpro-frame --apply
fetch-interpro-frame *args:
    python3 scripts/fetch_interpro_frame.py {{args}}

# Stamp an InterPro frame pair written before the completeness marker (#1070) as
# complete. Offline: re-derives the organism-panel target set from data/traits,
# checks every target is in both frames, and only then records
# `_meta.completeness` (basis offline-certification); payload and `built` are kept.
# Dry-run unless --apply. Point --out/--grouped-out/--traits at another checkout's
# finished crawl to certify it there. Panel only: --accessions is refused here (#1097);
# `just fetch-duf-interpro-frame --certify` certifies the DUF lane's sidecar against
# its accessions.txt. Certifying changes the frame's bytes, so the CATH stage's
# interpro_frame byte pin no longer matches until it is repinned (#1098).
certify-interpro-frame *args:
    #!/usr/bin/env bash
    set -euo pipefail
    for argument in "$@"; do
      case "$argument" in
        --accessions|--accessions=*)
          echo "ERROR: certify-interpro-frame certifies the organism panel only: $argument" >&2
          exit 2
          ;;
      esac
    done
    python3 scripts/fetch_interpro_frame.py --certify "$@"

# Preserve native location groups, complete pagination, and same-GET release headers.
# One exact registry protein per invocation. Dry-run emits the required apply plan.
fetch-interpro-native *args:
    uv run python scripts/fetch_interpro_native.py {{args}}

# Adjudicate the identical-residue-set links from the alignment overlay (issue #7,
# phase 12): a CATH superfamily and an InterPro entry covering the same residues
# are the same superfamily under two identifiers only if InterPro actually
# integrates that Gene3D signature. Confirmed pairs become a biolink:close_match
# overlay (data/equivalence/residue_identity.tsv); the rest stay related_to.
#   just verify-residue-identity --apply
verify-residue-identity *args:
    python3 scripts/verify_residue_identity.py {{args}}

# Train interpretable trait->GO-function decision trees on the protein×trait matrix
# (data/profiles/profiles.jsonl). "Predict function from the presence of certain
# traits" (issue #7). Needs scikit-learn — run with system python3 (as here), not uv.
train-trait-tree *args:
    python3 scripts/train_trait_go_tree.py {{args}}

# Cross-axis trait correlations (issue #7): does a sequence signature always encode a
# structural fold? which traits imply which GO/EC function? Association rules
# (confidence + lift) over data/profiles/profiles.jsonl. Stdlib-only.
# Function edges are split by GO aspect (molecular-function / biological-process /
# localization / enzymatic-activity) because phase 6 showed they do not deserve
# equal trust. Each edge also carries an organism-balanced confidence and the
# number of proteomes that voted; --min-balanced-conf gates on it (default off).
trait-correlations *args:
    python3 scripts/analyze_trait_correlations.py {{args}}

# Rank candidate proteins from the protein×trait matrix and write a candidate
# JSONL ledger plus review report. This is evidence tier D and never writes
# canonical_examples; the retired --apply route is rejected.
#   just suggest-examples --prefix CATH
#   just suggest-examples --rule-backed-only
suggest-examples *args:
    uv run python scripts/suggest_canonical_examples.py {{args}}

# Regenerate browser shards/facets and static landing counts from the same index.
# Requires PyYAML; walks every data/traits/**/*.yaml.
build-docs:
    python3 scripts/build_docs_index.py
    python3 scripts/render_docs_landing.py
    python3 scripts/render_docs_landing.py --check
    python3 scripts/build_slc10_docs.py
    python3 scripts/build_slc10_docs.py --check

# Compose all layered definitions (GENERAL / STRUCTURAL / MECHANISTIC) across the
# corpus, idempotently, in dependency order: base source layers first, then the
# self-contained composers, then the cross-record inheritance passes (which read
# the base layers). Re-run after any (re-)seed to restore the layers a seeder's
# raw import doesn't carry. Dry-run by default; pass --apply to write.
#   just enrich-definitions            # dry-run (all composers report counts)
#   just enrich-definitions --apply    # write
enrich-definitions *args:
    # Phase 1 — base source layers (inheritance below reads these).
    python3 scripts/enrich_ec_general_defs.py {{args}}
    python3 scripts/enrich_mechanistic_defs.py {{args}}
    python3 scripts/enrich_scop_structural_defs.py {{args}}
    python3 scripts/enrich_scop_inherited_structural.py {{args}}
    python3 scripts/enrich_cath_structural_defs.py {{args}}
    python3 scripts/enrich_ecod_structural_defs.py {{args}}
    python3 scripts/enrich_structural_provenance.py {{args}}
    # Phase 2 — self-contained composers (a record's own content).
    python3 scripts/enrich_go_mf_mechanistic_defs.py {{args}}
    python3 scripts/enrich_interaction_mechanistic_defs.py {{args}}
    python3 scripts/enrich_secondary_structural_defs.py {{args}}
    # Phase 3 — cross-record inheritance (must follow Phase 1).
    python3 scripts/enrich_seq_structural_inherited_defs.py {{args}}
    python3 scripts/enrich_family_mechanistic_inherited_defs.py {{args}}

# Analyze the catalog for equivalent, mergeable traits. Emits unequivocal
# "Trait X = Trait Y" statements (deterministic) plus a separate review
# list. Reads docs/data shards, so run `just build-docs` first. Dry-run by
# default; --apply executes the MERGE groups (never the review candidates).
#   just analyze-merges                 # dry-run + write plan
#   just analyze-merges --show-review   # also list review candidates
#   just analyze-merges --apply         # execute merges
analyze-merges *args:
    python3 scripts/analyze_trait_equivalence.py {{args}}

# Shortlist records whose own definition names a role their curated graph contradicts
audit-roles:
    uv run python scripts/audit_role_mismatch.py

# Fetch the abstracts interpro.xml.gz omits but the InterPro API has (#445).
# 209 of the release's 54,190 entries ship no <abstract>; every one of them has a
# curator-written description in the API, 811-5,326 chars. That gap left 45 Pfam records
# and 60 InterPro records defining themselves by their own name.
# NETWORK, and CACHED. ~209 calls at 0.35s apart, ~2 minutes cold, seconds warm. Writes
# data/raw/ (gitignored) like every other source here: nothing fetched is committed, the
# corpus is rebuilt from sources rather than from checked-in copies of them, and that holds
# for 209 REST calls exactly as for a release tarball. `api_cache.json` is what makes the
# second kind as cheap to re-materialise as the first, and is safe to delete.
# Transient failures are never cached, so a flaky minute cannot become a permanent
# "absent"; a run that fails refuses to overwrite a good artefact, and the retry fetches
# only the gap.
# Canary it: `--limit 1` fetches one, prints the provenance flags, and refuses to write.
fetch-interpro-missing-abstracts *args:
    uv run python scripts/fetch_interpro_missing_abstracts.py {{args}}

# Promote those descriptions onto the records that have no definition without them (#445).
# Two scripts because two owners: enrich_pfam_definitions owns Pfam definitions and would
# fight a second writer for the same field, so the Pfam half lives inside it.
# Neither promotes an LLM-generated description (#92) or touches a curated record (#175).
# Both dry-run by default.
enrich-missing-abstracts *args:
    uv run python scripts/enrich_pfam_definitions.py {{args}}
    uv run python scripts/enrich_interpro_missing_abstracts.py {{args}}

# Do the records agree with the equivalence overlay they were built from? (#447)
# cross_source.tsv and a record's mapped_xrefs say the same thing in two places, both
# derived from interpro.xml's member_list, and nothing compared them -- so the committed
# TSV held the right Pfam->InterPro pairs while 335 records asserted a different entry,
# for the whole life of #344.
# Reads ONLY committed files, so unlike audit-pfam-interpro it CAN run in CI (data/raw is
# gitignored). It does so via pytest, not this recipe: checks.yml runs `just lint` and
# `just test`, and tests/test_equivalence_consistency.py shells out to the script. This
# recipe is for running it by hand.
# It is the cheap gate: a CONSISTENCY check, not a correctness one -- if both artefacts
# were regenerated from the same bad parse it would pass. Run both locally.
# It compares 17,970 of the 29,105 pairs it COULD compare and prints what it did not,
# in both directions -- including 6,329 overlay rows no record asserts, which nothing
# covers (#450).
audit-equivalence-consistency *args:
    uv run python scripts/audit_equivalence_consistency.py {{args}}

# Does each Pfam record cite the InterPro entry that INTEGRATES it? (#344)
# `pfam2interpro.tsv` mixes "PF is a member of IPR" with "IPR's abstract mentions PF", and
# the readers took the last row -- so 407 records carried a neighbouring domain's abstract
# as their definition. Fluent, on-topic, self-consistent and about something else, which is
# why validate-all, audit-prose and every link check passed it.
# No baseline and no ceiling: unlike #425's archetypes there are no legitimate instances.
# LOCAL ONLY -- needs data/raw/interpro/interpro.xml.gz; without it this FAILS rather than
# reporting 0 against a reference it does not have (#432's lesson).
audit-pfam-interpro *args:
    uv run python scripts/audit_pfam_interpro.py {{args}}

# Repair what audit-pfam-interpro finds (#344). Definitions FIRST: the xref repair reads
# the same member_list and the two must agree, and running them the other way round leaves
# a record whose definition and xref name different entries until the second finishes.
# Both are dry-run by default.
repair-pfam-interpro *args:
    uv run python scripts/enrich_pfam_definitions.py {{args}}
    uv run python scripts/repair_pfam_interpro_xrefs.py {{args}}

# Does each promoter-owned record still match what its config would emit today? (#408)
# `--verify-all` checks that a config's CURIEs RESOLVE; nothing checked that the records it
# OWNS match what it would write, so config edits landed without --repromote and the corpus
# drifted silently -- 443 of 1,142 at filing.
# BUCKETS, not a count, and that is the point: 449 records once differed by TEXT while only
# 78 differed once parsed. A scalar mixes pure YAML layout with real semantic drift, so
# re-promoting 371 no-ops would have read as progress.
# `structure` is the bucket that matters -- mdfA and tet(M) are there because a curator
# added literature the config lacks, so re-promoting them would DESTROY it (#204). This
# reports; it never repairs.
# A ceiling AND an identity baseline, because a ceiling alone masks a swap (#411): one
# record repaired and one regressed leaves the total unchanged.
#
# THE CEILING IS THE `--max-drift` ON THE LINE BELOW, and this comment deliberately does
# not restate it. It said "pinned at 31" through the re-pin to 5,074 and again through
# #466's drop to 410 -- a comment about drift detection that had itself drifted twice, in
# the one place a reader looks to learn what the number means. The test reads the value
# from the recipe for the same reason.
# LOCAL ONLY -- needs data/raw/aro/aro.obo; without it this FAILS rather than reporting 0
# drift over 0 records (#432).
audit-reproducible *args:
    uv run python scripts/audit_reproducible.py \
        --max-drift 410 --baseline audit/reproducible-baseline.json {{args}}

# Verify snippet replacements against the local ARO release and KB. Dry run unless --apply.
repair-misattributed-snippets *args:
    uv run python scripts/repair_misattributed_snippets.py {{args}}

# Restore the ASCII spelling in the serine-hydrolysis note (#466)
# LOCAL ONLY -- defaults to data/traits/function/resistance/aro (override with --path).
# Dry-run by default; pass --apply to write.
# One sentence on 4,664 records; it was 92% of #408's reported drift.
repair-beta-lactam-notes *args:
    uv run python scripts/repair_beta_lactam_notes.py {{args}}

# Rewrite the notes that call a record its own is_a ancestor (#364).
# `_drug_assertion` walks is_a from the record UPWARD with the record itself first, and
# used one wording for both branches -- so every direct assertion claimed the record was
# its own ancestor. The promoter is fixed; this repaired the 215 notes already on disk.
# The count took three corrections to settle: a raw-text regex, a greedy one, and a
# substring prefilter each hid a different slice of it (#462).
# Not `fix_resistance_drug_edges`: that owns the same wording but selects only
# `resistance -> drug*` edges, and these sit on `determinant -> drug0`.
# Dry-run by default.
repair-self-referential-notes *args:
    uv run python scripts/repair_self_referential_notes.py {{args}}

# Which already-curated records would no config accept today (#267)
# LOCAL ONLY -- reads data/raw/aro/aro.obo, which is gitignored; run `just fetch-aro`
# first. Exits 1 if it examined nothing, so a 0 here means 0 (#469).
audit-fit:
    uv run python scripts/audit_config_fit.py

# Which drafts would a config accept, and which does a configured family refuse (#316)
audit-drafts:
    uv run python scripts/audit_refused_drafts.py

# Does every cited snippet actually appear in the source it names? (#365)
# TWO gates. --max pins the COUNT (0; was 287, then 174 after the repoints, then 41 after
# #423's truncation repair, then 0 once #422 resolved the last two misattributions).
# --baseline pins the IDENTITY of each known mismatch, because a ceiling masks a SWAP:
# fixing one while introducing another leaves the total unchanged and a count gate green
# (#411, demonstrated). Both baselines are now EMPTY, which makes the ceiling and the
# identity gate agree: any mismatch at all is new, and fails.
# After fixing some, re-run with --update-baseline to lock the progress in.
# --configs checks the FAMILY_SNIPPETS literals too: nothing did, which is how #423
# shipped two corrupt snippets past every other gate (#424). It gets BOTH gates for
# the same reason the data side does -- a ceiling masks a swap (#411, #428).
#
# --configs-only skips record graph checks. Resolving config citations still
# searches data/traits. Use it without --path or record and archetype gates.
#
# --archetypes is a THIRD, different question (#425): the snippet is verbatim in the term
# it cites and still wrong for the record, because that term is one gene in one organism
# and this record is neither. No quote-checker can see that, which is why carO's
# definition sat on 42 records -- 2 of them carO -- until #423 restored the clause naming
# Acinetobacter baumannii and made it visible.
# Pinned at 323 (was 414 before carO and the basR/basS role split), NOT at 0: unlike the
# other two, a hit here is not automatically a defect. An efflux repressor citing the pump
# it represses is citing the edge's own object. The 323 are a REVIEW QUEUE, triaged in the
# issue this pin was set from; the gate's job is that the queue cannot silently grow.
#
# LOCAL ONLY -- needs `data/raw/aro/aro.obo`, and data/raw is gitignored, so without it
# every ARO reference is unverifiable and this reports 0 mismatches against 29,590 items it
# never compared. It says so loudly; pass --require-aro to make that a failure instead of a
# note. The pytest regression SKIPS when the obo is absent rather than passing a ceiling on
# nothing, and --archetypes turns ITSELF off rather than reporting an empty queue as
# progress (#432).
audit-snippets *args:
    #!/usr/bin/env bash
    records=(--path function/resistance/aro --max 0 --baseline audit/snippet-mismatch-baseline.json
             --archetypes --max-archetypes 323 --archetype-baseline audit/archetype-baseline.json)
    for arg in "$@"; do
        if [[ "$arg" == --configs-only ]]; then records=(); fi
    done
    exec uv run python scripts/audit_snippets.py "${records[@]}" \
        --configs --max-configs 0 --config-baseline audit/config-literal-baseline.json "$@"

# Sequence biophysics: dry run unless --apply; exact registry sequences only.
calculate-biophysical *args:
    #!/usr/bin/env bash
    set -euo pipefail
    exec uv run python scripts/calculate_biophysical.py "$@"

# Closed schema and cross-object checks; no external services required.
validate-biophysical file="data/biophysical/pilot.observations.jsonl":
    uv run python scripts/validate_biophysical.py {{quote(file)}}

# Attach validated scalar values to the sequence map, checking embedding sequence hashes.
biophysical-map *args:
    #!/usr/bin/env bash
    set -euo pipefail
    exec uv run python scripts/build_biophysical_overlay.py "$@"

# Descriptive redundancy and length/source/taxon strata for the sequence pilot.
analyze-biophysical *args:
    #!/usr/bin/env bash
    set -euo pipefail
    exec uv run python scripts/analyze_biophysical.py "$@"

# Check every committed pilot artifact, including numerical replay and map bindings.
check-biophysical-pilot *args:
    #!/usr/bin/env bash
    set -euo pipefail
    exec uv run python scripts/check_biophysical_pilot.py "$@"
