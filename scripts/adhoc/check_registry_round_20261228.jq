# PTM #1947, 2026-12-28. Cross-check the private inventory and the two dry runs.
# jq -e -s -f scripts/adhoc/check_registry_round_20261228.jq INDEX CONTEXT ROUND
# Inputs are the original JSON receipts, verified by their owners before this join.
# Output contains aggregate counts only. No record or carrier approval.
def require($ok; $why): if $ok then . else error($why) end;
def distinct_count: unique | length;
def sha256: type == "string" and test("^[a-f0-9]{64}\\z");
def identity_ok($source):
    (.record_sha256 | sha256) and .record_sha256 == .reversed_sha256 and
    (.projected_sha256 | sha256) and .record_sha256 != .projected_sha256 and
    ($source.sequence_sha256 | sha256) and $source.uniprot_release == "2026_03" and
    ($source.sequence_version | type == "number" and . > 0 and . == floor) and
    .added_fields == ($source | {sequence_version,sequence_sha256,uniprot_release});
# #1957. Interpret only the reviewed positions of the frozen plan. Never
# convert a provisional shortlist category into a claim about protein function.
def role_review($r):
    INDEX($r.rows[]; .position) as $visits |
    [[18,5,"cytoskeleton"],[50,18,"photosynthesis"],[64,26,"photosynthesis"],
     [78,32,"compartment organization"],[90,41,"compartment organization"],
     [91,42,"compartment organization"],[101,49,"compartment organization"]] as $checks |
    require($r.plan_sha256 == "5d0ff6321f120f552edcf4c541bbd2e6afda565ab529530f4b16a0f4a25da9c8"
            and all($checks[]; . as $expected | $visits[.[0]|tostring] |
                [.position,.rank,.role] == $expected and .function_evidence.review == "provisional_AI")
            and any($r.skipped[]; .position == 80 and .reason == "insufficient_positive_role");
            "role review does not match the frozen visits") |
    {direct_role_approvals:0, missing_function_previews:23,
     provisional_labels_held:[
        {visit:18, context:"Centromere recognition and histone localization"},
        {visit:91, context:"Actin assembly and formin recruitment"},
        {visit:101, context:"SCF substrate recognition and cell-cycle requirements"}],
     photosynthesis_association_only:[50,64], preserve_similarity_qualifiers:[78,90],
     retain_subject_hold:[80]};
require(length == 3; "expected exactly three receipts") |
.[0] as $index | .[1] as $context | .[2] as $round |
require($index.inventory_only == true and $index.stage == "full" and
        $context.stage == "batch" and $round.stage == "batch" and
        $context.base == $index.base and $index.base == "cc1aeae667ecb61096c04082c27e85dffc1f8261" and
        $round.writes == 0 and $context.writes == 0 and
        $round.promotions == 0 and $context.promotions == 0 and $round.approvals == 0;
        "wrong stage or nonzero actions") |
require(($index.rows|length) == 48094 and ([$index.rows[].trait_id]|distinct_count) == 48094;
        "unexpected inventory") |
[$context.rows[] | select(.disposition == "identity_only")] as $ribosomal |
($ribosomal + $round.rows) as $candidates |
require(($context.rows|length) == 25 and ($ribosomal|length) == 23 and
        ([$context.rows[] | select(.disposition == "outside_stored_cap" and
            .snapshot.issues == ["outside_stored_cap"] and .snapshot.cap == 12 and
            (has("added_fields") | not)) | .snapshot.classification_rank] | sort) == [14,15] and
        ($round.rows|length) == 50 and ($round.skipped|length) == 53 and
        $round.traits_checked == 103 and
        ([$round.rows[].position,$round.skipped[].position]|sort) == [range(1;104)] and
        ([$context.rows[].trait_id,$round.rows[].trait_id,$round.skipped[].trait_id] | distinct_count) == 128;
        "wrong scope or repeated trait") |
require(all($ribosomal[]; .function_verified == false and identity_ok(.identity)) and
        all($round.rows[]; identity_ok(.)); "invalid projection hashes or sequence pins") |
INDEX($index.rows[]; .trait_id) as $gaps |
require(all($candidates[];
    . as $row | $gaps[$row.trait_id] as $gap |
    $row.record_path == $gap.path and $row.blob == $gap.blob and
    $row.full_byte_reversal == true and
    $row.prior.strict == 0 and $row.projected.strict == 1 and $row.projected.qualified == 0 and
    $row.coordinate_claims == 0 and $row.qualification == "LEGACY_UNVERIFIED" and
    ([$gap.matches[] | select(.protein_id == $row.protein_id and .number == $row.example_number
                              and .stored == true and .profile == true)] | length) == 1);
    "projection failed inventory join or changed claim type") |
{identity_previews:($candidates|length), unique_proteins:([$candidates[].protein_id]|distinct_count),
 role_review:role_review($round),
 siblings_unchanged:([$candidates[].unchanged_siblings]|add),
 by_source:($candidates|group_by(.trait_id|split(":")[0])|
            map({source:(.[0].trait_id|split(":")[0]),traits:length})),
 by_taxon:($candidates|group_by(.taxon_id // .identity.taxon_id)|
           map({taxon:(.[0].taxon_id // .[0].identity.taxon_id),traits:length})),
 writes:0, promotions:0}
