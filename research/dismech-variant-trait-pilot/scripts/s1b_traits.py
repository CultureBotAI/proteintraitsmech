import json,glob,re
PTM='/home/user/proteintraitsmech'
ptm=json.load(open('ptm_human.json'))
need={o['trait_id'] for v in ptm['occ'].values() for o in v}
t2p={}
for f in glob.glob(f'{PTM}/data/grounding/qualified_record_bindings.jsonl.d/*.jsonl'):
    for l in open(f):
        r=json.loads(l); tid=r.get('content_gate_projection',{}).get('record_identifier')
        if tid in need: t2p[tid]=r['record_path']
out={}
for t,p in t2p.items():
    txt=open(f'{PTM}/{p}').read(4000)
    g=lambda k:(re.search(rf'^{k}:\s*"?(.*?)"?\s*$',txt,re.M) or [None,None])[1]
    out[t]={'path':p,'label':g('label'),'axis':g('trait_axis'),'category':g('trait_category')}
json.dump(out,open('ptm_traits.json','w'),indent=0)
print(len(need),len(out))
import collections;print(collections.Counter(v['category'] for v in out.values()).most_common())
