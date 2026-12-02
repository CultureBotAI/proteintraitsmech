import json,os,glob,time,urllib.request,concurrent.futures as cf
os.makedirs('pdb',exist_ok=True)
def post(url,body,tries=4):
    for i in range(tries):
        try:
            r=urllib.request.Request(url,data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(r,timeout=120) as f:
                t=f.read(); return json.loads(t) if t else {}
        except Exception as e:
            if getattr(e,'code',None) in (204,): return {}
            time.sleep(2**i)
    return None
Q='{polymer_entities(entity_ids:%s){rcsb_id entry{rcsb_id struct{title} exptl{method} rcsb_entry_info{resolution_combined}} rcsb_polymer_entity{pdbx_mutation pdbx_description} rcsb_polymer_entity_feature{type name feature_positions{beg_seq_id end_seq_id}} rcsb_polymer_entity_align{reference_database_name reference_database_accession aligned_regions{entity_beg_seq_id ref_beg_seq_id length}} entity_poly{pdbx_seq_one_letter_code_can}}}'
def one(a):
    out=f'pdb/{a}.json'
    if os.path.exists(out): return a,'cached'
    q={"query":{"type":"group","logical_operator":"and","nodes":[
      {"type":"terminal","service":"text","parameters":{"attribute":"rcsb_polymer_entity_container_identifiers.reference_sequence_identifiers.database_accession","operator":"exact_match","value":a}},
      {"type":"terminal","service":"text","parameters":{"attribute":"entity_poly.rcsb_mutation_count","operator":"greater","value":0}}]},
      "return_type":"polymer_entity","request_options":{"return_all_hits":True}}
    r=post('https://search.rcsb.org/rcsbsearch/v2/query',q)
    if r is None: return a,'fail'
    ids=[x['identifier'] for x in r.get('result_set',[])]
    ents=[]
    for i in range(0,len(ids),50):
        g=post('https://data.rcsb.org/graphql',{'query':Q%json.dumps(ids[i:i+50])})
        if g is None: return a,'failgql'
        ents+=g['data']['polymer_entities'] or []
    sites=[]
    for e in ents:
        seq=e['entity_poly']['pdbx_seq_one_letter_code_can']
        al=[x for x in e['rcsb_polymer_entity_align'] or [] if x['reference_database_accession']==a]
        if not al: continue
        def e2u(p):
            for x in al:
                for rg in x['aligned_regions']:
                    if rg['entity_beg_seq_id']<=p<rg['entity_beg_seq_id']+rg['length']: return rg['ref_beg_seq_id']+p-rg['entity_beg_seq_id']
            return None
        for f in e['rcsb_polymer_entity_feature'] or []:
            if f['type']!='mutation': continue
            for fp in f['feature_positions']:
                p=fp['beg_seq_id']; u=e2u(p)
                if u is None: continue
                sites.append({'entity':e['rcsb_id'],'upos':u,'mt':seq[p-1] if p<=len(seq) else None,'kind':f['name'],
                    'title':e['entry']['struct']['title'],'method':(e['entry']['exptl'] or [{}])[0].get('method'),
                    'res':(e['entry']['rcsb_entry_info'].get('resolution_combined') or [None])[0],'pdbx_mutation':e['rcsb_polymer_entity']['pdbx_mutation']})
    json.dump({'acc':a,'n_entities':len(ids),'sites':sites},open(out,'w'))
    return a,'ok'
accs=sorted(f.split('/')[-1][:-5] for f in glob.glob('var/*.json'))
with cf.ThreadPoolExecutor(6) as ex:
    for n,(a,s) in enumerate(ex.map(one,accs),1):
        if s.startswith('fail') or n%100==0: print(n,a,s,flush=True)
