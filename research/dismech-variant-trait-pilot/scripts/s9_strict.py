import json,collections,glob
import numpy as np
from scipy.stats import mannwhitneyu, fisher_exact
R=json.load(open('merged.json')); V=[x for x in R['variants'] if x['wt_ok']]
dm=json.load(open('dismech_genes.json')); st=json.load(open('stats.json')); thr=st['buried_threshold_nc10']
COLL={'LOSS_OF_FUNCTION':'LOF','PARTIAL_LOSS_OF_FUNCTION':'LOF','GAIN_OF_FUNCTION':'GOF','HYPERMORPHIC':'GOF','NEOMORPHIC':'GOF','DOMINANT_NEGATIVE':'DN'}
strict={}
for h,v in dm.items():
    if not v['fic']: continue
    dis_fic={s for s,_,c in v['fic_src'] if c in COLL}; cl={COLL[c] for _,_,c in v['fic_src'] if c in COLL}
    if len(cl)==1 and dis_fic==set(v['diseases']): strict[h]=cl.pop()
def bur(x): return None if x['nc10'] is None or (x['plddt'] or 0)<70 else x['nc10']>=thr
out={}
KEY=['buried','STRUCT_BINDING_SITE','MIXED_TRANSMEMBRANE','SEQ_DISORDER','STRUCT_DISULFIDE','STRUCT_METAL_SITE']
gw={}
for gc in ('LOF','GOF','DN'):
    xs=[x for x in V if x['cls']=='PLP' and strict.get(x['hgnc'])==gc]
    bl=[x for x in V if x['cls']=='BLB' and strict.get(x['hgnc'])==gc]
    genes=collections.defaultdict(list)
    for x in xs: genes[x['sym']].append(x)
    row={'genes_strict':sum(1 for c in strict.values() if c==gc),'genes_with_PLP':len(genes),'n_PLP':len(xs),'top_genes':collections.Counter(x['sym'] for x in xs).most_common(8)}
    for L in KEY:
        vals=[]
        for g,gx in genes.items():
            if len(gx)<3: continue
            if L=='buried':
                b=[y for y in map(bur,gx) if y is not None]
                if len(b)>=3: vals.append(sum(b)/len(b))
            else: vals.append(sum(L in x['labels'] for x in gx)/len(gx))
        gw[(gc,L)]=vals
        row[L]=(round(float(np.mean(vals)),3) if vals else None,len(vals))
    b=[y for y in map(bur,xs) if y is not None]; row['buried_variant_level']=round(sum(b)/len(b),3) if b else None
    b=[y for y in map(bur,bl) if y is not None]; row['BLB_buried_variant_level']=round(sum(b)/len(b),3) if b else None
    out[gc]=row
tests={}
for L in KEY:
    for g2 in ('GOF','DN'):
        a,b=gw[('LOF',L)],gw[(g2,L)]
        if len(a)>=5 and len(b)>=5: tests[f'{L} LOF vs {g2}']=float(mannwhitneyu(a,b).pvalue)
out['tests']=tests
json.dump(out,open('stats_strict.json','w'),indent=1)
print(json.dumps(out,indent=1))
