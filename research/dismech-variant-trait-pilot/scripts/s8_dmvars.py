import json,re,os,collections
exec(open('s5_analyze.py').read().split('def cls')[0])
T={'Ala':'A','Arg':'R','Asn':'N','Asp':'D','Cys':'C','Gln':'Q','Glu':'E','Gly':'G','His':'H','Ile':'I','Leu':'L','Lys':'K','Met':'M','Phe':'F','Pro':'P','Ser':'S','Thr':'T','Trp':'W','Tyr':'Y','Val':'V'}
P3=re.compile(r'p\.\(?(%s)(\d+)(%s)\)?'%('|'.join(T),'|'.join(T)))
P1=re.compile(r'(?<![A-Za-z0-9.])([ACDEFGHIKLMNPQRSTVWY])(\d{1,4})([ACDEFGHIKLMNPQRSTVWY])(?![A-Za-z0-9])')
rows=[];stat=collections.Counter()
for a,h in sorted(acc2h.items()):
    if not os.path.exists(f'unp/{a}.json'): continue
    vs=dm[h]['variants']
    if not vs: continue
    u=json.load(open(f'unp/{a}.json')); seq=u['sequence']['value']; lab=None
    var=json.load(open(f'var/{a}.json'))
    cv={(m['pos'],m['mt']):m['cs'] for m in var['missense']}
    pdb=json.load(open(f'pdb/{a}.json')) if os.path.exists(f'pdb/{a}.json') else {'sites':[]}
    af=json.load(open(f'af/{a}.json')) if os.path.exists(f'af/{a}.json') else None
    for v in vs:
        nm=v['name'] or ''
        m=P3.search(nm); hit=(T[m[1]],int(m[2]),T[m[3]]) if m else None
        if not hit:
            m=P1.search(nm); hit=(m[1],int(m[2]),m[3]) if m else None
        if not hit: stat['unparsed']+=1; continue
        wt,pos,mt=hit
        if pos>len(seq) or seq[pos-1]!=wt: stat['wt_mismatch']+=1; rows.append({'gene':h2u[h]['symbol'],'disease':v['disease'],'name':nm,'pos':pos,'status':'wt_mismatch'}); continue
        stat['mapped']+=1
        if lab is None: lab,_,_=labels(a,len(seq))
        nc=None
        if af and af['seq_match'] and pos in af['pos']:
            i=af['pos'].index(pos); nc=(af['nc10'][i],af['plddt'][i])
        rows.append({'gene':h2u[h]['symbol'],'acc':a,'gclass':gene_class(h),'disease':v['disease'],'name':nm,'clin_dismech':v['clin'],'wt':wt,'pos':pos,'mt':mt,
            'clinvar':cv.get((pos,mt)),'labels':sorted(l for l in lab[pos] if l!='NO_SITE_ANNOTATION'),'nc10_plddt':nc,
            'pdb_exact':sorted({s['entity']+'('+s['kind']+')' for s in pdb['sites'] if s['upos']==pos and s['mt']==mt})[:6],'status':'mapped'})
json.dump({'stat':stat,'rows':rows},open('dismech_variant_map.json','w'),indent=0)
print(stat)
m=[r for r in rows if r['status']=='mapped']
print('with clinvar',sum(1 for r in m if r['clinvar']),'with site label',sum(1 for r in m if set(r['labels'])&{'STRUCT_ACTIVE_SITE','STRUCT_METAL_SITE','STRUCT_BINDING_SITE','STRUCT_DISULFIDE'}),'with pdb exact',sum(1 for r in m if r['pdb_exact']))
