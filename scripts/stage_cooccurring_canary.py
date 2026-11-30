#!/usr/bin/env python3
"""Propose ten reviewed prokaryotic hubs from existing, positive cached locations.

Stdout is a proposal, never a resolver/promoter input. Incomplete cache coverage
cannot prove absence. Native source-content review and release-pinned fetch are
required before any of these candidate observations can become qualified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from audit_uniprot_grounding import _normal_interpro_location_groups
from rank_cooccurring_trait_proteins import ROOT, canonical, catalog, digest
from validate_uniprot_grounding import UNIPROT_RE


def propose(index, traits, grouped, residue, count=10):
    proposals = []
    for hub in index['track_a']:
        if hub['taxon_domain'] not in {'bacteria', 'archaea'} or not hub['reviewed']:
            continue
        pid = hub['protein_id']
        accession_match = UNIPROT_RE.fullmatch(pid)
        if accession_match is None:
            continue
        accession = pid.split(':', 1)[1]
        coordinate_frame = 'UNIPROT_ISOFORM' if accession_match.group(2) else 'UNIPROT_CANONICAL'
        sequence = residue.get('proteins', {}).get(accession, {}).get('seq', '')
        if hashlib.sha256(sequence.encode()).hexdigest() != hub['sequence_sha256']:
            continue
        installed = {r['trait_id'] for r in hub['localized_occurrences']}
        candidates = []
        for tid, locations in sorted(grouped.get('proteins', {}).get(accession, {}).items()):
            if tid not in traits or tid in installed:
                continue
            meta = traits[tid]
            # Mirror the current InterPro discovery route's scope boundary. A
            # function or family match does not establish a localized occurrence.
            if meta['trait_axis'] in {'FUNCTION', 'EVOLUTION'} or meta['trait_category'] in {
                'SEQ_FAMILY', 'SEQ_HOMOLOGOUS_SUPERFAMILY',
            }:
                continue
            normalized = _normal_interpro_location_groups(locations, accession, tid)
            if normalized is None:
                continue
            for location in normalized:
                intervals = location.intervals
                if any(not isinstance(start, int) or isinstance(start, bool)
                       or not isinstance(end, int) or isinstance(end, bool)
                       or not 1 <= start <= end <= len(sequence)
                       for start, end in intervals):
                    continue
                # Inclusive intervals must be strictly separated after sorting.
                if any(previous[1] >= following[0]
                       for previous, following in zip(intervals, intervals[1:])):
                    continue
                row = {**meta, 'trait_id': tid, 'source_trait_id': tid, 'protein_id': pid,
                       'taxon_id': hub['taxon_id'], 'taxon_label': hub['taxon_label'],
                       'sequence_sha256': hub['sequence_sha256'], 'reviewed': True,
                       'qualification_status': 'CANDIDATE_PROTEIN', 'scope': 'LOCALIZED',
                       'coordinate_frame': coordinate_frame,
                       'intervals': [{'start': a, 'end': b} for a, b in location.intervals],
                       'residue_positions': [], 'mapping_method': 'INTERPRO_MATCH',
                       'interpro_location_id': location.interpro_location_id,
                       'source_release': grouped['_meta']['release'],
                       'evidence_source': 'InterPro', 'source_namespace': tid.split(':')[0],
                       'candidate_status': 'LOCATION_SOURCED',
                       'reasons': ['PHASE1_PROPOSAL_ONLY', 'SOURCE_CONTENT_REVIEW_REQUIRED',
                                   'RELEASE_PINNED_FETCH_AND_RESOLUTION_REQUIRED',
                                   'CACHE_COMPLETENESS_NOT_CERTIFIED']}
                row['candidate_id'] = 'proposal-' + hashlib.sha256(canonical(row).encode()).hexdigest()
                candidates.append(row)
        if not candidates:
            continue
        proposals.append({**{k: hub[k] for k in ('protein_id', 'sequence_sha256', 'taxon_id',
                                                'taxon_label', 'n_localized_traits', 'diversity_score')},
                          'current_localized_occurrences': hub['localized_occurrences'],
                          'candidate_new_localized_traits': sorted({r['trait_id'] for r in candidates}),
                          'has_candidate_multi_interval': any(len(r['intervals']) > 1 for r in candidates),
                          'has_candidate_residue_positions': False,
                          'residue_set_potential': 'NOT_ASSESSED: InterPro grouped cache supplies intervals only',
                          'candidates': sorted(candidates, key=lambda r: (r['trait_id'], r['candidate_id']))})
        if len(proposals) == count:
            break
    if len(proposals) != count:
        raise ValueError(f'only {len(proposals)} sequence-matched prokaryotic hubs have positive candidates')
    return proposals


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=ROOT)
    ap.add_argument('--index', type=Path, required=True)
    ap.add_argument('--grouped-frame', type=Path, required=True)
    ap.add_argument('--residue-frame', type=Path, required=True)
    args = ap.parse_args()
    index = json.loads(args.index.read_text())
    if index['input_pins']['protein_registry_sha256'] != digest(args.root / 'data/grounding/protein_registry.jsonl'):
        raise ValueError('ranking snapshot does not match the current registry')
    result = {'schema_version': 1, 'status': 'PROPOSAL_ONLY',
              'input_pins': {'index_sha256': digest(args.index),
                             'grouped_frame_sha256': digest(args.grouped_frame),
                             'residue_frame_sha256': digest(args.residue_frame)},
              'proteins': propose(index, catalog(args.root), json.loads(args.grouped_frame.read_text()),
                                  json.loads(args.residue_frame.read_text()))}
    print(canonical(result))


if __name__ == '__main__':
    main()
