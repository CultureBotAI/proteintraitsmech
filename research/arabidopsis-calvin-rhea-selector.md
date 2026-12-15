# Native review staging for Arabidopsis Calvin-cycle reactions

Three whole-protein reaction candidates qualified from exact UniProtKB/Swiss-Prot 2026_04 catalytic-activity records. Only the P46283 candidate can add its staged reference to the existing registry under the current merge rules. It has a blank curator decision. This work added zero canonical examples.

| Trait and protein | 2026_04 evidence and sequence | In-memory registry check at main `bdc4f485` |
| --- | --- | --- |
| RHEA:17461, P46283 (sedoheptulose-1,7-bisphosphatase) | 393 aa, SV1. The reviewed reaction has no explicit ECO. | New reference accepted. No existing occurrence evidence for this accession. |
| RHEA:23124, O03042 (RuBisCO large subunit) | 479 aa, SV1. The source reaction carries ECO:0000255 and ECO:0000305. | Conflict with the 2026_03 durable reference. Five existing InterPro-match evidence records and five qualified-record bindings depend on this accession. |
| RHEA:19365, P25697 (phosphoribulokinase) | 395 aa, SV1. The reviewed reaction has no explicit ECO. | Conflict with the 2026_03 durable reference. Two existing InterPro-match evidence records and two bindings depend on this accession. |

All three proteins have exactly the sequence in the original [frozen discovery](arabidopsis-calvin-rhea-discovery.md). Untagged catalytic reactions use PTM's existing Swiss-Prot evidence rule. The reviewed-entry annotation does not establish experimental measurement. In both conflicts the normalized selected reference differs from the durable one only by release. The installed occurrence evidence is keyed to sequence identity and has linked qualified records. Promoting source membership requires a same-release durable reference. Resolving those conflicts requires a separately reviewed change that preserves the previous evidence and bindings.

## Replay

Use a full checkout or include the three Rhea YAML files in a sparse checkout. The adapter reads trait identity from original Git objects at `16a6d533cb14575df83f758ab80e5e9608abdad5`. The resolver independently reads the actual YAML file in the checkout. The registry comparison uses main `bdc4f485ffee3f122edcb6de5b0d426b68d5ec56`. Its grounding implementation and installed registry match the integration revision.

Use a fresh private directory for each batch. First run the frozen O03042 canary, then its independently dated canary. The frozen two-protein panel and the single missing-reference P46283 probe follow the same workflow. P46283 uses the four-protein discovery JSON and the extra `--unregistered-canary` switch. It requires the exact original P46283 discovery row whose only hold was the missing production registry reference.

The following commands use the existing PTM launchers. Set `D` to the private output directory, `DISCOVERY` to the frozen JSON, `SOURCE` to `calvin-rhea-2026-03` or `calvin-rhea-2026-04`, and `BATCH` to a distinct batch ID for each run. Before the first network request, inspect the request plan and verify the exact accession set.

```sh
python scripts/adhoc/select_calvin_rhea_candidates.py "$DISCOVERY" > "$D/queue.jsonl"
python scripts/select_uniprot_review_batch.py --queue "$D/queue.jsonl" --batch "$SOURCE" \
  --batch-id "$BATCH" --out "$D/selected.jsonl" --manifest-tsv "$D/selected.tsv" \
  --manifest-json "$D/manifest.json" --apply
fetch=(python scripts/fetch_uniprot_registry.py --queue "$D/selected.jsonl" \
  --selector-manifest "$D/manifest.json" --batch "$BATCH" --expect-release 2026_04 \
  --out "$D/registry.jsonl" --blocked "$D/blocked.tsv" --receipt "$D/fetch-receipt.json" \
  --membership-out "$D/memberships.jsonl")
"${fetch[@]}" > "$D/plan.json"
"${fetch[@]}" --request-plan "$D/plan.json" --apply
python scripts/ground_uniprot_examples.py resolve --queue "$D/selected.jsonl" \
  --selector-manifest "$D/manifest.json" --fetch-request-plan "$D/plan.json" \
  --fetch-receipt "$D/fetch-receipt.json" --providers protein-registry,uniprot-membership \
  --protein-registry "$D/registry.jsonl" --membership-registry "$D/memberships.jsonl" \
  --registry-blocked "$D/blocked.tsv" --expect-uniprot-release 2026_04 --batch "$BATCH" \
  --out "$D/resolved.jsonl" --review "$D/review.tsv" --registry-out "$D/resolved-registry.jsonl" \
  --evidence-out "$D/evidence.jsonl"
```

The frozen candidates correctly reject a live 2026_04 resolution. For the separate dated pass, save the original HTTP body or repeat the precise request URL and headers from the native plan. The adapter checks the SHA-256 against both the pinned original body and the verified fetch receipt, then independently extracts the exact reaction from those bytes. A later source release will require a new observation. Use the following producer in place of the first command above with `OBS` pointing at the frozen candidates' observed fetch and `D` pointing at the new private output directory.

```sh
python scripts/adhoc/select_calvin_rhea_candidates.py "$DISCOVERY" \
  --observation-plan "$OBS/plan.json" --observation-receipt "$OBS/fetch-receipt.json" \
  --observation-response "$OBS/repeat-response.json" > "$D/queue.jsonl"
```

Run the same selector, fetch and resolution commands in `D`. This second fetch qualifies a separately identified 2026_04 candidate. Each private decision sheet is emitted by the resolver with the decision, reviewer, date and notes blank. Compare a qualified set against the original durable registry by running the following command.

```sh
python scripts/adhoc/check_calvin_rhea_reference_merge.py "$D/resolved.jsonl" \
  "$D/resolved-registry.jsonl" > "$D/registry-compatibility.json"
```

The check calls the production reference merge with the selected rows in memory. The P46283 result covers that registry check only. Curator review and approval for promotion remain separate steps. UniProtKB data and catalytic evidence are from the UniProt Consortium. [UniProt attribution](https://www.uniprot.org/help/license)
