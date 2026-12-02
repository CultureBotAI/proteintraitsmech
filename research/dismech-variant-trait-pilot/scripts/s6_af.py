import json,os,glob,time,urllib.request,concurrent.futures as cf, numpy as np
os.makedirs('af',exist_ok=True)
def get(url,j=True,tries=4):
    for i in range(tries):
        try:
            with urllib.request.urlopen(url,timeout=120) as r:
                b=r.read(); return json.loads(b) if j else b.decode()
        except Exception as e:
            if getattr(e,'code',None)==404: return None
            time.sleep(2**i)
    return None
def one(a):
    out=f'af/{a}.json'
    if os.path.exists(out): return a,'cached'
    v=json.load(open(f'var/{a}.json'))
    if not any(set(m['cs'])&{'P','LP'} for m in v['missense']): return a,'skip'
    meta=get(f'https://alphafold.ebi.ac.uk/api/prediction/{a}')
    if not meta: return a,'nometa'
    m=[x for x in meta if x.get('modelEntityId')==f'AF-{a}-F1'] or meta[:1]
    pdb=get(m[0]['pdbUrl'],j=False)
    if not pdb: return a,'nopdb'
    res={}
    for l in pdb.splitlines():
        if l.startswith('ATOM'):
            n=l[12:16].strip(); r=int(l[22:26]); aa=l[17:20]
            if n=='CA' or (n=='CB'):
                d=res.setdefault(r,{'aa':aa,'pl':float(l[60:66])})
                if n=='CB' or 'xyz' not in d: d['xyz']=[float(l[30:38]),float(l[38:46]),float(l[46:54])]
    ks=sorted(res); X=np.array([res[k]['xyz'] for k in ks])
    D=np.sqrt(((X[:,None,:]-X[None,:,:])**2).sum(-1))
    nc=((D<10).sum(1)-1).tolist()
    three={'ALA':'A','ARG':'R','ASN':'N','ASP':'D','CYS':'C','GLN':'Q','GLU':'E','GLY':'G','HIS':'H','ILE':'I','LEU':'L','LYS':'K','MET':'M','PHE':'F','PRO':'P','SER':'S','THR':'T','TRP':'W','TYR':'Y','VAL':'V'}
    seq=''.join(three.get(res[k]['aa'],'X') for k in ks)
    json.dump({'acc':a,'model':m[0]['modelEntityId'],'version':m[0].get('latestVersion'),'seq_match':seq==v['seq'],'pos':ks,'plddt':[res[k]['pl'] for k in ks],'nc10':nc},open(out,'w'))
    return a,'ok'
accs=sorted(f.split('/')[-1][:-5] for f in glob.glob('var/*.json'))
c={}
with cf.ThreadPoolExecutor(6) as ex:
    for n,(a,s) in enumerate(ex.map(one,accs),1):
        c[s]=c.get(s,0)+1
        if n%100==0: print(n,c,flush=True)
print(c)
