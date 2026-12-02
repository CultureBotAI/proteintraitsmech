# HGNC -> UniProt map for the dismech genes (dismech kb/genes/ingest/hgnc.tsv) -> h2u.json
import csv,json
dm=json.load(open('dismech_genes.json')); out={}
sym={};uni={}
for r in csv.DictReader(open('/home/user/dismech/kb/genes/ingest/hgnc.tsv'),delimiter='\t'):
    h=r['hgnc_id'].lower(); sym[h]=r['symbol']; uni[h]=['UniProtKB:'+u for u in r['uniprot_ids'].split('|') if u]
json.dump({h:{'symbol':sym.get(h),'uniprot':uni.get(h,[])} for h in dm},open('h2u.json','w'))
