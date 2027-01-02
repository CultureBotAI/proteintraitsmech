// Exercise the public trait tree adapter against the documents produced by build_docs_index.py.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const { createHash, webcrypto } = require("node:crypto");
const { gzipSync } = require("node:zlib");
const createAdapter = require("../docs/trait-tree-adapter.js");

// Node 18 exposes the browser Web Crypto API through node:crypto.
if (!globalThis.crypto) globalThis.crypto = webcrypto;

function lookupFile(id) {
  const bucket = createHash("sha256").update(id).digest().readUInt16BE(0) % 128;
  return `lookup/${String(bucket).padStart(4, "0")}.json`;
}

function fixture() {
  const files = new Map(), calls = [];
  const shards = [];
  function addShard(file, axis, cat, first, count) {
    const records = Array.from({length: count}, (_, offset) => {
      const id = `test:${first + offset}`;
      const lookup = lookupFile(id);
      files.set(lookup, { ...files.get(lookup), [id]: file });
      return {id, label: `Trait ${first + offset}`, axis, cat, df: "detail/007.json.gz"};
    });
    shards.push({file, axis, categories: [cat], count});
    files.set(file, records);
  }
  addShard("records.SEQUENCE.SEQ_DOMAIN.00.json", "SEQUENCE", "SEQ_DOMAIN", 0, 45);
  addShard("records.SEQUENCE.SEQ_DOMAIN.01.json", "SEQUENCE", "SEQ_DOMAIN", 45, 45);
  addShard("records.STRUCTURE.STRUCT_CLASS.json", "STRUCTURE", "STRUCT_CLASS", 90, 1);
  addShard("records.EVOLUTION.EVO_CONSERVATION.json", "EVOLUTION", "EVO_CONSERVATION", 91, 1);
  files.set("facets.json", {total: 92, shards, lookup: {directory: "lookup", algorithm: "sha256-first16-mod", buckets: 128}});
  files.set("detail/007.json.gz", {"test:0": {
    pt: ["Pfam:CL0036", ["old:parent", "biolink:subclass_of"], ["old:parent", "biolink:subclass_of"], ["external:member", "biolink:member_of"],
      ["external:entity", "biolink:has_participant"]],
    xr: ["xref:other"],
  }});
  const adapter = createAdapter("https://example.test/nested/", async url => {
    assert.equal(url.origin, "https://example.test");
    assert.ok(url.pathname.startsWith("/nested/data/"));
    const name = url.pathname.slice("/nested/data/".length);
    calls.push(name);
    if (!files.has(name)) return new Response(null, {status: 404});
    const data = JSON.stringify(files.get(name));
    return new Response(name.endsWith(".gz") ? gzipSync(data) : data);
  });
  return {adapter, files, calls};
}

test("manifest-only groups and slice-aware pagination over two shards", async () => {
  const {adapter, calls} = fixture();
  const groups = await adapter.groups();
  assert.equal(groups.find(g => g.id === "EVOLUTION").children[0].label, "Conservation");
  assert.deepEqual(groups[0], {id: "SEQUENCE", label: "Sequence", count: 90,
    children: [{id: "SEQ_DOMAIN", label: "Domain", count: 90}]});
  assert.deepEqual(calls, ["facets.json"]);
  const last = await adapter.records("SEQUENCE", "SEQ_DOMAIN", 1000);
  assert.deepEqual([last.page, last.pages, last.total, last.items.length], [3, 3, 90, 10]);
  assert.deepEqual(last.items[0], {id: "test:80", label: "Trait 80"});
  assert.deepEqual(calls, ["facets.json", "records.SEQUENCE.SEQ_DOMAIN.01.json"]);
  const middle = await adapter.records("SEQUENCE", "SEQ_DOMAIN", 2);
  assert.deepEqual([middle.items.length, middle.items[0].id, middle.items.at(-1).id], [40, "test:40", "test:79"]);
  assert.equal(calls.at(-1), "records.SEQUENCE.SEQ_DOMAIN.00.json");
  assert.deepEqual(await adapter.records("SEQUENCE", "wrong-category"), {items: [], page: 1, pages: 0, total: 0});
  await assert.rejects(adapter.records("SEQUENCE", "SEQ_DOMAIN", 0), RangeError);
  assert.equal(adapter.browse("SEQUENCE", "SEQ_DOMAIN"), "https://example.test/nested/browse.html#axis=SEQUENCE&cat=SEQ_DOMAIN");
});

test("hash lookup and a single detail bucket expose directed typed relations, deduplicated", async () => {
  const {adapter, calls} = fixture();
  assert.deepEqual(await adapter.record("test:0"), {
    group: "SEQUENCE", categories: ["SEQ_DOMAIN"],
    id: "test:0", label: "Trait 0", url: "https://example.test/nested/browse.html#record=test%3A0",
    relations: [
      {predicate: "parent_traits", target: "Pfam:CL0036"},
      {predicate: "biolink:subclass_of", target: "old:parent"},
      {predicate: "biolink:member_of", target: "external:member"},
      {predicate: "biolink:has_participant", target: "external:entity"},
    ],
  });
  assert.deepEqual(calls, ["facets.json", lookupFile("test:0"), "records.SEQUENCE.SEQ_DOMAIN.00.json", "detail/007.json.gz"]);
});

test("absent records and download failures have different outcomes, and requests are retryable", async () => {
  const {adapter, files} = fixture();
  files.set(lookupFile("test:unknown"), {});
  assert.equal(await adapter.record("test:unknown"), null);
  const bucket = lookupFile("test:0");
  files.delete(bucket);
  await assert.rejects(adapter.record("test:0"), /HTTP 404/);
  files.set(bucket, {"test:0": "records.SEQUENCE.SEQ_DOMAIN.00.json"});
  assert.equal((await adapter.record("test:0")).id, "test:0");
  await assert.rejects(adapter.record("test:1"), /detail is missing/);
});

test("served build canary recovers the alcohol dehydrogenase parent", {skip: !process.env.PTM_TREE_TEST_BASE}, async () => {
  const adapter = createAdapter(process.env.PTM_TREE_TEST_BASE);
  const groups = await adapter.groups();
  assert.ok(groups.find(g => g.id === "FUNCTION").children.some(c => c.id === "FUNC_ENZYMATIC_ACTIVITY"));
  const record = await adapter.record("EC:1.1.1.1");
  assert.equal(record.label, "alcohol dehydrogenase");
  assert.ok(record.relations.some(r => r.predicate === "biolink:subclass_of" && r.target === "EC:1.1.1.-"));
});

test("without gzip, plain details still open and compressed records can be retried", async () => {
  const {adapter, files} = fixture();
  files.get("records.SEQUENCE.SEQ_DOMAIN.00.json")[1].df = "detail/119.json";
  files.set("detail/119.json", {"test:1": {pt: ["old:parent"]}});
  const native = globalThis.DecompressionStream;
  try {
    globalThis.DecompressionStream = undefined;
    await assert.rejects(adapter.record("test:0"), {
      code: "GZIP_UNAVAILABLE", message: /browser cannot open compressed record data/i
    });
    assert.equal((await adapter.record("test:1")).relations[0].target, "old:parent");
  } finally {
    globalThis.DecompressionStream = native;
  }
  assert.equal((await adapter.record("test:0")).id, "test:0");
});
