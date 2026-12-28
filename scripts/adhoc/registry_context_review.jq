# PTM #1947 follow-up, 2026-12-28. Format the private technical observation.
# This is a historical observation only. Verify both file hashes before use.
# targets mode reads batch.json. review mode reads the inspection JSON and --slurpfile batch.
# Keep target lists and the saved review private with the archived receipts.

if $mode == "targets" then
  {targets: [.rows[]|{target_id:.trait_id,path:.record_path,
    selector:("canonical_examples entry "+(.snapshot.example_number|tostring)+" for "+.protein_id),
    label:.trait_id,record_class:"ProteinTraitRecord",kind:"maintained",
    ownership_note:"The original SWISSPROT_PROFILE selection used scripts/suggest_canonical_examples.py. Future changes require a reviewed registry link through scripts/plant_registry_link_apply.py."}]}
elif $mode == "review" then
  $batch[0] as $b |
  [.targets[].target_id] as $ids |
  [$b.rows[] | select(.disposition=="identity_only") | .trait_id] as $project |
  [$b.rows[] | select(.disposition=="outside_stored_cap") | .trait_id] as $held |
  if .source.git_revision != "cc1aeae667ecb61096c04082c27e85dffc1f8261" or
     $b.base != .source.git_revision or $b.stage != "batch" or
     $ids != [$b.rows[].trait_id] or ($project|length)!=23 or ($held|length)!=2 or
     ([.source.inputs[]|select(.role=="target")|[.path,.sha256]]|sort) !=
     ([$b.rows[]|[.record_path,.record_sha256]]|sort) then error("wrong input") else . end |
  {
    schema_version:"1.0.0", review_id:"20261228T200214Z-registry-missing-function",
    title:"Sequence identities for 25 ribosomal trait records without an archived FUNCTION section",
    started_at:"2026-12-28T19:54:58Z", finished_at:"2026-12-28T20:02:14Z",
    kind:"category", repository, source, targets,
    skill:"review-yaml-category",
    reviewer:{identity:"Codex with M5 lead QA", kind:"agent", independence:"self_review",
      independence_basis:"The author ran the new helper. The M5 lead independently reconstructed the cohort, carrier identities and rendered hashes from the original inputs."},
    completion:"completed", verdict:"pass_with_limitations", scientific_review:false,
    summary:"All 25 archived context skips were checked. Twenty-three support an identity-only preview. Two must retain the historical classification hold. No scientific qualification or installation is authorized.",
    scope:{description:"Stored CDD and InterPro ribosomal examples on reviewed Arabidopsis proteins.",
      selection:"Every missing_function_context first failure from the sealed second preview for #1945.",
      coverage:"full", population_size:25, reviewed_target_ids:$ids},
    checks:[{check_id:"replay",name:"Frozen identity projection and exact replay",required:true,
      command:"cmp batch.json repeat.json",exit_code:0,expected_exit_code:0,status:"passed",
      summary:"The second run matched the first byte for byte after replay of the single control.",
      target_ids:$ids,evidence_ids:["ledger"]}],
    evidence:[{evidence_id:"ledger",kind:"validation",support:"supports",
      reference:"M5 2026-12-28 private context/batch.json",
      snapshot_sha256:"65d9cbd0430b8ca5e5ba7d4af6f9c6cb7596203b1e0dd24ca978db437c0e2518",
      locator:"rows keyed by trait_id, identity, dat_dr_line and snapshot.classification_rank",
      accessed_at:"2026-12-28T20:02:14Z",
      summary:"The reviewed 2026_03 primary accessions, residues, taxa, dates, versions, historical metadata and exact database cross-references matched. Complete archived entries for all ten proteins lacked a FUNCTION header."}],
    assessments:[{assessment_id:"identity",area:"identity",topic:"Sequence and record identity",
      outcome:"supported",target_ids:$ids,evidence_ids:["ledger"],
      summary:"The same ten registry proteins matched the frozen DAT, FASTA and profile inputs. All 25 stored lists match the historical first twelve classifications."},
      {assessment_id:"links",area:"grounding",topic:"Read-only projection",outcome:"supported",
       target_ids:$project,evidence_ids:["ledger"],
       summary:"The three identity fields reverse exactly and preserve the 155 other examples."},
      {assessment_id:"cap",area:"grounding",topic:"Omitted classifications",outcome:"concern",
       target_ids:$held,evidence_ids:["ledger"],
       summary:"Ranks 14 and 15 lie beyond the stored prefix. No replacement carrier or inferred membership was accepted."}],
    boundary_decisions:[{action:"retain",target_ids:$project,evidence_ids:["ledger"],
       rationale:"Distinct sites, domains and superfamilies keep separate identifiers even where they share a carrier."},
       {action:"defer",target_ids:$held,evidence_ids:["ledger"],
       rationale:"Keep both capped InterPro records outside the identity projection pending an independent historical review."}],
    findings:[],actions:[],
    limitations:["This is a technical identity assessment. Neither function, coordinates nor scientific qualification were assessed.",
      "Only the sealed first-failure cohort was checked. No additional carriers were selected."]
  }
else error("select targets or review") end
