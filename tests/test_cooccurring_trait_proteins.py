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


def _proposal_inputs(traits, protein_id='UniProtKB:P00001', groups=None):
    import hashlib

    sequence = 'ACDEFGHIKLMN'
    reference = {
        'protein_id': protein_id, 'sequence': sequence, 'sequence_length': len(sequence),
        'sequence_sha256': hashlib.sha256(sequence.encode()).hexdigest(),
        'taxon_id': 'NCBITaxon:83333', 'taxon_label': 'E. coli', 'reviewed': True,
    }
    index = rank.build_index({protein_id: reference}, [], traits)
    accession = protein_id.split(':')[1]
    grouped = {'_meta': {'release': '110.0'}, 'proteins': {accession: {
        tid: groups if groups is not None else [[[2, 4], [9, 11]]]
        for tid in traits}}}
    residue = {'proteins': {accession: {'seq': sequence}}}
    return index, traits, grouped, residue


def _native_candidate_codes(candidate, meta):
    """Validate synthetic evidence in memory only; never qualify a real proposal."""
    # Proposal ledgers use empty lists for unasserted coordinates; native
    # occurrences omit those optional fields.
    occurrence = {k: v for k, v in candidate.items()
                  if k in rank.validator.OCCURRENCE_EVIDENCE_FIELDS and v != []}
    occurrence['qualification_status'] = 'QUALIFIED'
    evidence = rank.validator.build_grounding_evidence(
        occurrence, provider_kind='INTERPRO', provider_source='InterPro',
        provider_release=candidate['source_release'], provider_entry_sha256='a' * 64,
    )
    occurrence['source_evidence_id'] = evidence['evidence_id']
    return {finding.code for finding in rank.validator._validate_occurrence(
        occurrence, record={'identifier': candidate['trait_id'], **meta},
        example={'protein_id': candidate['protein_id']},
        reference={'sequence': 'ACDEFGHIKLMN', 'sequence_sha256': candidate['sequence_sha256']},
        evidence_registry={evidence['evidence_id']: evidence}, hierarchy_index={},
        file='<synthetic-canary>', example_index=0, occurrence_index=0,
    )}


@pytest.mark.parametrize('spelling', [
    '{}', '"{}"', "'{}'", '{} # note', '>-\n  {}', '|-\n  {}', '\n  {}', '"\\\n  {}"',
])
@pytest.mark.parametrize('axis,category,localizable', [
    ('FUNCTION', 'FUNC_PROTEIN_FAMILY', False),
    ('SEQUENCE', 'SEQ_FAMILY', False),
    ('SEQUENCE', 'SEQ_DOMAIN', True),
])
def test_catalog_yaml_scalar_equivalence_and_native_scope(tmp_path, spelling, axis, category, localizable):
    import stage_cooccurring_canary as canary

    tid = 'Pfam:PF00001'
    folder = tmp_path / 'data/traits'
    folder.mkdir(parents=True)
    (folder / 'target.yaml').write_text('\n'.join(
        f'{key}: {spelling.format(value)}' for key, value in
        [('identifier', tid), ('trait_axis', axis), ('trait_category', category)]
    ) + '\n')
    (folder / 'control.yaml').write_text(
        'identifier: Pfam:PF00002\ntrait_axis: SEQUENCE\ntrait_category: SEQ_DOMAIN\n')
    traits = rank.catalog(tmp_path)
    assert traits[tid] == {'trait_axis': axis, 'trait_category': category,
                           'record_path': 'data/traits/target.yaml'}
    inputs = _proposal_inputs(traits)
    queue_ids = {r['trait_id'] for r in inputs[0]['track_b']}
    assert (tid in queue_ids) is localizable
    candidates = canary.propose(*inputs, count=1)[0]['candidates']
    assert (tid in {r['trait_id'] for r in candidates}) is localizable
    for candidate in candidates:
        assert _native_candidate_codes(candidate, traits[candidate['trait_id']]) == set()
    # Prove the oracle detects the forbidden function scope on the same coordinates.
    if axis == 'FUNCTION':
        forbidden = {**candidates[0], 'trait_id': tid, 'source_trait_id': tid}
        assert 'localized_scope_not_permitted' in _native_candidate_codes(forbidden, traits[tid])


@pytest.mark.parametrize('protein_id,frame', [
    ('UniProtKB:P00001', 'UNIPROT_CANONICAL'),
    ('UniProtKB:P00001-2', 'UNIPROT_ISOFORM'),
])
def test_canary_exact_accession_frame_matches_native_validator(protein_id, frame):
    import stage_cooccurring_canary as canary

    traits = {'Pfam:PF00001': {'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}}
    candidate = canary.propose(*_proposal_inputs(traits, protein_id), count=1)[0]['candidates'][0]
    assert candidate['coordinate_frame'] == frame
    assert candidate['protein_id'] == protein_id
    assert candidate['intervals'] == [{'start': 2, 'end': 4}, {'start': 9, 'end': 11}]
    assert _native_candidate_codes(candidate, traits[candidate['trait_id']]) == set()
    opposite = 'UNIPROT_ISOFORM' if frame == 'UNIPROT_CANONICAL' else 'UNIPROT_CANONICAL'
    assert 'coordinate_frame_mismatch' in _native_candidate_codes(
        {**candidate, 'coordinate_frame': opposite}, traits[candidate['trait_id']])


def test_canary_reversed_interval_rejected_at_proposal_boundary():
    import stage_cooccurring_canary as canary

    traits = {'Pfam:PF00001': {'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}}
    inputs = _proposal_inputs(traits, groups=[[[8, 3]]])
    with pytest.raises(ValueError, match='only 0'):
        canary.propose(*inputs, count=1)
    # A bad location must not suppress a separate valid discontinuous location.
    mixed = _proposal_inputs(traits, groups=[[[8, 3]], [[2, 4], [9, 11]]])
    candidates = canary.propose(*mixed, count=1)[0]['candidates']
    assert len(candidates) == 1
    assert candidates[0]['intervals'] == [{'start': 2, 'end': 4}, {'start': 9, 'end': 11}]
    assert _native_candidate_codes(candidates[0], traits['Pfam:PF00001']) == set()
    reversed_candidate = {**candidates[0], 'intervals': [{'start': 8, 'end': 3}]}
    assert 'reversed_interval' in _native_candidate_codes(reversed_candidate, traits['Pfam:PF00001'])


def test_catalog_multiline_prose_cannot_override_root_metadata(tmp_path):
    import stage_cooccurring_canary as canary
    from validate_strict import validate_one

    folder = tmp_path / 'data/traits'
    folder.mkdir(parents=True)
    path = folder / 'function.yaml'
    path.write_text(
        'identifier: PANTHER:PTHR12345\nlabel: Example function family\n'
        'trait_axis: FUNCTION\ntrait_category: FUNC_PROTEIN_FAMILY\n'
        'definition: "A multiline definition\ntrait_axis: SEQUENCE\n'
        'trait_category: SEQ_DOMAIN\nidentifier: Pfam:PF99999\ncontinued here"\n')
    assert validate_one(path) == []
    (folder / 'domain.yaml').write_text(
        '  identifier: Pfam:PF00002\n  trait_axis: SEQUENCE\n  trait_category: SEQ_DOMAIN\n')
    traits = rank.catalog(tmp_path)
    assert set(traits) == {'PANTHER:PTHR12345', 'Pfam:PF00002'}
    assert traits['PANTHER:PTHR12345'] == {
        'trait_axis': 'FUNCTION', 'trait_category': 'FUNC_PROTEIN_FAMILY',
        'record_path': 'data/traits/function.yaml'}
    inputs = _proposal_inputs(traits)
    assert {r['trait_id'] for r in inputs[0]['track_b']} == {'Pfam:PF00002'}
    candidates = canary.propose(*inputs, count=1)[0]['candidates']
    assert {r['trait_id'] for r in candidates} == {'Pfam:PF00002'}
    for candidate in candidates:
        assert _native_candidate_codes(candidate, traits[candidate['trait_id']]) == set()


@pytest.mark.parametrize('document', [
    'identifier: Pfam:PF00001\ntrait_axis: SEQUENCE\ntrait_category: SEQ_DOMAIN\ndefinition: [broken\n',
    'identifier: Pfam:PF00001\ntrait_axis: SEQUENCE\ntrait_category: SEQ_DOMAIN\n---\nother: document\n',
    '- item\n', 'null\n', 'a scalar\n', '',
    'metadata:\n  identifier: Pfam:PF00001\n  trait_axis: SEQUENCE\n  trait_category: SEQ_DOMAIN\n',
])
def test_catalog_rejects_malformed_or_nonmapping_documents(tmp_path, document):
    folder = tmp_path / 'data/traits'
    folder.mkdir(parents=True)
    path = folder / 'invalid.yaml'
    path.write_text(document)
    with pytest.raises(ValueError, match='invalid.yaml'):
        rank.catalog(tmp_path)


@pytest.mark.parametrize('key', ['identifier', 'trait_axis', 'trait_category'])
@pytest.mark.parametrize('value', [None, '', '  ', 1, True, [], {}])
def test_catalog_rejects_invalid_root_metadata(tmp_path, key, value):
    folder = tmp_path / 'data/traits'
    folder.mkdir(parents=True)
    record = {'identifier': 'Pfam:PF00001', 'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}
    record[key] = value
    (folder / 'invalid.yaml').write_text(rank.yaml.safe_dump(record))
    with pytest.raises(ValueError, match=key):
        rank.catalog(tmp_path)


def test_catalog_safe_loader_fallback(tmp_path, monkeypatch):
    folder = tmp_path / 'data/traits'
    folder.mkdir(parents=True)
    (folder / 'domain.yaml').write_text(
        'identifier: Pfam:PF00001\ntrait_axis: >-\n  SEQUENCE\ntrait_category: |-\n  SEQ_DOMAIN\n')
    monkeypatch.delattr(rank.yaml, 'CSafeLoader', raising=False)
    assert rank.catalog(tmp_path)['Pfam:PF00001']['trait_category'] == 'SEQ_DOMAIN'


@pytest.mark.parametrize('bad_intervals', [[[2, 5], [4, 8]], [[2, 5], [5, 8]]])
def test_canary_rejects_overlapping_or_shared_endpoint_locations(bad_intervals):
    import stage_cooccurring_canary as canary

    traits = {'Pfam:PF00001': {'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}}
    with pytest.raises(ValueError, match='only 0'):
        canary.propose(*_proposal_inputs(traits, groups=[bad_intervals]), count=1)
    valid = [[2, 5], [6, 8]]
    candidates = canary.propose(
        *_proposal_inputs(traits, groups=[bad_intervals, valid]), count=1)[0]['candidates']
    assert len(candidates) == 1
    assert candidates[0]['intervals'] == [{'start': 2, 'end': 5}, {'start': 6, 'end': 8}]
    assert _native_candidate_codes(candidates[0], traits['Pfam:PF00001']) == set()
    # Confirm the native oracle detects both defects if allowed through.
    invalid = {**candidates[0], 'intervals': [{'start': a, 'end': b} for a, b in bad_intervals]}
    assert {'invalid_evidence_interval_order', 'overlapping_or_unsorted_intervals'} <= (
        _native_candidate_codes(invalid, traits['Pfam:PF00001']))


@pytest.mark.parametrize('intervals', [
    [[2, 5], [6, 8]], [[2, 5], [9, 11]], [[6, 8], [2, 5]], [[1, 1], [12, 12]],
])
def test_canary_strictly_separated_intervals_match_native(intervals):
    import stage_cooccurring_canary as canary

    traits = {'Pfam:PF00001': {'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}}
    candidate = canary.propose(*_proposal_inputs(traits, groups=[intervals]), count=1)[0]['candidates'][0]
    assert candidate['intervals'] == [{'start': a, 'end': b} for a, b in sorted(intervals)]
    assert _native_candidate_codes(candidate, traits['Pfam:PF00001']) == set()


@pytest.mark.parametrize('interval', [[True, 4], [2, False], [2.0, 4], [2, '4'], [0, 4], [2, 13]])
def test_canary_rejects_noninteger_or_out_of_bounds_intervals(interval):
    import stage_cooccurring_canary as canary

    traits = {'Pfam:PF00001': {'trait_axis': 'SEQUENCE', 'trait_category': 'SEQ_DOMAIN'}}
    with pytest.raises(ValueError, match='only 0'):
        canary.propose(*_proposal_inputs(traits, groups=[[interval]]), count=1)
