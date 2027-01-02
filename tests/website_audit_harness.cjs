const assert = require('node:assert/strict');
const fs = require('node:fs');
const {gzipSync}=require('node:zlib');
const vm = require('node:vm');
const crypto = require('node:crypto').webcrypto;
const nodes = new Map();
const node = id => {
  if (!nodes.has(id)) {
    nodes.set(id, {innerHTML:'', textContent:'', focus(){ context.document.activeElement=this; }});
  }
  return nodes.get(id);
};
let reject = false, payload = {}, calls = [], shardLoad = async()=>{};
const location = new URL('https://example.org/browse.html#record=test%3A1');
const history = {
  state: null,
  pushed: [],
  replaceState(state, _title, url) {
    this.state = state;
    if (url !== undefined) location.href = new URL(url, location.href).href;
  },
  pushState(state, title, url) {
    this.pushed.push(String(url));
    this.replaceState(state, title, url);
  },
};
const context = vm.createContext({console, Map, Set, TextEncoder, crypto, Uint8Array, URL, URLSearchParams, Response, DecompressionStream, Blob, history,
  window:{location},
  document:{documentElement:{dataset:{theme:'light'}},getElementById:node,querySelectorAll:()=>[]},
  BrowseShards:{createLoader:()=>({loaded:new Set(),loadMany:files=>shardLoad(files)})},
  fetch:async url=>{calls.push(url);if(reject) throw new Error('offline');return {ok:true,json:async()=>payload,body:new Blob([gzipSync(JSON.stringify(payload))]).stream()};}});
let source=fs.readFileSync('docs/browse.js','utf8').replace(/boot\(\);\s*$/, '');
vm.runInContext(source,context);
const run=code=>vm.runInContext(code,context);
(async()=>{
 const neighborRecord = {id:'test:1', df:'detail/517.json.gz', nb:9};
 context.neighborRecord = neighborRecord;
 payload = {'test:1':[['test:2', 0.95]]};
 await run('loadNeighbors(neighborRecord)');
 assert.equal(calls.at(-1), 'data/neighbors/009.json');
 assert.deepEqual(neighborRecord._nb, payload['test:1']);
 context.DecompressionStream = undefined;
 await assert.rejects(run('loadDetail(neighborRecord)'), /browser cannot open compressed record data/i);
 await run('LABELS = {}; METHODS = {}; neighborRecord.label = "Test label";');
 await run('renderDetail(neighborRecord)');
 assert.match(node('results').innerHTML, /role="alert">This browser cannot open compressed record data/);
 assert.match(node('results').innerHTML, /Test label/);
 context.DecompressionStream = DecompressionStream;
 location.hash = '#record=test:1'; // An old bookmark can contain a literal CURIE colon.
 node('results').innerHTML = 'Loading record…';
 await run('renderDetail(neighborRecord)');
 assert.match(node('results').innerHTML, /Test label/);
 location.hash = '#record=test%3A1';
 calls = []; payload = {};
 assert.equal(run('sourceUrl("PDB:1TIM")'),'https://www.rcsb.org/structure/1TIM');
 assert.equal(run('sourceUrl("PDB:1TIM_A")'),null);
 // An unnamed record must still be linked, without repeating the identifier as a name.
 run('LABELS={"OrthoDB:103089at2":"OrthoDB:103089at2","test:real":"A-B"}');
 assert.equal(run('localTraitLink("OrthoDB:103089at2")'),
              '<a href="#record=OrthoDB%3A103089at2">OrthoDB:<wbr>103089at2</a>');
 assert.match(run('localTraitLink("test:real")'), /— A-B/);
 run('LABELS=null');
 assert.equal(run('sourceUrl("SCOP:63467")'),null);
 assert.equal(run('sourceUrl("unknown:1")'),null);
 run('LABELS={"parent:1":"Parent"};');
 assert.match(run('localTraitLink("parent:1")'),/#record=parent%3A1/);
 assert.doesNotMatch(run('localTraitLink("unknown:1")'),/#record/);
 assert.match(run('structuredData([{action:"<script>",evidence:["PMID:1"]}])'),/&lt;script&gt;/);
 assert.doesNotMatch(run('structuredData([{action:"<script>"}])'),/<script>/);
 for(const [loader,reset] of [['loadLabels','LABELS=null; LABELS_PROMISE=null'],['loadMethods','METHODS=null; METHODS_PROMISE=null'],['fetchDetailBucket("detail/test.json")','DETAIL_CACHE.clear()']]){
  run(reset);reject=true;
  await assert.rejects(run(loader.includes('(')?loader:loader+'()'));
  reject=false;payload={loaded:true};
  assert.equal((await run(loader.includes('(')?loader:loader+'()')).loaded,true);
 }
 run('let r={id:"test:1",label:"Test",df:"detail/test.json"}; DETAIL_CACHE.clear();');
 reject=true;await assert.rejects(run('loadDetail(r)'));assert.equal(run('r._dl'),undefined);
 reject=false;payload={'test:1':{xr:['PDB:1TIM']}};await run('loadDetail(r)');assert.equal(run('r._dl'),true);
 run('let graphRecord={id:"graph:1",gf:"graphs/001.json.gz"};');
 reject=true;await assert.rejects(run('loadGraphs(graphRecord)'));assert.equal(run('graphRecord.cg'),undefined);
 reject=false;payload={"graph:1":[{edges:[{evidence:["PMID:1"]}]}]};await run('loadGraphs(graphRecord)');assert.equal(run('graphRecord.cg.length'),1);
 for(const invalid of [null,{}, {"test:1":[],"graph:1":{}}]){
  run('r={id:"test:1",df:"detail/test.json"}; graphRecord={id:"graph:1",gf:"graphs/001.json.gz"}; DETAIL_CACHE.clear();');
  payload=invalid;
  await assert.rejects(run('loadDetail(r)'));
  await assert.rejects(run('loadGraphs(graphRecord)'));
  assert.equal(run('DETAIL_CACHE.size'),0);
  payload={"test:1":{xr:["PDB:1TIM"]},"graph:1":[{edges:[]}]};
  await run('loadDetail(r)');await run('loadGraphs(graphRecord)');
  assert.equal(run('r._dl'),true);assert.equal(run('graphRecord.cg.length'),1);
 }
 run('LABELS={"parent:1":"Parent"}; LABELS_PROMISE=Promise.resolve(LABELS); METHODS={}; METHODS_PROMISE=Promise.resolve(METHODS); r={id:"test:1",label:"Test",_dl:true,_nb:[],pt:[["parent:1","biolink:subclass_of"],["parent:1","biolink:subclass_of"],["parent:1","biolink:part_of"]],syn:["aacCA2"],cg:[{edges:[{subject:"a",object:"b",evidence:["PMID:1"]}]}],history:[{date:"2026-01-01",action:"CREATED"}]};');
 await run('renderDetail(r)');
 let html=node('results').innerHTML;
 assert.equal((html.match(/href="#record=parent%3A1"/g)||[]).length,2);
 for(const text of ['Synonyms','aacCA2','Causal graphs','PMID:1','Curation history','2026-01-01']) assert.ok(html.includes(text),text);
 assert.doesNotMatch(html, /class="causal-diagram"/); // Unresolved endpoints still show the recorded evidence above.
 const graph = {
   graph_id: 'catalysis', title: 'A & B',
   nodes: [{node_id:'a', label:'Alpha <1>'}, {node_id:'b', label:'Beta & Co'}, {node_id:'c', label:'Isolated'}],
   edges: [
     {subject:'a', predicate:'precedes', object:'b', evidence:['evidence-27']},
     {subject:'a', predicate:'increases', object:'b'},
     {subject:'b', predicate:'follows', object:'a'},
     {subject:'b', predicate:'maintains', object:'b'},
   ],
 };
 context.graphFixture = graph;
 assert.doesNotMatch(run('recordCausalGraphs({id:"example:other", cg:[graphFixture]})'), /<svg/);
 assert.doesNotMatch(run('recordCausalGraphs({id:"MCSA:1", cg:[{...graphFixture, graph_id:"other"}]})'), /<svg/);
 context.window.location.hash = '#record=MCSA%3A1';
 await run('renderDetail({...r, id:"MCSA:1", cg:[graphFixture, graphFixture]})');
 context.window.location.hash = '#record=test%3A1';
 const diagrams = node('results').innerHTML;
 assert.equal((diagrams.match(/class="causal-diagram"/g) || []).length, 2);
 assert.equal((diagrams.match(/class="causal-node"/g) || []).length, 6);
 assert.match(diagrams, /Alpha &lt;1&gt; → precedes → Beta &amp; Co/);
 assert.match(diagrams, /Beta &amp; Co → follows → Alpha &lt;1&gt;/);
 assert.match(diagrams, /<summary>Graph data and evidence<\/summary>[\s\S]*evidence-27/);
 for (const i of [0,1]) {
   const routes = [...diagrams.matchAll(new RegExp('<path d="([^"]+)" marker-end="url\\(#causal-arrow-' + i + '\\)"', 'g'))];
   assert.equal(new Set(routes.map(match => match[1])).size, 4);
   // Arrowheads terminate at the recorded object's row for parallel, reverse and self edges.
   assert.deepEqual(routes.map(match => Number(match[1].split(' ').at(-1))), [71,71,33,71]);
 }
 for (const invalid of [
   {...graph, nodes: [...graph.nodes, graph.nodes[0]]},
   {...graph, edges: [{subject:'a', predicate:'precedes', object:'missing'}]},
 ]) {
   context.invalidGraph = invalid;
   assert.doesNotMatch(run('causalGraphFigure(invalidGraph,0)'), /<svg/);
   assert.match(run('causalGraphFigure(invalidGraph,0)'), /precedes/);
 }
 await run('renderDetail({...r, cg:[]})');
 assert.doesNotMatch(node('results').innerHTML, /Causal graphs/);
 assert.doesNotMatch(html,/history.back/);
 assert.match(html,/href="#">← back to results/);
 run('LAST_RESULTS_HASH="#src=PROSITE"');await run('renderDetail(r)');assert.match(node('results').innerHTML,/#src=PROSITE/);
 // O00754 has a single bond joining Cys268 to Cys273, not a six-residue interval.
 function featureCells(type, end, length = 273) {
   context.track = [[268, end, type, 'STRUCTURE']];
   const view = run('renderSequenceViewer("A".repeat(' + length + '), track)');
   assert.ok(view.includes(type + '×1'));
   return view.split('class="rcell"').slice(1).flatMap((cell, i) =>
     [...cell.matchAll(/class="rstrip"[^>]*title="([^"]+)"/g)].map(m => [i + 1, m[1]]));
 }
 assert.deepEqual(featureCells('DISULFID', 273), [[268, 'DISULFID (268–273)'], [273, 'DISULFID (268–273)']]);
 assert.deepEqual(featureCells('DISULFID', 268).map(c => c[0]), [268]);
 assert.deepEqual(featureCells('DISULFID', 273, 270).map(c => c[0]), [268]);
 assert.deepEqual(featureCells('DOMAIN', 273).map(c => c[0]), [268, 269, 270, 271, 272, 273]);
 const notice = 'docs/tigrfams-attribution.md';
 for (const [id, attribution] of [['NCBIfam:TIGR01060', 'Credit <TIGRFAMs>'],
                                  ['NCBIfam:TIGR01060', ''], ['NCBIfam:NF000001', ''],
                                  ['InterPro:IPR000001', '']]) {
  context.window.location.hash = '#record=' + encodeURIComponent(id);
  const fields = attribution ? {source_attribution: attribution, license: 'CC-BY-SA-4.0'} : {};
  await run(`renderDetail({...r, id:${JSON.stringify(id)}, ...${JSON.stringify(fields)}, xr:['NCBIfam:TIGR01060']})`);
  const detailHtml = node('results').innerHTML;
  if (attribution) {
   assert.ok(detailHtml.includes('href="https://github.com/CultureBotAI/proteintraitsmech/blob/main/' + notice + '"'));
   assert.ok(detailHtml.includes('CC-BY-SA-4.0'));
   assert.ok(detailHtml.includes('Credit &lt;TIGRFAMs&gt;'));
   assert.ok(fs.existsSync(notice));
  } else {
   assert.ok(!detailHtml.includes(notice));
  }
 }
 context.window.location.hash = '#record=test%3Alicensed';
 await run('renderDetail({...r, id:"test:licensed", license:"CC-BY-4.0"})');
 const licensedHtml = node('results').innerHTML;
 assert.ok(licensedHtml.includes('Source license') && licensedHtml.includes('CC-BY-4.0'));
 assert.ok(!licensedHtml.includes('Source attribution') && !licensedHtml.includes(notice));
 run('RECORDS=[{id:"a",syn:["aacCA2"]},{id:"b",syn:["aacCA2"]}]; QUERY="aacca2"; FILTERED_CACHE=null');assert.equal(run('filterRecords().length'),2);
 // A full first shard is not a full sorted page when another shard starts earlier.
 const previousList = run('RECORDS');
 const previousManifest = run('SHARD_MANIFEST');
 const parts = {
   a:[{id:'A', cf:'-'}, ...Array.from({length:60}, (_,i)=>({id:'Y'+String(i).padStart(2,'0'), cf:'+'}))],
   b:[{id:'B', cf:'+'}], z:[{id:'Z', cf:'+'}]
 };
 const fetched = [];
 run('RECORDS=[]; QUERY=""; SORT="id"; PAGE=0; matchContent=v=>v==="+"; FILTERED_CACHE=null; '+
     'SHARD_MANIFEST=[{file:"z",firstId:"Z"},{file:"a",firstId:"A"},{file:"b",firstId:"B"}]');
 shardLoad = async ([file]) => {
   fetched.push(file);
   run('RECORDS.push(...'+JSON.stringify(parts[file])+'); LOADED_SHARDS.add('+JSON.stringify(file)+'); FILTERED_CACHE=null');
 };
 await run('loadContentPage(["a","b","z"],62,()=>true)');
 assert.deepEqual(fetched,['a','b']);
 assert.equal(run('filterRecords()[0].id'), 'B');
 assert.equal(run('filterRecords()[59].id'), 'Y58');
 await run('PAGE=1; loadContentPage(["a","b","z"],62,()=>true)');
 assert.deepEqual(fetched,['a','b','z']);
 assert.equal(run('filterRecords()[61].id'), 'Z');
 run('RECORDS='+JSON.stringify(previousList)+'; SHARD_MANIFEST='+JSON.stringify(previousManifest)+
     '; QUERY="aacca2"; matchContent=null; PAGE=0; LOADED_SHARDS.clear(); FILTERED_CACHE=null');
 // Old list requests must not replace a newer record, either on failure or success.
 run('neededShards=()=>["slow.json"]; refreshFacetCounts=()=>{};');
 for (const fail of [false,true]) {
  let finish;
  shardLoad=()=>new Promise((resolve,reject)=>{finish=fail?()=>reject(new Error("offline")):resolve;});
  context.window.location.hash='#src=PROSITE';
  const oldList=run('renderList()');
  context.window.location.hash='#record=MCSA%3A1'; node('results').innerHTML='current record';
  finish(); await oldList;
  assert.equal(node('results').innerHTML,'current record');
 }
 // A newer render with the same hash also wins; the active failure still offers retry.
 let finishOld;
 shardLoad=()=>new Promise(resolve=>{finishOld=resolve;});
 context.window.location.hash='#src=PROSITE'; const oldList=run('renderList()');
 shardLoad=async()=>{throw new Error('offline');};
 await run('renderList()'); const retry=node('results').innerHTML;
 assert.match(retry,/Records could not be loaded/); assert.match(retry,/_retryShardLoad/);
 finishOld(); await oldList; assert.equal(node('results').innerHTML,retry);
 shardLoad=async()=>{}; await run('renderList()'); assert.match(node('results').innerHTML,/2 records/);
 assert.equal(context.document.title, 'Browse — ProteinTraitsMech');
 assert.deepEqual(JSON.parse(run('JSON.stringify(parseHashParams("#src=LinkML+LSF&src=A%2BB&cat=A&cat=B"))')),
  {axis:[],src:['LinkML LSF','A+B'],cat:['A','B'],sta:[]});
 assert.equal(run('parseHashParams("#src=bad%escape&__proto__=ignored").src[0]'),'bad%escape');
 run('SELECTED={axis:new Set(),cat:new Set(["B"]),src:new Set(["Source"]),sta:new Set()}; PAGE=2;');
 node('q').value='aacCA2'; context.window.location.hash='#cat=A';
 run('syncResultsHash()'); const saved=context.window.location.hash;
 assert.ok(saved.includes('cat=B') && saved.includes('src=Source') && saved.includes('q=aacCA2') && saved.includes('page=2'));
 run('SELECTED.cat.clear(); QUERY=""; PAGE=0; refreshFacetCounts=()=>{}; const originalRenderList=renderList; renderList=()=>{};');
 await run('route()');
 assert.equal(run('[...SELECTED.cat][0]'),'B'); assert.equal(run('QUERY'),'aacca2'); assert.equal(run('PAGE'),2);
 run('SELECTED.src=new Set(["LinkML LSF","A+B"]);'); node('q').value='malformed % query';
 run('syncResultsHash(); SELECTED.src.clear();'); await run('route()');
 assert.equal(run('[...SELECTED.src].join("|")'),'LinkML LSF|A+B');
 assert.equal(run('QUERY'),'malformed % query');
 context.window.location.hash='#src=bad%escape&q=bad%escape'; await run('route()');
 assert.equal(run('[...SELECTED.src][0]'),'bad%escape'); assert.equal(run('QUERY'),'bad%escape');
 const catalogueHash = '#diagrams';
 for (const shell of ['docs/index.html', 'docs/browse.html']) {
   const target = shell.endsWith('index.html') ? 'browse.html' + catalogueHash : catalogueHash;
   assert.ok(fs.readFileSync(shell, 'utf8').includes('href="' + target + '"'), shell);
 }
 context.window.location.hash = catalogueHash;
 context.window.location.search = '?q=previous';
 run('INITIAL_SEARCH_CONSUMED=false');
 await run('route()');
 assert.equal(node('q').value, '');
 assert.equal(run('LAST_RESULTS_HASH'), catalogueHash);
 assert.equal(context.document.title, 'Catalytic diagrams — ProteinTraitsMech');
 assert.equal(context.document.activeElement, node('diagram-list-title'));
 assert.match(node('results').innerHTML, /<h1 id="diagram-list-title" tabindex="-1">/);
 assert.deepEqual(JSON.parse(run('JSON.stringify(Object.values(SELECTED).map(values=>values.size))')), [0,0,0,0]);
 assert.equal(node('nav-diagrams').ariaCurrent, 'page');
 assert.equal(node('nav-browse').ariaCurrent, null);
 assert.equal(node('sort').disabled, true);
 assert.equal(node('clear-facets').disabled, true);
 const entries = [...node('results').innerHTML.matchAll(/<a href="#record=([^"]+)">([^<]+)<\/a>/g)];
 const expectedAccessions = ['MCSA:1','MCSA:40','MCSA:324','MCSA:578','MCSA:613','MCSA:645','MCSA:785'];
 assert.deepEqual(entries.map(link => decodeURIComponent(link[1])).sort(), expectedAccessions.sort());
 assert.ok(entries.every(link => link[2] && !link[2].startsWith('MCSA:')));
 location.search = '?mode=compact&q=previous';
 await run('route()');
 assert.equal(location.search, '?mode=compact');
 run('SORT="label"; syncResultsHash()');
 assert.equal(history.pushed.length, 1);
 assert.equal(location.search, '?mode=compact');
 assert.equal(location.hash, '#sort=label');
 run('syncResultsHash()');
 assert.equal(history.pushed.length, 1);
 assert.equal(node('nav-browse').ariaCurrent, 'page');
 assert.equal(node('sort').disabled, false);
 assert.equal(node('clear-facets').disabled, false);
 run('renderList=originalRenderList;');
 context.window.location.hash=''; context.window.location.search='?q=PF01758'; run('INITIAL_SEARCH_CONSUMED=false; QUERY="";'); await run('route()');
 assert.equal(run('QUERY'),'pf01758'); assert.equal(node('q').value,'PF01758');
 assert.equal(context.document.title, 'Browse — ProteinTraitsMech');
 assert.doesNotMatch(node('results').innerHTML, /id="diagram-list-title"/);
 run('let rejectOld; exactRecord=()=>new Promise((_, reject)=>{rejectOld=reject;});');
 context.window.location.hash='#record=slow%3Aold'; const old=run('route()');
 assert.equal(history.state.resultsHash, '#q=PF01758');
 context.window.location.hash='#record=new%3Arecord'; node('results').innerHTML='new record remains';
 run('rejectOld(new Error("offline"))'); await old;
 assert.equal(node('results').innerHTML,'new record remains');
 // Returning to that historical record restores its original search breadcrumb.
 run('LAST_RESULTS_HASH="#diagrams"; exactRecord=async()=>null;');
 node('q').value = 'uncommitted input';
 location.hash = '#record=slow%3Aold';
 await run('route()');
 assert.equal(run('LAST_RESULTS_HASH'), '#q=PF01758');
 assert.equal(node('q').value, 'PF01758');
 assert.equal(run('QUERY'), 'pf01758');
 assert.equal(context.document.title, 'Record not found — ProteinTraitsMech');
 assert.match(node('results').innerHTML, /href="#q=PF01758">← back to results/);
 assert.match(run('LAST_RESULTS_HASH="#diagrams"; resultsBreadcrumb()'), /href="#diagrams">← back to catalytic diagrams/);
 // Simulate an input followed by navigation before the search timeout fires.
 const events = new Map();
 context.window.addEventListener = (name, callback) => events.set(name, callback);
 node('q').addEventListener = (name, callback) => events.set(name, callback);
 const timers = new Map();
 context.setTimeout = callback => { timers.set(1, callback); return 1; };
 context.clearTimeout = timer => timers.delete(timer);
 run('wireInputs()');
 node('q').value = 'pending';
 events.get('input')();
 assert.equal(timers.size, 1);
 location.hash = catalogueHash;
 events.get('hashchange')();
 await run('route()');
 assert.equal(timers.size, 0);
 assert.equal(context.document.title, 'Catalytic diagrams — ProteinTraitsMech');
 node('q').value = ' ';
 events.get('input')();
 timers.get(1)();
 assert.equal(location.hash, catalogueHash);
 assert.equal(context.document.title, 'Catalytic diagrams — ProteinTraitsMech');
 context.document.body = node('body');
 context.document.activeElement = context.document.body;
 location.hash = '#record=missing';
 run('renderShardLoadFailure(new Error("offline"))');
 assert.equal(context.document.activeElement, node('retry-shard-load'));
 assert.equal(context.document.title, 'Record unavailable — ProteinTraitsMech');
 context.document.activeElement = context.document.body;
 run('renderNotFound("missing")');
 assert.equal(context.document.activeElement, node('record-title'));
 assert.equal(context.document.title, 'Record not found — ProteinTraitsMech');
 run('METHODS = ' + fs.readFileSync('docs/data/methods.json', 'utf8'));
 const elmHtml = run('methodsHtml({id:"ELM:ELME000001",src:"ELM",cat:"SEQ_TARGETING_SIGNAL",pat:"KR[KR].{3,5}K",dm:[{name:"CustomNLS",method_type:"SEQUENCE_PATTERN",edam_operation:"EDAM:operation_0239",evidence_code:"ECO:0000203",tool:"hmmer",reference:"PMID:12345",recipe:"scan_nls --id {id} --curie {curie} --regex \'{pat}\'"},{name:"UnsafeTool",method_type:"SEQUENCE_PATTERN",tool:"javascript:alert(1)",recipe:"echo ok"}]})');
 assert.match(elmHtml, /CustomNLS/);
 assert.match(elmHtml, /sequence pattern · record/);
 assert.match(elmHtml, /<span class="map-src">hmmer<\/span>/);
 assert.doesNotMatch(elmHtml, /href="hmmer"/);
 assert.doesNotMatch(elmHtml, /href="javascript:/);
 assert.match(elmHtml, /scan_nls --id ELME000001 --curie ELM:ELME000001 --regex &#39;KR\[KR\]\.\{3,5\}K&#39;/);
 assert.match(elmHtml, /grep -oP &#39;KR\[KR\]\.\{3,5\}K&#39;/);
 console.log('browser identity, navigation, structured evidence, synonyms and recoverable errors PASS');
})().catch(error=>{console.error(error);process.exitCode=1});
