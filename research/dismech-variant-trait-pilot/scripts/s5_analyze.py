import json,glob,os,re,sys,collections,math
import numpy as np
from scipy.stats import fisher_exact, mannwhitneyu
sys.path.insert(0,'/home/user/proteintraitsmech/scripts'); import fetch_residue_frame as FRF
dm=json.load(open('dismech_genes.json')); h2u=json.load(open('h2u.json'))
ptm=json.load(open('ptm_human.json')); ptmt=json.load(open('ptm_traits.json'))
acc2h={}
for h,v in dm.items():
    if v['fic'] and h in h2u and h2u[h]['uniprot']: acc2h.setdefault(h2u[h]['uniprot'][0].split(':')[1],h)
COLL={'LOSS_OF_FUNCTION':'LOF','PARTIAL_LOSS_OF_FUNCTION':'LOF','GAIN_OF_FUNCTION':'GOF','HYPERMORPHIC':'GOF','NEOMORPHIC':'GOF','DOMINANT_NEGATIVE':'DN'}
def gene_class(h):
    c={COLL[k] for k in dm[h]['fic'] if k in COLL}
    return c.pop() if len(c)==1 else ('MIXED' if c else None)
SITE_TYPES={'STRUCT_ACTIVE_SITE','STRUCT_METAL_SITE','STRUCT_BINDING_SITE','STRUCT_DISULFIDE'}
def labels(a,L):
    u=json.load(open(f'unp/{a}.json')); lab=[set() for _ in range(L+1)]
    def add(s,e,c):
        for p in range(max(1,s),min(L,e)+1): lab[p].add(c)
    for s,e,c in FRF.entry_intervals(u):
        if c in ('STRUCT_DISULFIDE','SEQ_CROSSLINK_SITE'): add(s,s,c); add(e,e,c)   # endpoints, not span
        else: add(s,e,c)
    mut=[]
    for f in u.get('features') or []:
        t=f.get('type'); loc=f.get('location') or {}
        s=(loc.get('start') or {}).get('value'); e=(loc.get('end') or {}).get('value')
        if s is None or e is None: continue
        if t in ('Transmembrane','Intramembrane'): add(s,e,'MIXED_TRANSMEMBRANE')
        elif t=='Coiled coil': add(s,e,'MIXED_COILED_COIL')
        elif t=='Domain': add(s,e,'STRUCT_DOMAIN(UniProt)')
        elif t in ('Zinc finger','DNA binding'): add(s,e,'UNP_NUCLEIC_ACID_BINDING_REGION')
        elif t=='Region' and (f.get('description') or '').startswith('Disordered'): add(s,e,'SEQ_DISORDER')
        elif t=='Mutagenesis': mut.append((s,e,(f.get('alternativeSequence') or {}).get('alternativeSequences'),f.get('description') or ''))
    for o in ptm['occ'].get('UniProtKB:'+a,[]):
        if o['scope']=='LOCALIZED' and o.get('coordinate_frame')=='UNIPROT_CANONICAL':
            cat=(ptmt.get(o['trait_id']) or {}).get('category')
            for iv in o['intervals']: add(iv['start'],iv['end'],'PTMQ:'+str(cat))
    for p in range(1,L+1):
        if not (lab[p]&SITE_TYPES): lab[p].add('NO_SITE_ANNOTATION')
    return lab,mut,u
def cls(cs):
    s=set(cs)
    if s and s<={'P','LP'}: return 'PLP'
    if s and s<={'B','LB'}: return 'BLB'
    return None
R={'genes':{},'variants':[]}
for a,h in sorted(acc2h.items()):
    if not os.path.exists(f'var/{a}.json'): continue
    v=json.load(open(f'var/{a}.json')); L=len(v['seq'] or '')
    if not L: continue
    lab,mut,u=labels(a,L)
    useq=u['sequence']['value']
    af=json.load(open(f'af/{a}.json')) if os.path.exists(f'af/{a}.json') else None
    afm={}
    if af and af['seq_match']: afm={p:(pl,nc) for p,pl,nc in zip(af['pos'],af['plddt'],af['nc10'])}
    pdb=json.load(open(f'pdb/{a}.json')) if os.path.exists(f'pdb/{a}.json') else {'sites':[],'n_entities':0}
    pdbpos=collections.defaultdict(list)
    for s in pdb['sites']: pdbpos[s['upos']].append(s)
    seen=set()
    for m in v['missense']:
        c=cls(m['cs'])
        if not c or m['pos']>L: continue
        k=(m['pos'],m['mt'],c)
        if k in seen: continue
        seen.add(k)
        ps=pdbpos.get(m['pos'],[])
        R['variants'].append({'acc':a,'hgnc':h,'sym':h2u[h]['symbol'],'gclass':gene_class(h),'pos':m['pos'],'wt':m['wt'],'mt':m['mt'],'cls':c,
            'labels':sorted(lab[m['pos']]),'plddt':afm.get(m['pos'],(None,None))[0],'nc10':afm.get(m['pos'],(None,None))[1],
            'pdb_exact':sorted({(s['entity'],s['kind']) for s in ps if s['mt']==m['mt']}),'pdb_pos':len({s['entity'] for s in ps}),'wt_ok':useq[m['pos']-1]==m['wt'] if m['pos']<=len(useq) else False})
    # residue-level baseline counts
    cnt=collections.Counter(l for p in range(1,L+1) for l in lab[p])
    site_res={p for p in range(1,L+1) if lab[p]&SITE_TYPES}
    R['genes'][a]={'hgnc':h,'sym':h2u[h]['symbol'],'L':L,'gclass':gene_class(h),'fic':dm[h]['fic'],'label_res':dict(cnt),
        'af':bool(afm),'pdb_entities':pdb['n_entities'],
        'act_res':[p for p in range(1,L+1) if 'STRUCT_ACTIVE_SITE' in lab[p]],
        'pdb_mut_res':sorted(pdbpos), 'pdb_eng_res':sorted({p for p,ss in pdbpos.items() if any(s['kind']=='engineered mutation' for s in ss)}),
        'mutagenesis':[[s,e,alt,d,sorted(set().union(*[lab[p] for p in range(s,min(e,L)+1)])) if s<=L else []] for s,e,alt,d in mut]}
json.dump(R,open('merged.json','w'))
print('genes',len(R['genes']),'variants',len(R['variants']),collections.Counter(x['cls'] for x in R['variants']))
print('wt mismatch',sum(1 for x in R['variants'] if not x['wt_ok']))
