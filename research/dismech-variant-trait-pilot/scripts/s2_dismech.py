import yaml,glob,json,collections,re
try: L=yaml.CSafeLoader
except: L=yaml.SafeLoader
DM='/home/user/dismech'
def gids(x):
    out=[]
    if isinstance(x,dict):
        t=x.get('term') or {}
        if isinstance(t,dict) and str(t.get('id','')).lower().startswith('hgnc:'): out.append(t['id'].lower())
    elif isinstance(x,list):
        for y in x: out+=gids(y)
    return out
genes=collections.defaultdict(lambda:{'diseases':set(),'rel':collections.Counter(),'fic':collections.Counter(),'fic_src':[],'variants':[]})
for f in sorted(glob.glob(f'{DM}/kb/disorders/*.yaml')):
    d=yaml.load(open(f),Loader=L); slug=f.split('/')[-1][:-5]
    if not isinstance(d,dict): continue
    for g in d.get('genetic') or []:
        for h in gids(g.get('gene_term')):
            G=genes[h]; G['diseases'].add(slug); G['rel'][g.get('relationship_type')]+=1
            for v in g.get('variants') or []:
                G['variants'].append({'disease':slug,'name':v.get('name'),'clin':v.get('clinical_significance'),'effects':[e if isinstance(e,str) else (e.get('preferred_term') or e.get('name') or str(e)) for e in (v.get('functional_effects') or [])][:3]})
    # functional_impact_category on pathophysiology genetic_context
    for n in d.get('pathophysiology') or []:
        gc=n.get('genetic_context')
        if not isinstance(gc,dict) or not gc.get('functional_impact_category'): continue
        hs=gids(gc.get('gene'))+gids(gc.get('genes'))
        if not hs: hs=gids(n.get('genes'))
        for h in set(hs):
            genes[h]['fic'][gc['functional_impact_category']]+=1
            genes[h]['fic_src'].append([slug,n.get('name'),gc['functional_impact_category']])
out={h:{**v,'diseases':sorted(v['diseases']),'rel':dict(v['rel']),'fic':dict(v['fic'])} for h,v in genes.items()}
json.dump(out,open('dismech_genes.json','w'),indent=0)
print(len(out),'genes; with fic',sum(1 for v in out.values() if v['fic']),'; variants',sum(len(v['variants']) for v in out.values()))
print(collections.Counter(k for v in out.values() for k in v['fic']).most_common())
