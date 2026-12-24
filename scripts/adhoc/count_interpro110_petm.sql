-- Count reviewed PetM matches from the InterPro 110.0 shard 21 view.
-- Source and output definitions for the algal Pfam pilot PR, 2026-12-15.
SELECT
    count(*) AS provider_locations,
    count(DISTINCT protein_accession) AS unique_reviewed_accessions,
    count(DISTINCT (protein_accession, location_start, location_end, location_fragments))
        AS unique_accession_intervals,
    count(DISTINCT taxonomy_id) AS distinct_taxa
FROM petm_shard
WHERE match_accession = 'PF08041'
    AND match_database = 'PFAM'
    AND match_database_version = '38.2'
    AND protein_status = 'reviewed';
