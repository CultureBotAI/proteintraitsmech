"""Coordinate accounting must not turn candidate or membership rows into coverage."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import build_cooccurring_protein_profiles as profiles
import rank_cooccurring_trait_proteins as rank


def fixture():
    proteins = {
        'UniProtKB:P00001': {'protein_id': 'UniProtKB:P00001', 'sequence_sha256': 'a'*64,
                            'taxon_id': 'NCBITaxon:83333', 'taxon_label': 'E. coli', 'reviewed': True},
        'UniProtKB:P00002': {'protein_id': 'UniProtKB:P00002', 'sequence_sha256': 'b'*64,
                            'taxon_id': 'NCBITaxon:9606', 'taxon_label': 'Human', 'reviewed': True},
    }
    row = {'trait_id': 'Pfam:PF1', 'protein_id': 'UniProtKB:P00001',
           'sequence_sha256': 'a'*64, 'source_trait_id': 'Pfam:PF1',
           'source_evidence_id': 'ug-evidence:1', 'scope': 'LOCALIZED',
           'qualification_status': 'QUALIFIED', 'coordinate_frame': 'UNIPROT_CANONICAL',
           'intervals': [{'start': 2, 'end': 4}, {'start': 9, 'end': 11}],
           'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}
    rows = [row, {**row, 'trait_id': 'InterPro:IPR1', 'source_evidence_id': 'ug-evidence:2'},
            {**row, 'trait_id': 'MCSA:1', 'source_trait_id': 'MCSA:1',
             'source_evidence_id': 'ug-evidence:3', 'intervals': [],
             'residue_positions': [3, 10], 'expected_residues': 'AC', 'trait_axis': 'FUNCTION'},
            {**row, 'trait_id': 'GO:1', 'scope': 'WHOLE_PROTEIN', 'intervals': [],
             'trait_category': 'FUNC_BIOLOGICAL_PROCESS', 'trait_axis': 'FUNCTION',
             'source_evidence_id': 'ug-evidence:4'}]
    traits = {r['trait_id']: {'trait_axis': r['trait_axis'], 'trait_category': r['trait_category']}
              for r in rows}
    traits['Pfam:PF2'] = {'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}
    return proteins, rows, traits


def test_geometry_hierarchy_echoes_and_membership_are_separate():
    index = rank.build_index(*fixture())
    p = index['track_a'][0]
    assert p['n_localized_traits'] == 3
    assert p['n_distinct_source_assertions'] == 2
    assert p['n_loci'] == 2
    assert p['has_multi_interval'] and p['has_residue_positions']
    assert p['n_whole_protein_traits'] == 1
    assert index['baseline']['overall']['localized_trait_histogram'] == {0: 1, 3: 1}
    assert index['baseline']['prokaryotic']['proteins'] == 1
    assert p['localized_occurrences'][0]['intervals'] == [{'start': 2, 'end': 4}, {'start': 9, 'end': 11}]


def test_deterministic_and_profiles_do_not_duplicate_sequences():
    proteins, rows, traits = fixture()
    first = rank.build_index(proteins, rows, traits)
    assert first == rank.build_index(dict(reversed(list(proteins.items()))), list(reversed(rows)), traits)
    first['input_pins'] = {'registry': 'pin'}
    output = list(profiles.profiles(first))
    assert len(output) == 1
    assert 'sequence' not in output[0]
    assert len(output[0]['trait_occurrences']) == 3
    assert output[0]['trait_occurrences'][0]['qualification_status'] == 'QUALIFIED'


def test_candidates_never_count_and_readiness_precedes_hub_overlap():
    proteins, rows, traits = fixture()
    candidate = {**rows[0], 'trait_id': 'Pfam:PF2', 'candidate_status': 'LOCATION_VERIFIED',
                 'source_release': '1', 'reviewed': True, 'reasons': [], 'taxon_id': 'NCBITaxon:83333'}
    blocked_hub = {**candidate, 'reasons': ['blocked']}
    ready_other = {**candidate, 'protein_id': 'UniProtKB:P00002', 'sequence_sha256': 'b'*64}
    result = rank.build_index(proteins, rows, traits, [blocked_hub, ready_other])
    assert result['baseline']['overall']['traits_with_localized_coordinates'] == 3
    assert result['track_b'][0]['candidates'][0] == ready_other
    assert result['track_b'][0]['hub_overlap'] == 3
    stale = {**candidate, 'sequence_sha256': 'c'*64}
    assert rank.build_index(proteins, rows, traits, [stale])['track_b'][0]['hub_overlap'] == 0


def test_taxonomy_unknown_is_not_prokaryotic_and_filters_are_explicit():
    proteins, rows, traits = fixture()
    proteins['UniProtKB:P00001']['taxon_id'] = 'NCBITaxon:999999'
    result = rank.build_index(proteins, rows, traits, taxon_domain='prokaryotic')
    assert result['track_a'] == []
    assert result['baseline']['unknown_domain_proteins'] == 1
    with pytest.raises(ValueError, match='domain'):
        rank.build_index(proteins, rows, traits, domains={'NCBITaxon:999999': 'microbe'})


def test_exact_sequence_hub_scores_do_not_mix_isoforms_or_membership():
    _, rows, _ = fixture()
    rows.append({**rows[0], 'protein_id': 'UniProtKB:P00001-2'})
    rows.append({**rows[0], 'trait_id': 'Pfam:PF9', 'sequence_sha256': 'b'*64})
    assert rank.hub_scores(rows) == {('UniProtKB:P00001', 'a'*64): 3,
                                    ('UniProtKB:P00001-2', 'a'*64): 1,
                                    ('UniProtKB:P00001', 'b'*64): 1}


def test_geometry_does_not_collapse_discontinuity_to_envelope():
    _, rows, _ = fixture()
    contiguous = copy.deepcopy(rows[0])
    contiguous['intervals'] = [{'start': 2, 'end': 11}]
    assert rank.geometry(rows[0]) != rank.geometry(contiguous)


def test_filter_recomputes_track_b_readiness_and_hub_overlap():
    proteins, rows, traits = fixture()
    base = {**rows[0], 'trait_id': 'Pfam:PF2', 'candidate_status': 'LOCATION_VERIFIED',
            'source_release': '1', 'reviewed': True, 'reasons': [], 'taxon_id': 'NCBITaxon:83333'}
    blocked = {**base, 'reasons': ['needs-source-review']}
    ready = {**base, 'protein_id': 'UniProtKB:P00002', 'sequence_sha256': 'b'*64,
             'taxon_id': 'NCBITaxon:9606'}
    result = rank.build_index(proteins, rows, traits, [ready, blocked], taxon_domain='prokaryotic')
    assert result['track_b'][0]['readiness_tier'] == 2
    assert result['track_b'][0]['candidates'] == [blocked]


def test_native_receipt_and_exact_occurrence_validation(tmp_path):
    """Exercise real native loaders on one immutable committed evidence fixture."""
    import grounding_registry_layout as layout

    repo = Path(__file__).resolve().parents[1]
    evidence = next(row for row in rank.read_rows(repo / 'data/grounding/occurrence_evidence.jsonl.d/00.jsonl')
                    if row['scope'] == 'LOCALIZED' and row['mapping_method'] == 'INTERPRO_MATCH'
                    and not row.get('inheritance_path'))
    binding = next(row for row in rank.read_rows(repo / 'data/grounding/qualified_record_bindings.jsonl.d/00.jsonl')
                   if row['evidence_id'] == evidence['evidence_id'])
    assert evidence['evidence_id'] == binding['evidence_id']
    proteins = rank.read_rows(repo / 'data/grounding/protein_registry.jsonl')
    protein = next(p for p in proteins if p['protein_id'] == evidence['protein_id'])
    grounding = tmp_path / 'data/grounding'
    grounding.mkdir(parents=True)
    (grounding / 'protein_registry.jsonl').write_text(rank.canonical(protein) + '\n')
    for name, row in [('occurrence_evidence', evidence), ('qualified_record_bindings', binding)]:
        for path, data in layout.plan_sharded_write(grounding / (name + '.jsonl.d'), layout.canonical_line(row)):
            path.parent.mkdir(parents=True, exist_ok=True)
            if data is not None:
                path.write_bytes(data)
    record = tmp_path / binding['record_path']
    record.parent.mkdir(parents=True)
    record.write_bytes((repo / binding['record_path']).read_bytes())
    refs, occurrences, pins = rank.qualified_snapshot(tmp_path)
    assert refs[protein['protein_id']]['sequence_sha256'] == protein['sequence_sha256']
    assert occurrences[0]['intervals'] == evidence['intervals']
    assert pins['protein_registry_sha256'] == rank.digest(grounding / 'protein_registry.jsonl')
    record.write_text(record.read_text() + '\n')
    with pytest.raises(ValueError, match='binding_record_sha256_mismatch'):
        rank.qualified_snapshot(tmp_path)


def test_canary_uses_positive_grouped_locations_and_exact_sequence():
    import hashlib
    import stage_cooccurring_canary as canary

    proteins, rows, traits = fixture()
    seq = 'ACDEFGHIKLMN'
    proteins['UniProtKB:P00001']['sequence_sha256'] = hashlib.sha256(seq.encode()).hexdigest()
    index = rank.build_index(proteins, rows, traits)
    grouped = {'_meta': {'release': '110.0'}, 'proteins': {
        'P00001': {'Pfam:PF2': [[[2, 4], [9, 11]]]}}}
    residue = {'proteins': {'P00001': {'seq': seq}}}
    result = canary.propose(index, traits, grouped, residue, count=1)
    assert result[0]['has_candidate_multi_interval']
    candidate = result[0]['candidates'][0]
    assert candidate['intervals'] == [{'start': 2, 'end': 4}, {'start': 9, 'end': 11}]
    assert candidate['qualification_status'] == 'CANDIDATE_PROTEIN'
    assert candidate['reasons']
    assert 'source_evidence_id' not in candidate
    residue['proteins']['P00001']['seq'] = 'C' + seq[1:]
    with pytest.raises(ValueError, match='only 0'):
        canary.propose(index, traits, grouped, residue, count=1)


def test_uncovered_localizable_traits_without_candidates_are_last_tier():
    result = rank.build_index(*fixture())
    assert result['track_b'] == [{'trait_id': 'Pfam:PF2', 'trait_axis': 'SEQUENCE',
        'trait_category': 'SEQ_DOMAIN', 'readiness_tier': 3,
        'localizability_basis': 'category_policy', 'hub_overlap': 0, 'candidates': []}]


def test_hub_scores_require_exact_sequence_checksum():
    _, rows, _ = fixture()
    rows[0].pop('sequence_sha256')
    assert rank.hub_scores([rows[0]]) == {}
