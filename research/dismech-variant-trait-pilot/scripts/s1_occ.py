import json,glob,collections,sys
PTM='/home/user/proteintraitsmech'
human={}
for l in open(f'{PTM}/data/grounding/protein_registry.jsonl'):
    r=json.loads(l)
    if r.get('taxon_id')=='NCBITaxon:9606': human[r['protein_id']]=r
occ=collections.defaultdict(list)
for f in sorted(glob.glob(f'{PTM}/data/grounding/occurrence_evidence.jsonl.d/*.jsonl')):
    for l in open(f):
        r=json.loads(l)
        if r['protein_id'] in human:
            occ[r['protein_id']].append({k:r.get(k) for k in ('trait_id','scope','intervals','mapping_method','evidence_source','coordinate_frame')})
print('human registry',len(human),'human w/ occ',len(occ),'occ',sum(map(len,occ.values())))
loc=sum(1 for v in occ.values() for o in v if o['scope']=='LOCALIZED')
print('localized occ',loc, collections.Counter(o['mapping_method'] for v in occ.values() for o in v).most_common())
json.dump({'human':{k:{'label':v['protein_label'],'len':v['sequence_length'],'seq':v['sequence']} for k,v in human.items()},'occ':occ},open('ptm_human.json','w'))
