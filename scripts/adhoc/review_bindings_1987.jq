# Technical position review after #1987, 2026-12-30. Private input and output.
# Run on record_review.py inspect JSON after the slot helper, validator and
# graph results have been checked. Pass --arg db Pfam or InterPro, --arg start
# and --arg finish UTC, --arg phase control or full, and --slurpfile positions
# on the inspected targets.json. The native saver rechecks the input hashes.

def require($condition): if $condition then . else error("review inputs changed") end;
require(.status=="inspection_only" and .source.git_revision=="3c17229e591f6ec8beaf43ab8633ade45e6719e7") |
require(($db=="Pfam" or $db=="InterPro") and ($phase=="control" or $phase=="full")) |
(".temp/"+$db+"-"+$phase+"/") as $dir |
(.source.inputs|map({key:.path,value:.sha256})|from_entries) as $hash |
require(($hash|length)==(.source.inputs|length)) |
({
  "Pfam-control":["721fe31fec40d7aff6df7ea911f66f5f8d672f5eabb21e6bae7570cf1cc3af09",
                  "51851b62af2cd94e7b71619a7dd54f099611ed942944c3bd3f6b5fea4a3ae5a5"],
  "Pfam-full":["a4889db511786a8effeb5c2b69063f2075e1cf078fb5dcd7b4192533238ad329",
               "9c9e4efcc48541aeb7b7a3b152fdcb38ac971bc9c422f8395509b76f99ff3095"],
  "InterPro-control":["3c7ca04f4ea746e6b55005c5ee9b53fb36a3892b055490b59d6620a833cd038c",
                      "1e3c90799c81c970de6fda67a53bc94e8e2d637d14521e6b204c05ada836f512"],
  "InterPro-full":["6f247358e7925b1e9f2f7af3fc922e0ea25e88d26c199c8e659eec7936d96d3f",
                   "65cfc526cdb343ce94f9b44efbf086630ded5a34a849f801674ef7d168f44006"]
}[$db+"-"+$phase]) as $expected |
require([$hash[$dir+"targets.json"],$hash[$dir+"graphs.log"]]==$expected and
        $positions==[{targets:.targets}] and
        ([.source.inputs[]|select(.role=="target")|.path]|sort)==([.targets[].path]|sort)) |
require($hash[".temp/pins/inventory.json"]=="96db100b49893cddddd5f9dce09c12dd2936a7ac23f523d5d6373fa15f422508" and
        $hash[".temp/pins/priority.json"]=="eea2227583d5dee62b56d3884c17853d3cd823f9931bbcfb388caeac191d766a" and
        $hash[".temp/pins/comparison.json"]=="d77423d5ec7702b206e785c1aff092dc759559e5f94ab33eea00b067c4fa6a70" and
        $hash[".temp/pins/decisions.json"]=="062ab713e2c67e1bb8788112fc6b45c9731681fd9efab0a4957fd004297a4562") |
require($hash[$dir+"strict.tsv"]=="b184ed5450b968070bb6c75648407e388f41a1eaf7017890723cf560999fc3f7" and
        $hash[$dir+"grounding.tsv"]=="c6f7ceeb2c34880abf5c1553bf466322c45f166825d78e91d993b098d37ea2c9") |
(.targets|map(.target_id)) as $ids |
(.targets|map(.selector|split(" | ")|length)) as $counts |
require(($ids|unique|length)==($ids|length) and
        ($counts|sort)==(if $phase=="control" then (if $db=="Pfam" then [1] else [3] end)
                         elif $db=="Pfam" then [range(19)|1]+[2]
                         else [range(56)|2]+[range(4)|3] end)) |
{
  schema_version:"1.0.0", repository, source, targets, kind:"category",
  review_id:(($finish|gsub("[-:]";""))+"-"+($db|ascii_downcase)+"-positions-"+$phase+"-1987"),
  started_at:$start, finished_at:$finish, skill:"review-yaml-category",
  title:($db+" archived example positions after #1987, "+$phase),
  reviewer:{identity:"Codex M1",kind:"agent",independence:"self_review",
    independence_basis:"The coordinator independently rebuilt the original positions from the frozen inputs."},
  completion:"completed",verdict:"pass_with_limitations",scientific_review:false,
  summary:"The original record, accession, organism and example position agree with the archived inventory.",
  scope:{coverage:"full",reviewed_target_ids:$ids,population_size:($ids|length),
    selection:((if $db=="Pfam" then "Earlier-name Pfam group" else "Two-organism InterPro wording group" end)
               + (if $phase=="control" then ", one fixed control only." else ", all original positions." end)),
    description:"Technical reconciliation of the original associations. Keep every alternative separate."},
  checks:[{check_id:"binding",name:"Identity of stored positions",required:true,status:"passed",
           target_ids:$ids,evidence_ids:["slots"],summary:"Checked record blobs and exact positions against the inventory."},
          {check_id:"validation",name:"Strict and grounding checks",required:true,status:"passed",
           target_ids:$ids,evidence_ids:["validation"],summary:"No strict, semantic or graph errors in the scope checked."}],
  evidence:[{evidence_id:"slots",kind:"prior_review",reference:($dir+"targets.json"),
             snapshot_sha256:$hash[$dir+"targets.json"],accessed_at:$finish,support:"supports",
             summary:"Original example selectors from the frozen private review inputs and Git records."},
            {evidence_id:"validation",kind:"validation",reference:($dir+"strict.tsv, grounding.tsv and graphs.log"),
             accessed_at:$finish,support:"supports",summary:"Native validators on the reviewed revision."}],
  boundary_decisions:[{action:"retain",target_ids:$ids,evidence_ids:["slots"],
    rationale:"Keep each association with its original trait. A shared name or protein alone cannot justify a merge."}],
  assessments:[.targets[]|{assessment_id:("slot-"+(.target_id|gsub("[^A-Za-z0-9-]";"-"))),
    area:"provenance",topic:"Original stored association",outcome:"supported",target_ids:[.target_id],
    evidence_ids:["slots","validation"],summary:"Original positions and organisms matched. Preserve all existing holds.",
    dimensions:[{name:"positions",value:.selector,definition:"Zero-based example index, accession and taxon",
                 evidence_ids:["slots"]}]}],
  findings:[],actions:[],
  limitations:["Technical position review only. No new claim about role, coordinates, sequence qualification or eligibility.",
               "The evidence covers the archived plant and budding yeast groups only. Expression modules are outside scope."]
}
