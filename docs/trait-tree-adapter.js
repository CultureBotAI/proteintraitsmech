/* ProteinTraitTree reads the same generated Pages data as browse.html.
 * Set window.PTM_TREE_BASE to a site directory URL before loading this script
 * to preview against a different build. The default is the page's directory.
 * groups() -> [{id,label,count,children:[{id,label,count}]}]
 * records(axis,category,page=1) -> {items:[{id,label}],page,pages,total}
 * record(id) -> {id,label,group,categories,url,relations:[{predicate,target}]} or null
 * browse(axis?,category?) -> the corresponding record-browser URL.
 */
"use strict";
(function (root, createAdapter) {
  if (typeof module === "object" && module.exports) module.exports = createAdapter;
  else root.ProteinTraitTree = createAdapter(new URL(root.PTM_TREE_BASE || "./", document.baseURI));
})(globalThis, function createAdapter(base, fetchFile = fetch) {
  const site = new URL(base);
  if (!site.pathname.endsWith("/")) site.pathname += "/";
  const pageSize = 40;
  const files = new Map();
  let manifest;

  // Reuse requests across pagination and record selection. Bound retained
  // data as a reader moves between large category shards.
  function load(file, validate) {
    if (files.has(file)) {
      const existing = files.get(file);
      files.delete(file);
      files.set(file, existing);
      return existing;
    }
    const pending = (async () => {
      if (file.endsWith(".json.gz") && typeof DecompressionStream !== "function") {
        const error = new Error("This browser cannot open compressed record data. Use a browser with gzip decompression support (DecompressionStream).");
        error.code = "GZIP_UNAVAILABLE";
        throw error;
      }
      const response = await fetchFile(new URL("data/" + file, site));
      if (!response.ok) throw new Error(`Could not load ${file} (HTTP ${response.status})`);
      const data = file.endsWith(".json.gz")
        ? await new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).json()
        : await response.json();
      return validate(data);
    })();
    files.set(file, pending);
    if (files.size > 6) files.delete(files.keys().next().value);
    pending.catch(() => { if (files.get(file) === pending) files.delete(file); });
    return pending;
  }

  function object(value) {
    if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("Invalid tree data");
    return value;
  }

  function index() {
    if (!manifest) manifest = load("facets.json", data => {
      if (!Array.isArray(data.shards) || !data.shards.every(s =>
        s && typeof s.axis === "string" && Array.isArray(s.categories) && s.categories.length === 1 &&
        typeof s.categories[0] === "string" && /^records\.[\w.-]+\.json$/.test(s.file) &&
        Number.isSafeInteger(s.count) && s.count >= 0)) throw new Error("Invalid category shard index");
      return data;
    }).catch(error => { manifest = undefined; throw error; });
    return manifest;
  }

  function shard(meta) {
    return load(meta.file, data => {
      if (!Array.isArray(data) || data.length !== meta.count || !data.every(r =>
        r && typeof r.id === "string" && typeof r.label === "string" &&
        r.axis === meta.axis && r.cat === meta.categories[0])) throw new Error("Inconsistent category shard");
      return data;
    });
  }

  function label(id) {
    if (id === "SEQUENCE_STRUCTURE") return "Sequence and structure";
    const words = id.replace(/^(SEQ|STRUCT|MIXED|FUNC|EVO)_/, "").toLowerCase().replaceAll("_", " ");
    return (words.charAt(0).toUpperCase() + words.slice(1)).replace(/\bptm\b/i, "PTM");
  }

  async function groups() {
    const {shards} = await index();
    const axes = new Map();
    for (const meta of shards) {
      const category = meta.categories[0];
      if (!axes.has(meta.axis)) axes.set(meta.axis, new Map());
      const counts = axes.get(meta.axis);
      counts.set(category, (counts.get(category) || 0) + meta.count);
    }
    return Array.from(axes, ([id, counts]) => {
      const children = Array.from(counts, ([id, count]) => ({id, label: label(id), count}));
      return {id, label: label(id), count: children.reduce((sum, child) => sum + child.count, 0), children};
    });
  }

  async function records(axis, category, page = 1) {
    if (!Number.isSafeInteger(page) || page < 1) throw new RangeError("Page numbers start at one");
    const {shards} = await index();
    const selected = shards.filter(s => s.axis === axis && s.categories[0] === category);
    const total = selected.reduce((sum, meta) => sum + meta.count, 0);
    const pages = Math.ceil(total / pageSize);
    page = Math.min(page, pages || 1);
    const start = (page - 1) * pageSize;
    const end = Math.min(total, start + pageSize);
    const items = [];
    let offset = 0;
    for (const meta of selected) {
      if (offset >= end) break;
      if (offset + meta.count > start) {
        const rows = await shard(meta);
        for (const {id, label} of rows.slice(Math.max(0, start - offset), end - offset)) items.push({id, label});
      }
      offset += meta.count;
    }
    return {items, page, pages, total};
  }

  function browse(axis, category) {
    const result = new URL("browse.html", site);
    const filters = new URLSearchParams();
    if (axis) filters.set("axis", axis);
    if (category) filters.set("cat", category);
    result.hash = filters.toString();
    return result.href;
  }

  async function record(id) {
    if (typeof id !== "string" || !id.trim()) return null;
    const {lookup, shards} = await index();
    if (!lookup || lookup.algorithm !== "sha256-first16-mod" || !/^[\w-]+$/.test(lookup.directory) ||
        !Number.isSafeInteger(lookup.buckets) || lookup.buckets < 1) throw new Error("Record lookup unavailable");
    const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(id)));
    const bucket = ((digest[0] << 8) | digest[1]) % lookup.buckets;
    const directory = await load(`${lookup.directory}/${String(bucket).padStart(4, "0")}.json`, object);
    if (!Object.prototype.hasOwnProperty.call(directory, id)) return null;
    const meta = shards.find(s => s.file === directory[id]);
    if (!meta) throw new Error("Inconsistent record lookup");
    const row = (await shard(meta)).find(item => item.id === id);
    if (!row) throw new Error("Indexed record missing from shard");
    let detail = row;
    if (row.df) {
      if (!/^detail\/[\w.-]+\.json(?:\.gz)?$/.test(row.df)) throw new Error("Invalid detail location");
      const details = await load(row.df, object);
      if (!Object.prototype.hasOwnProperty.call(details, id)) throw new Error("Indexed record detail is missing");
      detail = object(details[id]);
    }
    const distinct = new Map();
    const relations = detail.pt === undefined ? [] : detail.pt;
    if (!Array.isArray(relations)) throw new Error("Invalid trait relationship list");
    for (const relation of relations) {
      // A bare parent in an older export carries no predicate. Some parent
      // fields describe family membership, so preserve the source field name.
      if (typeof relation !== "string" && !(Array.isArray(relation) && relation.length === 2))
        throw new Error("Invalid typed trait relationship");
      const [target, predicate] = typeof relation === "string" ? [relation, "parent_traits"] : relation;
      if (typeof target !== "string" || !target || typeof predicate !== "string" || !predicate)
        throw new Error("Invalid typed trait relationship");
      distinct.set(JSON.stringify([predicate, target]), {predicate, target});
    }
    return {id, label: row.label, group: row.axis, categories: [row.cat],
      url: browse() + "#record=" + encodeURIComponent(id), relations: [...distinct.values()]};
  }

  return {title: "ProteinTraitsMech", groupsPartitionRecords: true, groups, records, record, browse};
});
