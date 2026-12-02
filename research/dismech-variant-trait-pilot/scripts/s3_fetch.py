import json,sys,os,time,urllib.request,concurrent.futures as cf
dm=json.load(open('dismech_genes.json')); h2u=json.load(open('h2u.json'))
accs=sorted({h2u[h]['uniprot'][0].split(':')[1] for h,v in dm.items() if v['fic'] and h in h2u and h2u[h]['uniprot']})
print(len(accs),'accessions',flush=True)
os.makedirs('var',exist_ok=True); os.makedirs('unp',exist_ok=True)
def get(url,tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url,timeout=120) as r: return json.load(r)
        except Exception as e:
            if getattr(e,'code',None)==404: return None
            time.sleep(2**i)
    return None
P={'Pathogenic':'P','Likely pathogenic':'LP','Benign':'B','Likely benign':'LB','Variant of uncertain significance':'VUS','Conflicting interpretations of pathogenicity':'CONF'}
def one(a):
    if os.path.exists(f'var/{a}.json') and os.path.exists(f'unp/{a}.json'): return a,'cached'
    v=get(f'https://www.ebi.ac.uk/proteins/api/variation/{a}?format=json')
    u=get(f'https://rest.uniprot.org/uniprotkb/{a}.json?fields=accession,gene_names,sequence,ft_act_site,ft_binding,ft_site,ft_disulfid,ft_signal,ft_transit,ft_propep,ft_mod_res,ft_lipid,ft_carbohyd,ft_crosslnk,ft_compbias,ft_motif,ft_domain,ft_transmem,ft_intramem,ft_coiled,ft_zn_fing,ft_dna_bind,ft_region,ft_mutagen,xref_pdb')
    if v is None or u is None: return a,'fail'
    mis=[]
    for f in v.get('features',[]):
        if f.get('consequenceType')!='missense' or f.get('begin')!=f.get('end'): continue
        cs=set();rv=set()
        for c in f.get('clinicalSignificances') or []:
            if 'ClinVar' in (c.get('sources') or []):
                for t in c['type'].split(','):
                    t=t.strip(); cs.add(P.get(t,t))
                rv.add(c.get('reviewStatus'))
        mis.append({'pos':int(f['begin']),'wt':f.get('wildType'),'mt':f.get('mutatedType'),'cs':sorted(cs),'rv':sorted(x for x in rv if x),
                    'src':f.get('sourceType'),'somatic':f.get('somaticStatus'),'ids':[x['id'] for x in f.get('xrefs',[]) if x.get('name') in('ClinVar','dbSNP','gnomAD')][:4]})
    json.dump({'acc':a,'seq':v.get('sequence'),'seqver':v.get('sequenceVersion'),'missense':mis},open(f'var/{a}.json','w'))
    json.dump(u,open(f'unp/{a}.json','w'))
    return a,'ok'
with cf.ThreadPoolExecutor(8) as ex:
    n=0
    for a,s in ex.map(one,accs):
        n+=1
        if s=='fail' or n%100==0: print(n,a,s,flush=True)
