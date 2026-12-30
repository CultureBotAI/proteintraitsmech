# After #1981, 2026-12-29. Format two specific private technical observations.
# Run only after independent QA and local validation. Inputs are the final
# record_review.py inspection on stdin, --slurpfile receipt the inspected
# full.json, --arg digest its SHA-256, --arg start and --arg finish UTC.
# Keep stdout private. No scientific assessment, approval or record writer.

def insist($ok): if $ok then . else error("review inputs differ from the inspected batch") end;
def slot: "canonical_examples[\(.example_number - 1)] \(.protein_id) \(.taxon_id)";
def dim($name; $value; $description):
  {name:$name, value:$value, definition:$description, evidence_ids:["source"]};

insist(($receipt|length)==1 and .status=="inspection_only") |
$receipt[0] as $batch |
(if $digest=="184e1d149aa306a3876330c1364f2eb79a4455c9528555af7f135510cef8dda5" then "Pfam"
 elif $digest=="bb92a66ea32ad323a9f9d90fa59ce158dbb3a0c6534295a4a6fc70b5ae3f8933" then "InterPro"
 else error("unknown archive") end) as $db |
(".temp/"+($db|ascii_downcase)+"/") as $dir |
(.source.inputs|map({key:.path,value:.sha256})|from_entries) as $pins |
insist($pins[$dir+"plan.json"]==$batch.plan_sha256 and
       $pins[$dir+"strict.tsv"]=="b184ed5450b968070bb6c75648407e388f41a1eaf7017890723cf560999fc3f7" and
       $pins[$dir+"grounding.tsv"]=="c6f7ceeb2c34880abf5c1553bf466322c45f166825d78e91d993b098d37ea2c9" and
       $pins[$dir+"graphs.log"]!=null and $pins[$dir+"targets.json"]!=null and
       $pins[$dir+"qa.md"]==(if $db=="Pfam" then
           "245411dc6d50368327228546f2ecef08d2c8891339219a0e02d086dab753b748"
           else "fa5f1adb6a5b8cd65e2a200a4f163efecaeca244860dd0741afd0da583d9493f" end)) |
insist(.source.git_revision=="6e27a5f50031f6e66b4608cfe4e6560c4b0056ea" and
       $batch.base==.source.git_revision and $batch.pending==0 and $batch.links==0 and
       $batch.writes==0 and $batch.promotions==0 and
       ([.source.inputs[]|select(.path==$dir+"full.json" or .path==$dir+"replay.json")|.sha256]
        ==[$digest,$digest])) |
([.source.inputs[]|select(.role=="target")|[.path,.sha256]]|sort) as $paths |
insist($paths==([$batch.rows[]|[.record_path,.record_sha256]]|unique|sort)) |
[.targets[] as $target |
 [$batch.rows[]|select(.trait_id==$target.target_id and .record_path==$target.path)|
  if $db=="Pfam" then .options[] else . end] as $options |
 insist(($options|length)>0 and $target.selector==($options|map(slot)|join(" | "))) |
 insist(all($options[];
   if .disposition=="held" then ($db=="Pfam" and .reasons==["missing_function_context"])
   else .snapshot.issues==[] and .example_number==.snapshot.example_number and
        .disposition==(if $db=="Pfam" then "source_verified" else "source_consistent" end) and
        ((.identity // .) | .reviewed==true and .residues_equal==true and .uniprot_release=="2026_03")
   end)) |
 {id:$target.target_id, options:$options,
  status:(if ($options|length)==2 then "unresolved"
          elif $options[0].disposition=="held" then "held" else "single" end)}
] as $groups |
insist(($groups|map(.status)|sort|group_by(.)|map(length))==
       (if $db=="Pfam" then [4,30,1] else [2,1] end)) |
($groups|map(.id)) as $ids |
{
  schema_version:"1.0.0", repository, source, targets, kind:"batch",
  review_id:(($finish|gsub("[-:]";""))+"-"+($db|ascii_downcase)+"-sources-1981"),
  started_at:$start, finished_at:$finish, skill:"ground-protein-example",
  title:($db+" legacy example provenance after #1981"),
  reviewer:{identity:"Codex M1", kind:"agent", independence:"self_review",
    independence_basis:"The coordinator checked the frozen targets and worker receipts with separate M5 lead QA."},
  completion:"completed", verdict:"pass_with_limitations", scientific_review:false,
  summary:"The recorded slot bindings reproduced. All alternatives, holds and legacy qualifications remain in place.",
  scope:{coverage:"full", reviewed_target_ids:$ids, population_size:($ids|length),
    selection:(if $db=="Pfam" then "Only 35 current-name records and their 36 saved options. Twenty earlier-name records excluded."
               else "Only four wording variants on three records. Two ambiguous partners remain outside this assessment." end),
    description:"Original plant and budding yeast profile examples only. No new taxon or protein search."},
  checks:[{check_id:"bindings",name:"Record and receipt reconciliation",required:true,status:"passed",
           summary:"Matched record hashes, original slots, prior review scope, repeat and independent QA.",
           target_ids:$ids,evidence_ids:["source","qa"]},
          {check_id:"validation",name:"Local PTM validation",required:true,status:"passed",
           summary:"Strict and grounding validators returned no errors. Graph audit had no applicable graphs.",
           target_ids:$ids,evidence_ids:["validation"]}],
  evidence:[{evidence_id:"source",kind:"database",reference:($dir+"full.json"),snapshot_sha256:$digest,
             accessed_at:$finish,support:"supports",locator:"rows by trait and original example number",
             summary:"Original profile associations and saved outcomes from the Swiss-Prot 2026_03 source audit."},
            {evidence_id:"qa",kind:"prior_review",reference:($dir+"qa.md"),accessed_at:$finish,
             support:"supports",summary:"Separate M5 review of the exact associations, source checks and holds."},
            {evidence_id:"validation",kind:"validation",reference:($dir+"strict.tsv, grounding.tsv and graphs.log"),
             accessed_at:$finish,support:"supports",summary:"Validation of the unmodified trait files on the pinned base."}],
  assessments:[$groups[] |
    {assessment_id:("slot-"+(.id|gsub("[^A-Za-z0-9-]";"-"))), area:"provenance",
     topic:"Original record and saved example association", outcome:"supported", target_ids:[.id],
     evidence_ids:["source","qa","validation"],
     summary:(if .status=="held" then "Original slot confirmed. Missing FUNCTION context stops further verification."
              elif .status=="unresolved" then "Both options have source support. Neither is preferred."
              elif $db=="InterPro" then "The checked variant has source support. The deferred partner stays unresolved."
              else "One source-verified option. No decision on biological role." end),
     dimensions:[dim("original"; (.options|map(slot)|join(" | ")); "Zero-based example position, accession and registry taxon"),
                 dim("release";"2026_03";"Archived Swiss-Prot release"),
                 dim("coordinates";"none assessed";"No residue interval claimed"),
                 dim("tier";"legacy profile";"Original qualification retained")]}],
  findings:[], actions:[],
  limitations:["Technical review only. No biological role, coordinate, installation or promotion decision.",
               "The original organisms were fixed by the approved scope. Raw source data remain private on M5."]
}
