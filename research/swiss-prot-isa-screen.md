# Finding trait occurrences across Swiss-Prot

The first three profiles have completed their full Swiss-Prot runs. The [sequence-example census and next screening tranche](sequence-example-gap-triage.md) reports the resulting coverage, reviewed protein leads and next M5 control.

Search a frozen protein collection with PTM’s coordinate-producing sequence recipes. Publish each hit that meets its recipe’s match criterion as **ISA (Inferred by Sequence Annotation)**, a proposed PTM evidence class. A protein can acquire such a candidate even when no provider has annotated the trait. A reviewed Swiss-Prot accession identifies the target sequence. The recipe, method-specific match criterion and run receipt support the inference.

Start with the 287,017 PTM traits that had zero canonical examples at `9417f978`. Among them, 247,923 have an explicit FASTA placeholder somewhere in their resolved recipes and 141 specify a recipe on the record itself. The first selection criterion is an exact signature-to-trait mapping that can yield valid coordinates. A generic category command can cover thousands of records while identifying none of the individual traits. [Coverage audit and three named targets](recipe-first-uniprot-examples.md)

## 1. Freeze the inputs

Use the **575,748 canonical Swiss-Prot entries in release 2026_03**, comprising 209,017,843 amino acids. This matches PTM’s existing UniProt batch pin. The Swiss-Prot-only archive is 1,738,792,501 bytes with publisher MD5 `72bde90a790a012836fb9f3227e11c92`. Register the numbered archive through the project downloader. Verify its size and checksum, retain a local SHA-256 and extract the canonical sequence and metadata needed for scanning. Record the member filenames and digests, accession, sequence version, sequence hash, length, taxon, reviewed status and fragment flag. Reconcile both the entry count and residue count before scanning. Include canonical fragments with their flag and keep alternative isoforms for a later, explicitly indexed collection. [Publisher statistics](https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/knowledgebase/UniProtKB_SwissProt-relstat.html) · [Archive manifest](https://ftp.uniprot.org/pub/databases/uniprot/previous_releases/release-2026_03/knowledgebase/RELEASE.metalink) · [UniProt downloads and terms](https://www.uniprot.org/help/downloads) · [UniProt license](https://www.uniprot.org/help/license)

Freeze the PTM record bytes and catalogue at a Git revision. Compile a manifest of eligible recipes with the trait ID, signature and version, signature digest, tool/version, parameters, match criterion, coordinate semantics and source terms. Implement named adapters with explicit arguments. Defer a recipe with a reason when it has only a command template and lacks a vetted adapter or exact trait mapping. Also defer website lookups, methods requiring structures and classifiers that only emit a protein-level label. The manifest may include well-characterized traits that already have examples as controls.

## 2. Search once per distinct model

| Order | Adapter and targets | First test |
|---|---|---|
| P0 | Pfam HMMER on M5, using the model’s gathering thresholds | Replay the ENO1 control. Then test the empty Pfam traits PF05295 and PF10285 on O77206. Verify one N-terminal hit and three separate catalytic-domain hits against the sequence and model releases chosen for the test. |
| P1 | PROSITE profiles with a profile-capable scanner | Use PS51326 on chicken avidin P02701. The expected precursor interval is 26–149. Verify the profile backend on M5. Treat PS00577 as a separate pattern with its own identity. |
| P2 | Other exact models and record-specific motifs | Add PGAP profiles with their own trusted cutoffs. Add a PROSITE pattern adapter that parses native syntax, honors terminal anchors and the documented overlap policy, and emits positions per FASTA record. Calibrate each new adapter with named positives and negatives before adding its models. |

Select models for empty traits first. For Pfam, the adapter resolves the catalogue recipe into the following invocation using the verified inputs and a fresh run directory:

```bash
hmmsearch --cut_ga --domtblout "$run_dir/domains.tbl" \
  "$pinned_pfam_model" "$canonical_fasta" > "$run_dir/hmmsearch.out"
```

Reuse one model search across mappings only where each mapping has a reviewed biological basis. Initially partition HMMER work by model and give each job the **same complete, ordered target FASTA**. Keep target entries with identical sequence bytes distinct by accession. Persist raw domain hits and all qualifying copies. Batch compatible queries to reduce launch overhead, benchmark I/O, and compare normalized output with the single-model reference. If later partitioning by target, demonstrate identical calls and equivalent statistics on the same dataset. HMMER sequence E-values depend on the total target count, and conditional domain E-values also depend on the targets reported for each query. [PTM recipes](../data/methods/methods.yaml) · [Existing M5 controls](../data/methods/sequence-controls.md) · [HMMER search options](https://manpages.debian.org/trixie/hmmer/hmmsearch.1.en.html)

## 3. Store ISA as a separate, queryable result

Define a LinkML class for ISA occurrences and validate an external, release-versioned results table against it. Reuse PTM’s sequence identity and coordinate conventions and its precedent for separate computed observations. In the UI, use the full PTM label and a distinct ISA filter. In exports, namespace the evidence class under PTM. The GO code `ISA` has a different expansion, “Inferred from Sequence Alignment.” Record a method-specific ECO term only when its definition fits. [PTM schema](../src/proteintraitsmech/schema/proteintraitsmech.yaml) · [GO evidence codes](https://geneontology.org/docs/guide-go-evidence-codes/)

| Store | Required contents |
|---|---|
| Occurrence | PTM trait ID and pinned mapping identity, `evidence_class=ISA`, UniProt accession and release, sequence version/hash, coordinate frame, ordered one-based inclusive segments or discrete positions, and model ID/version. One protein can have several distinct occurrences of the same model. |
| Evidence for the call | Occurrence ID, run ID, adapter and executable digest, signature digest, match criterion, native coordinates and locator for the raw hit. For scored models retain the cutoff, score and units, reported E-values and search space. An exact pattern records the satisfied pattern and overlap policy. Keep HMM model coordinates and envelopes separate from target alignment coordinates. |
| Run and coverage | Input manifests, planned model partitions, searched sequences and residues, start/end time, completion state, raw and normalized output digests, counts and software versions. Only a completed search can support a “no reported hit” result. |

For example, the existing five-protein control reports Pfam PF00113.29 on human ENO1 (P06733, Swiss-Prot 2026_03, sequence version 2) at **143–430**, with a domain score of **497.3 bits**. That row illustrates the proposed ISA representation. Its E-value belongs to the five-protein run and must be recomputed for the full collection. Keep discontinuous segments from one match together and repeated domain matches in distinct rows. Reject out-of-bounds intervals, wrong sequence versions and fabricated site positions from whole-protein calls. [Published control rows](../data/methods/enolase-family-results.tsv) · [Coordinate handling](../scripts/fetch_interpro_frame.py)

Use a deterministic occurrence ID over trait mapping, exact target identity, model identity and normalized coordinates. Give each execution and raw evidence row its own ID so that retries deduplicate and independent runs retain their provenance. Write compressed hit partitions and a manifest to release storage, with a trait/accession index for lookup. Commit schemas, compact summaries and test fixtures to Git. Publish each partition atomically after checking its digest and completion counters. An interrupted partition remains retryable. Publish the release index only when all expected partitions are accounted for. Preserve ISA records if a curator later links a separately qualified occurrence through PTM’s existing promotion process.

## 4. Run in measured stages

| Stage | Work on M5 | Exit condition |
|---|---|---|
| Contract and canary | Implement acquisition, one Pfam adapter, a normalized writer and validator. Use the production launcher on the existing control inputs, first for one model and protein, then for the two Pfam models on all five control proteins. | Recover ENO1/PF00113 at 143–430 and reproduce the Pfam subset’s four expected hits and six completed no-hits. The full four-model fixture adds SFLD and PGAP controls for their respective adapters. Verify durable rows and hashes, coordinate bounds and identical IDs on retry. |
| Bounded pilot | Run the two empty Pfam traits on O77206 through the general adapter, then a deterministic, taxonomically diverse 10,000-entry sample with separately labeled controls. Include short, long and fragment sequences. | Independent QA verifies the selected hits and credible negatives, compares an interrupted/resumed run with its uninterrupted equivalent, and records CPU time, residues searched, peak RAM, peak scratch, output bytes and throughput by model. |
| First full collection | Run **one** pilot-approved model over all 575,748 entries. Inspect the written partition. Expand to a proposed first tranche of **25 distinct models** for empty traits, subject to the measured disk, RAM and CPU budget. | The manifest reconciles expected and completed model searches, input counts, checksums and hit totals. The release provides a downloadable occurrence table, lookup index, coverage summary and QA report. |
| Expansion | Rank further model sets by additional empty traits covered, sampled precision and cost. Rerun the selected models on 2026_04 as a separately identified release. Evaluate a bounded TrEMBL or reference-proteome cohort after Swiss-Prot. | Report gains, losses and sequence/version changes by release and collection. Preserve isoform coordinates and accession identity if alternate sequences are introduced. |

The December 12 M5 inventory showed HMMER 3.4, 48 GiB RAM and about 76 GiB free. Recheck free space before allocating workers. Use measured per-model CPU time and per-worker peak usage to budget the tranche, leaving space for input, temporary output and the previous published generation. The enolase fixtures establish correctness on a small panel and supply no full-collection runtime estimate.

QA should review a stratified sample of hits by model, score band where available, taxon and repeat status. Include near-threshold hits and difficult negatives. Keep held-out positives separate from calibration, flag annotations derived from the same model, and report unresolved cases, sampling weights and uncertainty alongside any precision estimate.

For curators, produce a shortlist for each previously empty trait from the complete hit table. Prefer distinct organisms, complete sequences and clear coordinates, using score margins only within the same model and cutoff. Keep all repeat copies and link each selection back to the raw result. Report **distinct previously empty traits with ISA**, **protein–trait pairs**, **localized occurrences** and **qualified canonical examples** independently. Three PF10285 hits on one protein can add one trait with ISA, one pair, three occurrences and zero qualified examples. The first deliverable is a reproducible ISA search and result partition. Curator promotion is an optional downstream use.
