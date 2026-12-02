import json,collections,math,re,glob,os
import numpy as np
from scipy.stats import fisher_exact, mannwhitneyu, norm
R=json.load(open('merged.json')); V=[x for x in R['variants'] if x['wt_ok']]; G=R['genes']
out={}
# burial threshold: top tertile of nc10 over confident AF residues of analysed genes
allnc=[]
for f in glob.glob('af/*.json'):
    a=json.load(open(f))
    if a.get('seq_match'): allnc+= [n for n,p in zip(a['nc10'],a['plddt']) if p>=70]
thr=float(np.percentile(allnc,66.7)); out['buried_threshold_nc10']=thr; out['n_af_residues']=len(allnc)
def buried(x): return None if x['nc10'] is None or (x['plddt'] or 0)<70 else x['nc10']>=thr
def mh(strata):
    num=den=0; P=Q=PR=0; Rs=Ss=0
    for a,b,c,d in strata:
        n=a+b+c+d
        if n==0: continue
        r=a*d/n; s=b*c/n; num+=r; den+=s
        p=(a+d)/n; q=(b+c)/n
        PR+=p*r; P+= (p*s+q*r); Q+=q*s
    if num==0 or den==0: return None
    OR=num/den; var=PR/(2*num**2)+P/(2*num*den)+Q/(2*den**2); se=math.sqrt(var)
    return OR, OR*math.exp(-1.96*se), OR*math.exp(1.96*se), 2*(1-norm.cdf(abs(math.log(OR))/se))
labs=collections.Counter(l for x in V for l in x['labels'])
bygene=collections.defaultdict(list)
for x in V: bygene[x['acc']].append(x)
both=[a for a,xs in bygene.items() if {'PLP','BLB'}<={x['cls'] for x in xs}]
out['n']={'genes_with_variants':len(bygene),'genes_with_PLP_and_BLB':len(both),'PLP':sum(x['cls']=='PLP' for x in V),'BLB':sum(x['cls']=='BLB' for x in V),
          'wt_mismatch_dropped':len(R['variants'])-len(V)}
enr=[]
for L,_ in labs.most_common():
    a=sum(1 for x in V if x['cls']=='PLP' and L in x['labels']); b=sum(1 for x in V if x['cls']=='PLP')-a
    c=sum(1 for x in V if x['cls']=='BLB' and L in x['labels']); d=sum(1 for x in V if x['cls']=='BLB')-c
    if a+c<20: continue
    orr,p=fisher_exact([[a,b],[c,d]])
    st=[]
    for g in both:
        xs=bygene[g]; A=sum(1 for x in xs if x['cls']=='PLP' and L in x['labels']); B=sum(1 for x in xs if x['cls']=='PLP')-A
        C=sum(1 for x in xs if x['cls']=='BLB' and L in x['labels']); D=sum(1 for x in xs if x['cls']=='BLB')-C
        st.append((A,B,C,D))
    m=mh(st)
    resfrac=sum(G[g]['label_res'].get(L,0) for g in bygene)/sum(G[g]['L'] for g in bygene)
    enr.append({'label':L,'PLP_in':a,'PLP_frac':a/(a+b),'BLB_in':c,'BLB_frac':c/(c+d),'residue_frac':resfrac,'pooled_OR':orr,'pooled_p':p,
                'MH_OR':m and m[0],'MH_lo':m and m[1],'MH_hi':m and m[2],'MH_p':m and m[3]})
out['enrichment']=enr
# burial PLP vs BLB
for c in ('PLP','BLB'):
    bs=[buried(x) for x in V if x['cls']==c]; bs=[b for b in bs if b is not None]
    out.setdefault('burial',{})[c]={'n':len(bs),'buried_frac':sum(bs)/len(bs) if bs else None}
# B: gene mechanism class
KEY=['STRUCT_ACTIVE_SITE','STRUCT_METAL_SITE','STRUCT_BINDING_SITE','STRUCT_DISULFIDE','MIXED_TRANSMEMBRANE','MIXED_COILED_COIL','UNP_NUCLEIC_ACID_BINDING_REGION','SEQ_DISORDER','NO_SITE_ANNOTATION','PTMQ:SEQ_DOMAIN','PTMQ:SEQ_FAMILY','PTMQ:SEQ_MOTIF']
mc={}
for gc in ('LOF','GOF','DN'):
    xs=[x for x in V if x['cls']=='PLP' and x['gclass']==gc]
    genes=collections.defaultdict(list)
    for x in xs: genes[x['acc']].append(x)
    row={'n_var':len(xs),'n_genes':len(genes)}
    for L in KEY: row[L]=sum(L in x['labels'] for x in xs)/len(xs) if xs else None
    bs=[buried(x) for x in xs]; bs=[b for b in bs if b is not None]
    row['buried']=sum(bs)/len(bs) if bs else None; row['buried_n']=len(bs)
    # gene-weighted (genes with >=3 PLP)
    gw={}
    for L in KEY+['buried']:
        vals=[]
        for g,gx in genes.items():
            if len(gx)<3: continue
            if L=='buried':
                b=[buried(x) for x in gx]; b=[y for y in b if y is not None]
                if b: vals.append(sum(b)/len(b))
            else: vals.append(sum(L in x['labels'] for x in gx)/len(gx))
        gw[L]=(float(np.mean(vals)) if vals else None,len(vals),vals)
    row['gene_weighted']={k:v[:2] for k,v in gw.items()}; row['_gw']=gw
    mc[gc]=row
tests={}
for L in KEY+['buried']:
    for g2 in ('GOF','DN'):
        a=mc['LOF']['_gw'][L][2]; b=mc[g2]['_gw'][L][2]
        if len(a)>=5 and len(b)>=5: tests[f'{L}: LOF vs {g2} (gene-level MWU)']=mannwhitneyu(a,b).pvalue
for gc in mc: mc[gc].pop('_gw')
out['mechanism_class']=mc; out['mechanism_tests']=tests
# C: PDB
pdb={}
for c in ('PLP','BLB'):
    xs=[x for x in V if x['cls']==c]
    pdb[c]={'n':len(xs),'exact_any':sum(1 for x in xs if x['pdb_exact']),'exact_natural_variant_label':sum(1 for x in xs if any(k=='variant' for _,k in x['pdb_exact'])),
            'exact_engineered_label':sum(1 for x in xs if any(k=='engineered mutation' for _,k in x['pdb_exact'])),'any_pdb_mutant_at_position':sum(1 for x in xs if x['pdb_pos'])}
out['pdb_variant_match']=pdb
# active site residues vs others: engineered PDB mutants (genes with >=1 engineered site)
a_in=a_tot=o_in=o_tot=0; ga=0
for g in G.values():
    if not g['pdb_eng_res'] or not g['act_res']: continue
    ga+=1; eng=set(g['pdb_eng_res']); act=set(g['act_res'])
    a_tot+=len(act); a_in+=len(act&eng); o_tot+=g['L']-len(act); o_in+=len(eng-act)
out['active_site_pdb_engineered']={'genes':ga,'active_res':a_tot,'active_res_with_engineered_pdb_mutant':a_in,'other_res':o_tot,'other_res_with_engineered_pdb_mutant':o_in,
    'OR_p':fisher_exact([[a_in,a_tot-a_in],[o_in,o_tot-o_in]]) if a_tot else None}
# D: UniProt mutagenesis
LOSS=re.compile(r'\b(abolish|loss of|lost|no detectable|inactive|inactivat|eliminat|abrogat|complete(ly)? (loss|block))',re.I)
RED=re.compile(r'\b(reduc|decreas|impair|diminish|lower|weaken|partial)',re.I)
NOEFF=re.compile(r'\b(no effect|does not affect|not affect|no change|unaffected|normal|similar to wild|wild-type level)',re.I)
mg=collections.defaultdict(lambda:collections.Counter())
for g in G.values():
    for s,e,alt,d,labs_ in g['mutagenesis']:
        if e!=s: continue
        k='loss' if LOSS.search(d) else 'reduced' if RED.search(d) else 'no_effect' if NOEFF.search(d) else 'other'
        for L in labs_:
            if L in KEY: mg[L][k]+=1
out['mutagenesis']={L:dict(c) for L,c in mg.items()}
json.dump(out,open('stats.json','w'),indent=1,default=str)
print(json.dumps({k:out[k] for k in ('n','burial','pdb_variant_match','active_site_pdb_engineered','buried_threshold_nc10')},indent=1,default=str))
for e in enr: print(f"{e['label'][:34]:34s} PLP {e['PLP_in']:5d} {e['PLP_frac']:.3f} BLB {e['BLB_in']:5d} {e['BLB_frac']:.3f} res {e['residue_frac']:.3f} MH {e['MH_OR'] or 0:.2f} [{e['MH_lo'] or 0:.2f},{e['MH_hi'] or 0:.2f}] p={e['MH_p']}")
for gc,r in mc.items(): print(gc,{k:(round(v,3) if isinstance(v,float) else v) for k,v in r.items() if k!='gene_weighted'}); print('  gw',{k:(round(v[0],3) if v[0] is not None else None,v[1]) for k,v in r['gene_weighted'].items()})
for k,p in tests.items(): print(f'{p:.2e} {k}')
print(json.dumps(out['mutagenesis'],indent=0))
