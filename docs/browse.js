/* ProteinTraitsMech client-side faceted browser.
 *
 * Data source: filter-aware docs/data/records.*.json shards. The landing page
 * fetches no record shard; active facets determine the smallest useful subset.
 *
 * Views:
 *   #                    → paged, faceted list
 *   #record=<identifier> → single-record detail
 */

const REPO_RAW = "https://github.com/CultureBotAI/proteintraitsmech/blob/main/";
const PAGE_SIZE = 60;

// CURIE prefix → resolver URL. Missing prefixes fall through to a
// readable accession when no verified entry route is available.
const PREFIXES = {
  PROSITE:       "https://prosite.expasy.org/",
  GO:            "https://amigo.geneontology.org/amigo/term/GO:",
  ChEBI:         "https://www.ebi.ac.uk/chebi/searchId.do?chebiId=CHEBI:",
  "CHEBI":       "https://www.ebi.ac.uk/chebi/searchId.do?chebiId=CHEBI:",
  UniProtKB:     "https://www.uniprot.org/uniprotkb/",
  AlphaFoldDB:   "https://alphafold.ebi.ac.uk/entry/",
  SO:            "https://www.sequenceontology.org/browser/current_release/term/SO:",
  RHEA:          "https://www.rhea-db.org/rhea/",
  EC:            "https://enzyme.expasy.org/EC/",
  HAMAP:         "https://hamap.expasy.org/rule/",
  PMID:          "https://pubmed.ncbi.nlm.nih.gov/",
  DOI:           "https://doi.org/",
  NCBITaxon:     "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id=",
  Pfam:          "https://www.ebi.ac.uk/interpro/entry/pfam/",
  InterPro:      "https://www.ebi.ac.uk/interpro/entry/InterPro/",
  CDD:           "https://www.ncbi.nlm.nih.gov/Structure/cdd/cddsrv.cgi?uid=",
  NCBIfam:       "https://www.ncbi.nlm.nih.gov/genome/annotation_prok/evidence/",
  IEDB:          "https://www.iedb.org/epitope/",
  TED:           "https://ted.cathdb.info/",
  PR:            "https://www.ebi.ac.uk/ols4/ontologies/pr/classes/http%253A%252F%252Fpurl.obolibrary.org%252Fobo%252FPR_",
  PATO:          "http://purl.obolibrary.org/obo/PATO_",
  RO:            "http://purl.obolibrary.org/obo/RO_",
  MOD:           "http://purl.obolibrary.org/obo/MOD_",
  HP:            "https://hpo.jax.org/browse/term/HP:",
  MONDO:         "https://www.ebi.ac.uk/ols4/ontologies/mondo/classes/http%253A%252F%252Fpurl.obolibrary.org%252Fobo%252FMONDO_",
  CATH:          "https://www.cathdb.info/version/latest/superfamily/",
  SCOP:          null, // SCOPe sunids are not the newer SCOP identifier system.
  PDB:           "https://www.rcsb.org/structure/",
  MEROPS:        "https://www.ebi.ac.uk/merops/cgi-bin/pepsum?id=",
  MOD:           "https://www.ebi.ac.uk/ols4/ontologies/mod/classes/http%253A%252F%252Fpurl.obolibrary.org%252Fobo%252FMOD_",
  MI:            "https://www.ebi.ac.uk/ols4/ontologies/mi/classes/http%253A%252F%252Fpurl.obolibrary.org%252Fobo%252FMI_",
  PATO:          "https://www.ebi.ac.uk/ols4/ontologies/pato/classes/http%253A%252F%252Fpurl.obolibrary.org%252Fobo%252FPATO_",
  METPO:         "https://www.ebi.ac.uk/ols4/ontologies/metpo/classes/https%253A%252F%252Fw3id.org%252Fmetpo%252F",
  OMP:           "https://www.ebi.ac.uk/ols4/ontologies/omp/classes/http%253A%252F%252Fpurl.obolibrary.org%252Fobo%252FOMP_",
  ECOCORE:       "https://www.ebi.ac.uk/ols4/ontologies/ecocore/classes/http%253A%252F%252Fpurl.obolibrary.org%252Fobo%252FECOCORE_",
  valuesets:     "https://linkml.io/valuesets/elements/",
  proteintraitsmech: null, // internal — no external resolver
};

// Trait identifier prefix → UniProt search query for "all proteins carrying
// this family id". The query is a pure function of the id, so the members link
// is derived (no per-record data). CATH is exposed in UniProt as Gene3D; SCOP
// via SUPERFAMILY (needs an sccs→SSF map, so omitted here).
const MEMBER_QUERY = {
  Pfam:        id => `xref:pfam-${id}`,
  InterPro:    id => `xref:interpro-${id}`,
  CATH:        id => `xref:gene3d-${id}`,
  SUPERFAMILY: id => `xref:supfam-${id}`,
  PROSITE:     id => `xref:prosite-${id}`,
  SMART:       id => `xref:smart-${id}`,
  HAMAP:       id => `xref:hamap-${id}`,
  PANTHER:     id => `xref:panther-${id}`,
};

// Return the UniProtKB "all family members" search URL for a record id, or null.
function uniprotMembersUrl(curie) {
  const i = (curie || "").indexOf(":");
  if (i < 0) return null;
  const fn = MEMBER_QUERY[curie.slice(0, i)];
  if (!fn) return null;
  return "https://www.uniprot.org/uniprotkb?query=" +
         encodeURIComponent(fn(curie.slice(i + 1)));
}

const FACET_GROUPS = [
  { key: "axis", label: "Axis" },
  { key: "src",  label: "Source" },
  { key: "cat",  label: "Category" },
  { key: "sta",  label: "Status" },
];

/* ------------------------------------------------------------------ */
/* State                                                              */
/* ------------------------------------------------------------------ */

let RECORDS = [];       // all records, sorted by id
let ID_INDEX = new Map(); // id → record
let FACETS = { total: 0, counts: {} };
let SELECTED = { axis: new Set(), src: new Set(), cat: new Set(), sta: new Set() };
let contentView = null;
let contentControls = "";
const contentKeys = ["evidence", "synonyms", "cross-references"];
const contentStates = ["present", "missing", "unassessed", "inapplicable"];
let contentSelection = {};
let matchContent = null;
let QUERY = "";
let searchTimer;
let SORT = "id";
let PAGE = 0;
let FILTERED_CACHE = null;
let LAST_RESULTS_HASH = "#";
let LIST_RENDER_GENERATION = 0;
let INITIAL_SEARCH_CONSUMED = false;

/* ------------------------------------------------------------------ */
/* Boot                                                               */
/* ------------------------------------------------------------------ */

// Records are partitioned by axis/category. facets.json keeps global counts and a
// manifest describing each shard's category/source/status coverage, so narrow filters
// fetch only intersecting shards. A free-text query with no facets still searches all
// shards; a dedicated search index would be needed to avoid that explicit tradeoff.
let SHARD_MANIFEST = [];
const SHARD_LOADER = BrowseShards.createLoader(
  file => fetch("data/" + file),
  part => {
    // Validate the complete shard before making any of its records visible.
    if (contentView) {
      try {
        const validate = contentView.matching({});
        for (const record of part) validate(record.cf);
      } catch {
        disableContent();
      }
    }
    for (const rec of part) {
      RECORDS.push(rec); ID_INDEX.set(rec.id, rec);
    }
    FILTERED_CACHE = null;
  }
);
const LOADED_SHARDS = SHARD_LOADER.loaded;
const loadShards = files => SHARD_LOADER.loadMany(files);
async function exactRecord(id) {
  if (ID_INDEX.has(id)) return ID_INDEX.get(id);
  const lookup = FACETS.lookup;
  if (!lookup || lookup.algorithm !== "sha256-first16-mod") throw new Error("Record lookup unavailable");
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(id)));
  const bucket = ((digest[0] << 8) | digest[1]) % lookup.buckets;
  const entries = await fetchJSON(`data/${lookup.directory}/${String(bucket).padStart(4, "0")}.json`);
  const file = Object.prototype.hasOwnProperty.call(entries, id) ? entries[id] : null;
  if (!file) return null;
  if (!SHARD_MANIFEST.some(shard => shard.file === file)) throw new Error("Invalid record lookup");
  await loadShards([file]);
  const record = ID_INDEX.get(id);
  if (!record) throw new Error("Record index is temporarily inconsistent");
  return record;
}
const GZIP_UNAVAILABLE = "This browser cannot open compressed record data. Use a browser with gzip decompression support (DecompressionStream).";
async function fetchJSON(url) {
  if (url.endsWith(".json.gz") && typeof DecompressionStream !== "function") throw new Error(GZIP_UNAVAILABLE);
  const response = await fetch(url);
  if (!response.ok) throw new Error("Request failed");
  const data = url.endsWith(".json.gz")
    ? await new Response(response.body.pipeThrough(new DecompressionStream("gzip"))).json()
    : await response.json();
  if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("Invalid response");
  return data;
}

function neededShards() {
  const manifest = matchContent ? SHARD_MANIFEST.filter(shard =>
    !Array.isArray(shard.contentVectors) || shard.contentVectors.some(matchContent)) : SHARD_MANIFEST;
  return BrowseShards.selectShardFiles(manifest, SELECTED, QUERY || matchContent);
}

// Keep all four ordinary facet groups' existing OR-within, AND-between semantics.
// Filtering the complete aggregate cube first makes their counts agree with the strip.
function selectedContentCube() {
  if (!matchContent) return FACETS.cube;
  const cube = FACETS.content?.cube;
  if (!Array.isArray(cube)) return null;
  const rows = cube.filter(row => matchContent(row[4]))
    .map(([axis, cat, src, sta, , count]) => [axis, cat, src, sta, count]);
  return rows.length ? rows : [[null, null, null, null, 0]];
}

function selectContent(selection) {
  contentSelection = selection;
  matchContent = contentView && Object.keys(selection).length ? contentView.matching(selection) : null;
  FILTERED_CACHE = null;
}

function disableContent() {
  contentView = null;
  contentControls = "";
  matchContent = null;
  FILTERED_CACHE = null;
  document.querySelectorAll("#facet-scroll .mech-content-filters, #facet-scroll .content-totals")
    .forEach(node => { node.hidden = true; });
  if (document.getElementById("clear-facets")) refreshFacetCounts();
}

function unavailableContentSelection() {
  return !contentView && Object.keys(contentSelection).length > 0;
}

function renderUnavailableContent(results) {
  results.innerHTML = '<div class="empty">Results for the selected record content are unavailable. Use Clear all to remove the filters.</div>';
  announceListCount("Results for the selected record content are unavailable.");
}

async function boot() {
  const results = document.getElementById("results");
  try {
    const facRes = await fetch("data/facets.json");
    if (!facRes.ok) throw new Error("facets.json " + facRes.status);
    FACETS = await facRes.json();
  } catch (e) {
    results.innerHTML = `<div class="empty" role="alert">Failed to load index: ${escapeHTML(e.message)} <button type="button" onclick="boot()">Retry</button></div>`;
    return;
  }
  SHARD_MANIFEST = (FACETS.shards && FACETS.shards.length)
    ? FACETS.shards : [{ file: "records.json" }];
  if (FACETS.content && globalThis.MechContentFacets) {
    try {
      const {profile, counts, cube} = FACETS.content;
      const viewer = globalThis.MechContentFacets.create(profile);
      if (profile.features.length !== contentKeys.length ||
          !contentKeys.every((key, i) => profile.features[i].key === key)) {
        throw new Error("Unexpected record-content profile");
      }
      const validate = viewer.matching({});
      for (const row of cube || []) validate(row[4]);
      for (const shard of SHARD_MANIFEST) {
        for (const vector of shard.contentVectors || []) validate(vector);
      }
      contentControls = viewer.controls(counts);
      contentView = viewer;
    } catch {
      disableContent();
    }
  }

  document.getElementById("record-count").textContent =
    FACETS.total.toLocaleString() + " records";
  renderFacetSidebar();
  wireInputs();
  window.addEventListener("hashchange", route);
  route();
}

/* ------------------------------------------------------------------ */
/* Routing                                                            */
/* ------------------------------------------------------------------ */

function setCatalogueView(active) {
  document.getElementById("nav-browse").ariaCurrent = active ? null : "page";
  document.getElementById("nav-diagrams").ariaCurrent = active ? "page" : null;
  // The catalogue has a fixed order and no selected filters. Search and facets
  // still let the visitor move directly into a filtered corpus view.
  document.getElementById("sort").disabled = active;
  document.getElementById("clear-facets").disabled = active;
}

function restoreContentControl(control, value) {
  for (const previous of control.querySelectorAll("option[data-bookmark-state]")) {
    if (previous.value !== value) previous.remove();
  }
  // Zero-cohort states stay visible for saved bookmarks that still select them.
  if (["unassessed", "inapplicable"].includes(value) && ![...control.options].some(o => o.value === value)) {
    const option = new Option(value === "unassessed" ? "Not assessed (0)" : "Inapplicable (0)", value);
    option.disabled = true;
    option.dataset.bookmarkState = "";
    control.add(option);
  }
  control.value = value;
}

// The sidebar describes the active list, including while viewing one of its records.
function restoreBrowseControls(hash, initialQuery = "") {
  const state = new URLSearchParams(hash.replace(/^#/, ""));
  const query = state.get("q") || initialQuery;
  QUERY = query.trim().toLowerCase();
  document.getElementById("q").value = query;
  const sort = state.get("sort") || "id";
  SORT = ["id", "label", "label-desc", "axis", "source"].includes(sort) ? sort : "id";
  document.getElementById("sort").value = SORT;
  applyHashFacets(parseHashParams(hash));
  const selection = {};
  for (const key of contentKeys) {
    const value = state.get("content-" + key);
    if (contentStates.includes(value)) selection[key] = value;
  }
  for (const control of document.querySelectorAll("select[data-content-filter]")) {
    restoreContentControl(control, selection[control.dataset.contentFilter] || "");
  }
  selectContent(selection);
  updateActiveCount();
  refreshFacetCounts();
  PAGE = Math.max(0, Number.parseInt(state.get("page"), 10) || 0);
}

async function route() {
  announceListCount("");
  const h = window.location.hash;
  const isCatalogue = h === "#diagrams";
  const isRecord = h.startsWith("#record=");
  // A copied record URL must not carry an unrelated Home search into a fresh tab.
  if ((isCatalogue || isRecord) && new URLSearchParams(window.location.search).has("q")) {
    history.replaceState(history.state, "", browseURL(h));
  }
  setCatalogueView(isCatalogue);
  if (isRecord) {
    // Browser Back and Forward revisit individual record entries. Save the
    // originating list on the entry so a later catalogue visit cannot replace it.
    const savedOrigin = history.state?.resultsHash;
    if (typeof savedOrigin === "string" && savedOrigin.startsWith("#")) {
      LAST_RESULTS_HASH = savedOrigin;
    } else {
      history.replaceState({...history.state, resultsHash: LAST_RESULTS_HASH}, "");
    }
    restoreBrowseControls(LAST_RESULTS_HASH);
    let id;
    try {
      id = decodeURIComponent(h.slice("#record=".length));
    } catch {
      document.title = "Invalid record link — ProteinTraitsMech";
      document.getElementById("results").innerHTML =
        `<div class="breadcrumb">${resultsBreadcrumb()}</div>` +
        '<div class="empty" role="alert">Invalid record link. Check the address or return to browsing.</div>';
      return;
    }
    let rec = ID_INDEX.get(id);
    if (!rec) {
      // A small accession bucket identifies just the necessary record shard.
      document.getElementById("results").innerHTML =
        `<div class="empty">Loading record…</div>`;
      try {
        rec = await exactRecord(id);
        if (window.location.hash !== h) return;
      } catch (error) {
        if (window.location.hash !== h) return;
        return renderShardLoadFailure(error);
      }
      rec = ID_INDEX.get(id);
    }
    if (rec) return renderDetail(rec);
    return renderNotFound(id);
  }
  LAST_RESULTS_HASH = h || "#";
  const initialQuery = INITIAL_SEARCH_CONSUMED || isCatalogue ? ""
    : new URLSearchParams(window.location.search).get("q") || "";
  INITIAL_SEARCH_CONSUMED = true;
  restoreBrowseControls(LAST_RESULTS_HASH, initialQuery);
  if (isCatalogue) {
    document.title = "Catalytic diagrams — ProteinTraitsMech";
    const links = [...diagramTraits].map(([id, label]) =>
      `<li><a href="#record=${encodeURIComponent(id)}">${escapeHTML(label)}</a></li>`).join("");
    document.getElementById("results").innerHTML = `<section class="landing">
      <h1 id="diagram-list-title" tabindex="-1">Catalytic diagrams</h1><ul>${links}</ul></section>`;
    document.getElementById("diagram-list-title").focus();
    return;
  }
  syncResultsHash();
  renderList();
}

// The fragment owns routed filters; preserve unrelated URL parameters.
function browseURL(hash) {
  const url = new URL(window.location.href);
  url.searchParams.delete("q");
  url.hash = hash;
  return url;
}

// Keep the current history entry aligned with visible filters before any record link
// adds a new entry. Both the local Back link and the browser Back restore it exactly.
function syncResultsHash() {
  // A control change commits the draft now, so the URL and the rows use the same query.
  const query = document.getElementById("q").value.trim();
  if (searchTimer !== undefined) {
    cancelPendingSearch();
    QUERY = query.toLowerCase();
    FILTERED_CACHE = null;
    PAGE = 0;
    refreshFacetCounts();
  }
  const params = new URLSearchParams();
  for (const [key, values] of Object.entries(SELECTED)) {
    for (const value of values) params.append(key, value);
  }
  for (const [key, value] of Object.entries(contentSelection)) params.set("content-" + key, value);
  if (query) params.set("q", query);
  if (SORT && SORT !== "id") params.set("sort", SORT);
  if (PAGE) params.set("page", String(PAGE));
  LAST_RESULTS_HASH = "#" + params.toString();
  const url = browseURL(LAST_RESULTS_HASH);
  if (window.location.hash === "#diagrams" || window.location.hash.startsWith("#record=")) {
    history.pushState(null, "", url);
    setCatalogueView(false);
  } else {
    history.replaceState(null, "", url);
  }
}

// Parse a facet deep-link hash into per-group value lists. Repeated keys
// accumulate, e.g. "#cat=A&cat=B" → { cat: ["A", "B"], … }.
function parseHashParams(h) {
  const out = { axis: [], src: [], cat: [], sta: [] };
  for (const [key, value] of new URLSearchParams((h || "").replace(/^#/, ""))) {
    if (Object.prototype.hasOwnProperty.call(out, key)) out[key].push(value);
  }
  return out;
}

// Apply parsed facet params to SELECTED and sync the sidebar checkboxes.
function applyHashFacets(params) {
  for (const k of Object.keys(SELECTED)) SELECTED[k] = new Set(params[k]);
  document.querySelectorAll("#facet-scroll .facet-item").forEach(item => {
    const el = item.querySelector("input[type=checkbox]");
    if (!el) return;
    const on = SELECTED[el.dataset.facet] && SELECTED[el.dataset.facet].has(el.value);
    el.checked = on;
    item.classList.toggle("is-selected", !!on);  // stays visible while collapsed
  });
  FILTERED_CACHE = null;
  PAGE = 0;
  updateActiveCount();
  refreshFacetCounts();
}

/* ------------------------------------------------------------------ */
/* Facet sidebar                                                      */
/* ------------------------------------------------------------------ */

function renderFacetSidebar() {
  const scroll = document.getElementById("facet-scroll");
  const parts = [];
  if (contentView) {
    parts.push(contentControls);
    parts.push('<p class="content-totals">Record content counts cover the full catalogue.</p>');
  }
  for (const grp of FACET_GROUPS) {
    const counts = FACETS.counts[grp.key] || {};
    const entries = Object.entries(counts);
    const rows = entries.map(([val, n]) => {
      const sel = SELECTED[grp.key] && SELECTED[grp.key].has(val);
      return `
      <label class="facet-item${sel ? " is-selected" : ""}">
        <input type="checkbox" data-facet="${grp.key}" value="${escapeAttr(val)}" ${sel ? "checked" : ""}/>
        <span class="name" title="${escapeAttr(val)}">${escapeHTML(val)}</span>
        <span class="count">${n.toLocaleString()}</span>
      </label>`;
    }).join("");
    // Groups start collapsed: only selected values show until "Show all".
    parts.push(`
      <div class="facet-group" data-key="${grp.key}">
        <h3 class="facet-head" role="button" tabindex="0" aria-expanded="false">
          <span>${escapeHTML(grp.label)}</span>
          <button class="facet-toggle" type="button" tabindex="-1">Show all (${entries.length})</button>
        </h3>
        <div class="facet-items">${rows}</div>
      </div>`);
  }
  parts.push(`
    <div class="facet-toolbar">
      <button id="clear-facets">Clear all</button>
      <span id="active-count" class="count"></span>
    </div>`);
  scroll.innerHTML = parts.join("");
  scroll.querySelectorAll("select[data-content-filter]").forEach(control => {
    control.addEventListener("change", () => {
      restoreContentControl(control, control.value);
      const selection = {...contentSelection};
      if (control.value) selection[control.dataset.contentFilter] = control.value;
      else delete selection[control.dataset.contentFilter];
      selectContent(selection);
      PAGE = 0;
      updateActiveCount();
      refreshFacetCounts();
      syncResultsHash();
      renderList();
    });
  });

  scroll.querySelectorAll("input[type=checkbox]").forEach(el => {
    el.addEventListener("change", () => {
      const facet = el.dataset.facet;
      const item = el.closest(".facet-item");
      if (el.checked) { SELECTED[facet].add(el.value); item.classList.add("is-selected"); }
      else            { SELECTED[facet].delete(el.value); item.classList.remove("is-selected"); }
      FILTERED_CACHE = null;
      PAGE = 0;
      updateActiveCount();
      refreshFacetCounts();
      syncResultsHash();
      renderList();
    });
  });
  scroll.querySelectorAll(".facet-head").forEach(h => {
    const toggle = () => setGroupExpanded(h.closest(".facet-group"),
                                          !h.closest(".facet-group").classList.contains("expanded"));
    h.addEventListener("click", e => { if (e.target.tagName !== "INPUT") toggle(); });
    h.addEventListener("keydown", e => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); }
    });
  });
  document.getElementById("clear-facets").addEventListener("click", () => {
    for (const k of Object.keys(SELECTED)) SELECTED[k].clear();
    selectContent({});
    scroll.querySelectorAll("select[data-content-filter]").forEach(el => restoreContentControl(el, ""));
    scroll.querySelectorAll(".facet-item").forEach(i => i.classList.remove("is-selected"));
    scroll.querySelectorAll("input[type=checkbox]").forEach(el => (el.checked = false));
    scroll.querySelectorAll(".facet-group").forEach(g => setGroupExpanded(g, false));
    FILTERED_CACHE = null;
    PAGE = 0;
    updateActiveCount();
    refreshFacetCounts();
    syncResultsHash();
    renderList();
  });
  updateActiveCount();
  refreshFacetCounts();
}

// Expand/collapse a facet group and sync its toggle button label.
function setGroupExpanded(group, open) {
  group.classList.toggle("expanded", open);
  const head = group.querySelector(".facet-head");
  const btn = group.querySelector(".facet-toggle");
  if (head) head.setAttribute("aria-expanded", open ? "true" : "false");
  if (btn) btn.textContent = open
    ? "Show less"
    : `Show all (${group.querySelectorAll(".facet-item:not(.is-empty)").length})`;
}

function updateActiveCount() {
  const n = Object.values(SELECTED).reduce((a, s) => a + s.size, Object.keys(contentSelection).length);
  const el = document.getElementById("active-count");
  el.textContent = n ? `${n} active` : "";
}

// Counts come from the build-time contingency cube in facets.json, which holds one
// row per observed (axis, cat, src, sta) combination -- so a selection's counts are
// an exact sum over 112-ish rows, independent of which shards happen to be loaded.
// This is deliberately neither of the two things it replaced: counts derived from
// the partially loaded RECORDS array hid valid choices after a narrow query (#544),
// and always-global counts offered dozens of clickable dead ends (#638).
//
// Without a usable cube -- an older facets.json, a corpus past MAX_CUBE_ROWS -- the
// global tallies still render, and the sidebar note says which of the two you are
// reading. It must never claim subset-aware counts while painting global ones.
function refreshFacetCounts() {
  const state = BrowseFacetCounts.sidebarState(
    selectedContentCube(), SELECTED, QUERY, FACETS.counts, Boolean(matchContent));

  document.querySelectorAll("#facet-scroll .facet-group").forEach(group => {
    const key = group.dataset.key;
    const c = state.counts[key] || {};
    let shown = 0;
    group.querySelectorAll(".facet-item").forEach(item => {
      const el = item.querySelector("input[type=checkbox]");
      if (!el) return;
      const n = c[el.value] || 0;
      const cnt = item.querySelector(".count");
      if (cnt) cnt.textContent = n.toLocaleString();
      const empty = BrowseFacetCounts.isDeadEnd(n, state.subsetAware, el.checked);
      item.classList.toggle("is-empty", empty);
      if (!empty) shown++;
    });
    const btn = group.querySelector(".facet-toggle");
    // Count what "Show all" would actually reveal, not what is in the DOM.
    if (btn && !group.classList.contains("expanded")) btn.textContent = `Show all (${shown})`;
  });

  describeFacetCounts(state.note);
}

// Paint the note that sidebarState derived alongside the counts, so the wording
// and the numbers can never describe different modes.
function describeFacetCounts(words) {
  const text = document.getElementById("facet-info-text");
  const icon = document.getElementById("facet-info-icon");
  if (!text) return;
  text.textContent = words.short;
  if (icon) icon.title = words.long;
}

/* ------------------------------------------------------------------ */
/* Inputs                                                             */
/* ------------------------------------------------------------------ */

function cancelPendingSearch() {
  clearTimeout(searchTimer);
  searchTimer = undefined;
}

function wireInputs() {
  const q = document.getElementById("q");
  window.addEventListener("hashchange", cancelPendingSearch);
  q.addEventListener("input", () => {
    cancelPendingSearch();
    searchTimer = setTimeout(() => {
      if (!q.value.trim() && window.location.hash === "#diagrams") return cancelPendingSearch();
      syncResultsHash();
      renderList();
    }, 120);
  });
  const sortEl = document.getElementById("sort");
  if (sortEl && sortEl.addEventListener) {
    sortEl.addEventListener("change", () => {
      SORT = sortEl.value || "id";
      FILTERED_CACHE = null;
      PAGE = 0;
      syncResultsHash();
      renderList();
    });
  }
}

/* ------------------------------------------------------------------ */
/* Filtering                                                          */
/* ------------------------------------------------------------------ */

function filterRecords() {
  if (FILTERED_CACHE) return FILTERED_CACHE;
  const qs = QUERY;
  const anyFacet = Object.values(SELECTED).some(s => s.size > 0);
  let out = RECORDS;
  if (matchContent) out = out.filter(record => matchContent(record.cf));
  if (anyFacet) {
    out = out.filter(r =>
      (!SELECTED.axis.size || SELECTED.axis.has(r.axis)) &&
      (!SELECTED.src.size  || SELECTED.src.has(r.src))   &&
      (!SELECTED.cat.size  || SELECTED.cat.has(r.cat))   &&
      (!SELECTED.sta.size  || SELECTED.sta.has(r.sta))
    );
  }
  if (qs) {
    out = out.filter(r =>
      (r.id && r.id.toLowerCase().includes(qs)) ||
      (r.label && r.label.toLowerCase().includes(qs)) ||
      (r.def && r.def.toLowerCase().includes(qs)) ||
      (r.syn && r.syn.some(name => name.toLowerCase().includes(qs))) ||
      (r.chem && r.chem.some(n => n.toLowerCase().includes(qs))) ||
      (r.chemx && r.chemx.some(n => n.toLowerCase().includes(qs)))
    );
  }
  if (SORT === "id" && matchContent) {
    out = out.slice().sort((a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  } else if (SORT && SORT !== "id") {
    out = out.slice().sort((a, b) => {
      if (SORT === "label") return String(a.label || a.id || "").localeCompare(String(b.label || b.id || ""));
      if (SORT === "label-desc") return String(b.label || b.id || "").localeCompare(String(a.label || a.id || ""));
      if (SORT === "axis") return String(a.axis || "").localeCompare(String(b.axis || "")) || String(a.cat || "").localeCompare(String(b.cat || "")) || String(a.id || "").localeCompare(String(b.id || ""));
      if (SORT === "source") return String(a.src || "").localeCompare(String(b.src || "")) || String(a.id || "").localeCompare(String(b.id || ""));
      return String(a.id || "").localeCompare(String(b.id || ""));
    });
  }
  FILTERED_CACHE = out;
  return out;
}

/* ------------------------------------------------------------------ */
/* List view                                                          */
/* ------------------------------------------------------------------ */

// For an identifier-sorted content selection, the cube already supplies the
// full result count. A shard whose smallest ID follows this page's last match
// cannot contribute to the page. Fetch other sort orders or text searches in full.
async function loadContentPage(need, total, isCurrent) {
  const cutoffIndex = Math.min(total, (PAGE + 1) * PAGE_SIZE) - 1;
  if (cutoffIndex < 0) return;
  const required = new Set(need);
  const remaining = SHARD_MANIFEST.filter(s => required.has(s.file) && !LOADED_SHARDS.has(s.file))
    .sort((a, b) => a.firstId < b.firstId ? -1 : a.firstId > b.firstId ? 1 : 0);
  for (const shard of remaining) {
    if (!isCurrent() || unavailableContentSelection()) return;
    const known = filterRecords();
    if (known.length === total || (known[cutoffIndex] && known[cutoffIndex].id < shard.firstId)) break;
    await loadShards([shard.file]);
  }
}

function announceListCount(message) {
  const status = document.getElementById("content-results-status");
  if (status) status.textContent = message;
}

async function renderList() {
  announceListCount("");
  document.title = "Browse — ProteinTraitsMech";
  const generation = ++LIST_RENDER_GENERATION;
  const hash = window.location.hash;
  const isCurrent = () => generation === LIST_RENDER_GENERATION && window.location.hash === hash;
  const results = document.getElementById("results");
  if (unavailableContentSelection()) return renderUnavailableContent(results);
  const need = neededShards();
  const hasSelection = QUERY || matchContent || Object.values(SELECTED).some(values => values.size > 0);

  // Landing: nothing selected and no query — don't bulk-load the corpus; the
  // facet panel (global counts) is already shown, so prompt the user to pick.
  if (need.length === 0 && !hasSelection) {
    const axisCounts = (FACETS.counts && FACETS.counts.axis) || {};
    const cards = Object.entries(axisCounts).sort((a, b) => b[1] - a[1])
      .map(([a, n]) => `<a class="axis-card" href="#axis=${encodeURIComponent(a)}">
        <strong>${n.toLocaleString()}</strong><span>${escapeHTML(a)}</span></a>`).join("");
    results.innerHTML = `<div class="landing">
      <p><strong>${FACETS.total.toLocaleString()} trait records.</strong>
      Choose a record-content filter, axis, category or source, or search to load records.
      (Records are loaded from filter-aware shards on demand.)</p>
      <div class="axis-cards">${cards}</div></div>`;
    return;
  }

  // Load only shards intersecting every active facet; show a spinner while fetching.
  const missing = need.filter(file => !LOADED_SHARDS.has(file));
  const cube = !QUERY && matchContent && SORT === "id" && SHARD_MANIFEST.every(shard => shard.firstId)
    ? selectedContentCube() : null;
  const exactTotal = cube ? BrowseFacetCounts.matchingTotal(cube, SELECTED) : null;
  if (exactTotal !== null) PAGE = Math.min(PAGE, Math.max(0, Math.ceil(exactTotal / PAGE_SIZE) - 1));
  if (missing.length) {
    const loading = exactTotal !== null ? "Loading matching records…"
      : `Loading ${missing.length} shard${missing.length === 1 ? "" : "s"}…`;
    results.innerHTML = `<div class="empty">${loading}</div>`;
    try {
      if (exactTotal !== null) await loadContentPage(need, exactTotal, isCurrent);
      else await loadShards(need);
    } catch (error) {
      if (!isCurrent()) return;
      return renderShardLoadFailure(error);
    }
    if (!isCurrent()) return;
    if (unavailableContentSelection()) return renderUnavailableContent(results);
    refreshFacetCounts();
  }

  const list = filterRecords();
  const total = exactTotal ?? list.length;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  if (PAGE >= pages) PAGE = pages - 1;
  const slice = list.slice(PAGE * PAGE_SIZE, (PAGE + 1) * PAGE_SIZE);

  const header = `
    <div class="results-header">
      <div class="summary">
        ${total.toLocaleString()} record${total === 1 ? "" : "s"}
        ${hasSelection ? "· filtered" : ""}
      </div>
      <div class="paging">
        <button ${PAGE === 0 ? "disabled" : ""} onclick="_go(-1)">‹ Prev</button>
        <span>Page ${PAGE + 1} / ${pages}</span>
        <button ${PAGE >= pages - 1 ? "disabled" : ""} onclick="_go(1)">Next ›</button>
      </div>
    </div>`;
  announceListCount(total.toLocaleString() + " matching records. Page " + (PAGE + 1) + " of " + pages + ".");

  if (total === 0) {
    results.innerHTML = header + `<div class="empty">No records match. Clear filters or the search box.</div>`;
    return;
  }

  // Each pill is its own facet-filter link (#axis=/#cat=/#src=/#sta=), NOT a
  // span inside the card's record anchor — so clicking a badge filters by it
  // instead of all four just opening the record.
  const facetPill = (key, val, cls) => val
    ? `<a class="pill${cls ? " " + cls : ""}" href="#${key}=${encodeURIComponent(val)}" title="filter: ${escapeAttr(val)}">${escapeHTML(val)}</a>`
    : "";
  const cards = slice.map(r => `
    <div class="card">
      <a class="card-main" href="#record=${encodeURIComponent(r.id)}">
        <div class="cid">${identifierHTML(r.id)}</div>
        <h3>${escapeHTML(r.label)}</h3>
        ${contentView ? contentView.strip(r.cf) : ""}
        <p>${escapeHTML(r.def || "")}</p>
      </a>
      <div class="pills">
        ${facetPill("axis", r.axis, "axis")}
        ${facetPill("cat", r.cat, "")}
        ${facetPill("src", r.src, "src")}
        ${facetPill("sta", r.sta, "sta")}
      </div>
    </div>`).join("");

  const legend = contentView ? contentView.legend() : "";
  results.innerHTML = header + legend + `<div class="grid">${cards}</div>` + header;
}

// Called by inline paging buttons.
window._go = function (delta) {
  PAGE += delta;
  syncResultsHash();
  renderList();
  window.scrollTo({ top: 0, behavior: "smooth" });
};

function resultsBreadcrumb() {
  const label = LAST_RESULTS_HASH === "#diagrams" ? "back to catalytic diagrams" : "back to results";
  return `<a href="${escapeAttr(LAST_RESULTS_HASH)}">← ${label}</a>`;
}

// Loading replaces the focused catalogue link. Keep focus on the new result
// unless the visitor already moved to another control.
function focusFromDiagramCatalogue(id) {
  if (LAST_RESULTS_HASH === "#diagrams" && document.activeElement === document.body)
    document.getElementById(id).focus();
}

function renderShardLoadFailure(error) {
  const isRecord = window.location.hash.startsWith("#record=");
  if (isRecord) document.title = "Record unavailable — ProteinTraitsMech";
  document.getElementById("results").innerHTML =
    (isRecord ? `<div class="breadcrumb">${resultsBreadcrumb()}</div>` : "") +
    `<div class="empty" role="alert">Records could not be loaded. Please try again. ` +
    `<button id="retry-shard-load" onclick="_retryShardLoad()">Retry</button></div>`;
  if (isRecord) focusFromDiagramCatalogue("retry-shard-load");
}

window._retryShardLoad = function () {
  cancelPendingSearch(); // Retry the current URL, discarding any uncommitted input.
  route();
};

/* ------------------------------------------------------------------ */
/* Detail view                                                        */
/* ------------------------------------------------------------------ */

async function renderDetail(r) {
  const recordHash = window.location.hash;
  const results = document.getElementById("results");
  // Detail-only fields (full definition, path, parents, xrefs, mapped assocs,
  // chemistry, examples + sequences, pattern) live in a lazy per-record detail
  // sidecar to keep the upfront list/facet payload small. Fetch + merge before
  // rendering; bail if the user navigated away meanwhile.
  let unsupportedGzip = false;
  if (!r._dl) {
    try { await loadDetail(r); } catch (error) { unsupportedGzip = error.message === GZIP_UNAVAILABLE; }
    if (window.location.hash !== recordHash) return;
  }
  let graphsFailed = false;
  try { await loadGraphs(r); } catch (_) { graphsFailed = true; }
  if (window.location.hash !== recordHash) return;
  await loadNeighbors(r);
  if (window.location.hash !== recordHash) return;
  // Labels for every id rendered below (`<CURIE> — <label>`); one cached fetch.
  let labelsFailed = false;
  try { await loadLabels(); } catch (_) { labelsFailed = true; }
  if (window.location.hash !== recordHash) return;
  // Semantic neighbors: [neighbor_id, cosine] → internal record links.
  const relatedHtml = (r._nb || []).length
    ? `<ul class="xref-list">
        ${r._nb.map(([nid, sc]) =>
          `<li><a href="#record=${encodeURIComponent(nid)}">${identifierHTML(nid)}</a>${labelSuffix(nid)}`
          + ` <span class="map-src">${(sc).toFixed(2)}</span></li>`).join("")}
       </ul>`
    : "";
  const rawYamlLink = REPO_RAW + (r.path || "");
  const tigrfamsNotice = /^NCBIfam:TIGR\d+$/.test(r.id)
    ? `<a href="${REPO_RAW}docs/tigrfams-attribution.md">TIGRFAMs attribution in earlier releases</a>`
    : "";
  const xrefsHtml = (r.xr || []).length
    ? `<ul class="xref-list">
        ${r.xr.map(x => `<li>${curieLink(x)}</li>`).join("")}
       </ul>`
    : (r._dl ? "<em>none recorded</em>" : "<em>Unavailable until record details load.</em>");
  // Mapping-derived cross-references: [object, mapping_source] pairs, shown
  // with their provenance so they read distinctly from source-direct xrefs.
  const mappedHtml = (r.mx || []).length
    ? `<ul class="xref-list">
        ${r.mx.map(([obj, src, pred]) =>
          `<li>${curieLink(obj)} <span class="map-src">${pred ? escapeHTML(pred.replace("biolink:", "")) + " · " : ""}via ${escapeHTML(src || "mapping")}</span></li>`
        ).join("")}
       </ul>`
    : "";

  // Cross-source equivalence (biolink:close_match) from the InterPro member-DB
  // integration overlay — [object, predicate, relation_source] triples, linked
  // both ways (an InterPro entry lists its member signatures and vice-versa).
  const eqHtml = (r.eq || []).length
    ? `<ul class="xref-list">
        ${r.eq.map(([obj, pred, src]) =>
          `<li>${curieLink(obj)} <span class="map-src">${escapeHTML((pred || "biolink:close_match").replace("biolink:", ""))} · via ${escapeHTML(src || "mapping")}</span></li>`
        ).join("")}
       </ul>`
    : "";

  const ssRow = (r.ss || []).length
    ? row("Secondary structure (topology)",
          `<dd class="pre">${escapeHTML(r.ss.filter(Boolean).join("  ·  "))}</dd>`, true)
    : "";
  const geoRow = (r.geo || []).length
    ? row("Structure representative",
          `<dd>${r.geo.map(g => curieLink(g)).join(", ")}</dd>`, true)
    : "";

  const patternRow = r.pat
    ? row("Sequence pattern", `<dd class="pre">${escapeHTML(r.pat)}</dd>`, true)
    : "";

  const residueRow = r.rs
    ? row(`Residue sequence (${r.rs.length} aa)`,
          `<dd class="pre">${escapeHTML(r.rs)}</dd>`, true)
    : "";

  const parents = [...new Map((r.pt || []).map(parent => {
    const pair = Array.isArray(parent) ? parent : [parent, "biolink:subclass_of"];
    return [JSON.stringify([pair[0], pair[1] || "biolink:subclass_of"]), parent];
  })).values()];
  const parentHtml = parents.length
    ? `<ul class="xref-list">
        ${parents.map(x => {
          const [cur, pred] = Array.isArray(x) ? x : [x, null];
          const rel = pred && pred !== "biolink:subclass_of"
            ? ` <span class="map-src">${escapeHTML(pred.replace("biolink:", ""))}</span>` : "";
          return `<li>${localTraitLink(cur)}${rel}</li>`;
        }).join("")}
       </ul>`
    : "";
  const parentRow = parentHtml
    ? row("Parent traits", `<dd>${parentHtml}</dd>`, true)
    : "";

  const examples = r.ex || [];
  // Sequences ride inside each example in the detail sidecar (already loaded
  // above), so examples render fully in one pass — no second lazy fetch.
  const examplesHtml = examples.length
    ? `<ul class="ex-list" id="ex-list">${examples.map(e => renderExample(e, false)).join("")}</ul>`
    : "";
  const examplesRow = examplesHtml
    ? row(`Example proteins (${examples.length})`,
          `<dd>${examplesHtml}</dd>`, true)
    : "";

  results.innerHTML = `
    <div class="detail">
      <div class="breadcrumb">${resultsBreadcrumb()}</div>
      <h1 id="record-title" tabindex="-1">${escapeHTML(r.label)}</h1>
      <div class="cid">${identifierHTML(r.id)}</div>
      <p>${sourceEntry(r.id)}</p>
      ${unsupportedGzip ? `<p role="alert">${GZIP_UNAVAILABLE}</p>` : !r._dl ? '<p role="alert">Record details could not be loaded. Evidence, examples and other supplemental fields are unavailable. <button onclick="_retrySupplement()">Retry details</button></p>' : ""}
      ${graphsFailed ? '<p role="alert">Causal graphs could not be loaded. <button onclick="_retrySupplement()">Retry graphs</button>, or use the repository YAML source below.</p>' : ""}
      ${labelsFailed ? '<p role="alert">Reference labels could not be loaded. Identifiers remain available. <button onclick="_retrySupplement()">Retry labels</button></p>' : ""}
      <div class="pills">
        ${r.axis ? `<span class="pill axis">${escapeHTML(r.axis)}</span>` : ""}
        ${r.cat  ? `<span class="pill">${escapeHTML(r.cat)}</span>`      : ""}
        ${r.src  ? `<span class="pill src">${escapeHTML(r.src)}</span>`  : ""}
        ${r.sta  ? `<span class="pill sta">${escapeHTML(r.sta)}</span>`  : ""}
      </div>
      <dl>
        ${row("Definition", `<dd>${escapeHTML(r.def || "—")}</dd>`, true)}
        ${row("Axis", `<dd>${escapeHTML(r.axis || "")}</dd>`, true)}
        ${row("Category", `<dd>${escapeHTML(r.cat  || "")}</dd>`, true)}
        ${row("Source", `<dd>${escapeHTML(r.src   || "")}</dd>`, true)}
        ${r.license ? row("Source license", `<dd>${escapeHTML(r.license)}</dd>`, true) : ""}
        ${r.source_attribution ? row("Source attribution", `<dd>${escapeHTML(r.source_attribution)} ${tigrfamsNotice}</dd>`, true) : ""}
        ${row("Status", `<dd>${escapeHTML(r.sta   || "")}</dd>`, true)}
        ${(r.syn || []).length ? row("Synonyms", `<dd>${r.syn.map(escapeHTML).join("; ")}</dd>`, true) : ""}
        ${ssRow}
        ${geoRow}
        ${patternRow}
        ${residueRow}
        ${parentRow}
        ${examplesRow}
        ${(r.defs || []).length ? row("Definitions", `<dd>${
          r.defs.map(d => `<b>${escapeHTML((d[0] || "").toLowerCase())}</b>: ${escapeHTML(d[1] || "")}${d[2] ? ` <span class="map-src">${escapeHTML(d[2])}</span>` : ""}`).join("<br>")
        }</dd>`, true) : ""}
        ${r.escope ? row("Evolutionary scope", `<dd>${
          [r.escope.taxon_scope && escapeHTML(r.escope.taxon_scope) + (r.escope.taxon_rank ? ` (${escapeHTML(r.escope.taxon_rank)})` : ""),
           (r.escope.min_prevalence != null || r.escope.max_prevalence != null) && `prevalence ${r.escope.min_prevalence ?? "?"}–${r.escope.max_prevalence ?? "?"}`,
           r.escope.definition_method && escapeHTML(r.escope.definition_method),
           r.escope.conservation_metric && escapeHTML(r.escope.conservation_metric),
           r.escope.orthology_basis && escapeHTML(r.escope.orthology_basis)].filter(Boolean).join(" · ") || "—"
        }</dd>`, true) : ""}
        ${uniprotMembersUrl(r.id)
          ? row("UniProt members",
                `<dd><a href="${escapeAttr(uniprotMembersUrl(r.id))}" target="_blank" rel="noopener">all proteins carrying ${escapeHTML(r.id)} ↗</a></dd>`, true)
          : ""}
        ${row("Cross-references", `<dd>${xrefsHtml}</dd>`, true)}
        ${mappedHtml ? row("Mapped associations", `<dd>${mappedHtml}</dd>`, true) : ""}
        ${eqHtml ? row("Equivalent entries", `<dd>${eqHtml}</dd>`, true) : ""}
        ${relatedHtml ? row("Related traits (semantic)", `<dd>${relatedHtml}</dd>`, true) : ""}
        ${(r.cp || []).length ? row("Chemistry", `<dd id="chem-list">${chemistryHtml(r)}</dd>`, true) : ""}
        ${r.affinities?.length ? row("Experimental binding affinity",
          `<dd>${r.affinities.map(affinityHtml).join("")}</dd>`, true) : ""}
        ${(r.chemx || []).length ? row("Chemistry (via mappings)", `<dd>${r.chemx.map(escapeHTML).join(", ")}</dd>`, true) : ""}
        ${(r.ev || []).length ? row(`Evidence (${r.ev.length})`, `<dd>${
          r.ev.map(e => `${curieLink(e[0])}${e[1] ? ` <span class="map-src">${escapeHTML(e[1])}</span>` : ""}`).join("<br>")
        }</dd>`, true) : ""}
        ${row("Detection methods", `<dd id="method-list">${METHODS ? (methodsHtml(r) || "<em>—</em>") : "<em>loading…</em>"}</dd>`, true)}
        ${(r.cg || []).length ? row("Causal graphs", `<dd>${recordCausalGraphs(r)}</dd>`, true) : ""}
        ${(r.history || []).length ? row("Curation history", `<dd>${structuredData(r.history)}</dd>`, true) : ""}
        ${r.path ? row("Repository YAML source", `<dd><a href="${escapeAttr(rawYamlLink)}" target="_blank" rel="noopener"><code>${identifierHTML(r.path)}</code></a></dd>`, true) : ""}
      </dl>
    </div>`;
  document.title = r.label + " — ProteinTraitsMech";
  focusFromDiagramCatalogue("record-title");
  // Enrich the chemistry row with names/formulae/InChIKeys once the ChEBI
  // sidecar loads (the row already shows linked ChEBI ids + roles).
  if ((r.cp || []).length && !CHEBI) {
    loadChebi().then(() => {
      if (window.location.hash === recordHash) {
        const dd = document.getElementById("chem-list");
        if (dd) dd.innerHTML = chemistryHtml(r);
      }
    });
  }
  // Fill the detection-methods row once the (small) methods catalogue loads —
  // resolved from the record's source + category, not stored per-record.
  loadMethods().then(() => {
    if (window.location.hash === recordHash) {
      const dd = document.getElementById("method-list");
      if (dd) dd.innerHTML = methodsHtml(r) || "<em>— (no catalogued method for this source/category)</em>";
    }
  }).catch(() => {
    if (window.location.hash !== recordHash) return;
    const dd = document.getElementById("method-list");
    if (dd) dd.innerHTML = '<span role="alert">Detection methods could not be loaded.</span> <button onclick="_retrySupplement()">Retry methods</button>';
  });
}

window._retrySupplement = () => route();

function affinityHtml(measurement) {
  const {metric, relation, value, unit, uncertainty, replicates, method, interpretation,
         target_protein_id, partner_id, target_material, partner_material,
         evidence, source_locator, ...context} = measurement;
  const units = {MOLAR: "M", MILLIMOLAR: "mM", MICROMOLAR: "µM",
                 NANOMOLAR: "nM", PICOMOLAR: "pM", FEMTOMOLAR: "fM"};
  const reciprocal = unit.startsWith("PER_");
  const symbol = units[unit.replace(/^PER_/, "")] + (reciprocal ? "⁻¹" : "");
  const comparator = {EQUAL: "=", APPROXIMATE: "≈", LT: "<", LE: "≤", GT: ">", GE: "≥"}[relation];
  let error = "", statistic = "";
  if (uncertainty?.value != null) {
    if (/^(SD|SE|SEM|standard deviation|standard error(?: of the mean)?)$/i.test(uncertainty.kind.trim())) {
      error = ` ± ${uncertainty.value}`;
      statistic = ` (${uncertainty.kind})`;
    } else {
      statistic = ` (${uncertainty.kind} ${uncertainty.value} ${symbol})`;
    }
  } else if (uncertainty) {
    const {kind, lower, upper} = uncertainty;
    const bounds = lower == null ? `upper ${upper}` :
      upper == null ? `lower ${lower}` : `${lower}–${upper}`;
    statistic = ` (${kind} ${bounds} ${symbol})`;
  }
  const qualifier = {APPARENT: "Apparent ", INTRINSIC: "Intrinsic "}[interpretation] || "";
  const result = `${qualifier}${metric} ${comparator} ${value}${error} ${symbol}${statistic}`;
  const details = {...context};
  if (uncertainty) details.uncertainty = {...uncertainty, unit: symbol};
  if (replicates != null) details.replicates = replicates;
  const reference = /^https?:\/\//i.test(evidence.reference)
    ? `<a href="${escapeAttr(evidence.reference)}" target="_blank" rel="noopener">${escapeHTML(evidence.reference)}</a>`
    : curieLink(evidence.reference);
  return `<details><summary>${escapeHTML(result)} · ${escapeHTML(method)}<br>
    ${escapeHTML(target_material)} / ${escapeHTML(partner_material)}</summary>
    <p>${curieLink(target_protein_id)} · ${curieLink(partner_id)}</p>
    ${structuredData(details)}
    <p>${reference} · ${escapeHTML(source_locator)}</p>
    ${evidence.notes ? `<p>${escapeHTML(evidence.notes)}</p>` : ""}
    ${evidence.snippet ? `<blockquote>${escapeHTML(evidence.snippet)}</blockquote>` : ""}</details>`;
}

// Render all source fields, including nested edge evidence, without inventing relations.
function structuredData(value) {
  if (Array.isArray(value)) return `<ol>${value.map(item => `<li>${structuredData(item)}</li>`).join("")}</ol>`;
  if (value && typeof value === "object") return `<dl class="structured-data">${Object.entries(value).map(([key, item]) =>
    `<div><dt>${escapeHTML(key.replace(/_/g, " "))}</dt><dd>${structuredData(item)}</dd></div>`).join("")}</dl>`;
  return escapeHTML(value);
}

// Catalogue records with a reviewed catalytic diagram; all records retain their source fields.
const diagramTraits = new Map([
  ["MCSA:613", "deoxyribose-phosphate aldolase"],
  ["MCSA:578", "ferrochelatase"],
  ["MCSA:1", "glutamate racemase"],
  ["MCSA:785", "phosphoglycerate dehydrogenase"],
  ["MCSA:40", "phosphoglycerate kinase"],
  ["MCSA:645", "rhamnulose-1-phosphate aldolase"],
  ["MCSA:324", "triosephosphate isomerase"],
]);

function recordCausalGraphs(record) {
  if (!diagramTraits.has(record.id)) return structuredData(record.cg);
  return record.cg.map((graph, index) =>
    graph?.graph_id === "catalysis" ? causalGraphFigure(graph, index) : structuredData(graph)).join("");
}

function causalGraphFigure(graph, index) {
  const nodes = graph?.nodes;
  const edges = graph?.edges;
  const raw = structuredData(graph);
  if (!Array.isArray(nodes) || !nodes.length || !Array.isArray(edges)) return raw;

  // Use the record's IDs for lookups only. Imported labels and IDs never become SVG IDs.
  const positions = new Map();
  let height = 10;
  for (const node of nodes) {
    if (typeof node?.node_id !== "string" || !node.node_id || positions.has(node.node_id)) return raw;
    const label = String(node.label || node.node_id);
    const lines = label.trim().replace(/\s+/gu, " ").match(/.{1,24}(?:\s|$)|.{1,24}/gu) || [label];
    const rowHeight = Math.max(38, lines.length * 16 + 12);
    positions.set(node.node_id, {label, lines, y: height + rowHeight / 2});
    height += rowHeight;
  }
  if (edges.some(edge => !positions.has(edge?.subject) || !positions.has(edge?.object) || !edge.predicate)) return raw;

  const title = escapeHTML(graph.title || graph.graph_id || `Graph ${index + 1}`);
  const marker = `causal-arrow-${index}`;
  const nodeX = 212;
  const labels = [...positions.values()].map(({label, lines, y}) => {
    const firstLine = y - (lines.length - 1) * 8 + 4;
    const spans = lines.map((line, i) => `<tspan x="${nodeX - 12}" y="${firstLine + i * 16}">${escapeHTML(line.trim())}</tspan>`).join("");
    return `<g class="causal-node"><title>${escapeHTML(label)}</title><text text-anchor="end">${spans}</text><circle cx="${nodeX}" cy="${y}" r="5"/></g>`;
  }).join("");

  // Each relation has its own arc. Separate ports keep self-loops and reverse edges visible.
  const relations = edges.map((edge, i) => {
    const source = positions.get(edge.subject);
    const target = positions.get(edge.object);
    const description = [source.label, edge.predicate, target.label].map(escapeHTML).join(" → ");
    const x = nodeX + 4;
    const reach = 32 + 32 * i;
    const start = source.y - 4;
    const end = target.y + 4;
    const loop = edge.subject === edge.object ? 16 : 0;
    const path = `M ${x} ${start} C ${x + reach} ${start - loop} ${x + reach} ${end + loop} ${x} ${end}`;
    const arc = `<g class="causal-edge"><title>${description}</title><path d="${path}" marker-end="url(#${marker})"/><text x="${x + reach * 0.75}" y="${(start + end) / 2 + 4}" text-anchor="middle">${i + 1}</text></g>`;
    return {arc, description};
  });
  const width = nodeX + 30 + relations.length * 24;
  const svg = `<svg class="causal-diagram" role="img" aria-labelledby="causal-title-${index}" width="${width}" height="${height + 10}">
    <title id="causal-title-${index}">${title}. ${nodes.length} nodes, ${edges.length} directed relationships.</title>
    <defs><marker id="${marker}" viewBox="0 0 8 8" refX="8" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0 L8 4 L0 8 Z"/></marker></defs>
    ${relations.map(relation => relation.arc).join("")}${labels}</svg>`;
  const key = relations.length ? `<ol class="causal-key" aria-label="Directed relationships">${relations.map(relation => `<li>${relation.description}</li>`).join("")}</ol>` : "";
  return `<figure class="causal-figure"><figcaption>${title}</figcaption>
    <div class="causal-scroll" tabindex="0" role="region" aria-label="Diagram for ${title}">${svg}</div>
    ${key}<details><summary>Graph data and evidence</summary>${raw}</details></figure>`;
}

function localTraitLink(id) {
  const known = ID_INDEX.has(id) || (LABELS && Object.prototype.hasOwnProperty.call(LABELS, id));
  return known ? `<a href="#record=${encodeURIComponent(id)}">${identifierHTML(id)}</a>${labelSuffix(id)}` : curieLink(id);
}
function sourceUrl(curie) {
  const index = (curie || "").indexOf(":");
  if (index < 0) return null;
  const prefix = curie.slice(0, index), local = curie.slice(index + 1);
  if (prefix === "PDB" && !/^[0-9][A-Za-z0-9]{3}$/.test(local) && !/^pdb_[A-Za-z0-9]{8}$/.test(local)) return null;
  if (prefix === "DOI") return PREFIXES.DOI + encodeURIComponent(local).replaceAll("%2F", "/");
  return PREFIXES[prefix] ? PREFIXES[prefix] + encodeURIComponent(local) : null;
}
// Break only at ID and path separators. Copying still gives the original text.
function identifierHTML(id) {
  return escapeHTML(id).replace(/[:_/]/g, "$&<wbr>");
}

function sourceEntry(id) {
  const url = sourceUrl(id);
  return url ? `<a href="${escapeAttr(url)}" target="_blank" rel="noopener">Source database entry: ${identifierHTML(id)} ↗</a>`
    : `<span class="map-src">Source entry link unavailable for ${identifierHTML(id)}${id.startsWith("SCOP:") ? " (legacy SCOPe identifier)" : ""}.</span>`;
}

// Methods catalogue (data/methods.json): how a trait is detected/predicted,
// keyed by_source + by_category. Loaded once on first detail view, cached.
let METHODS = null;
let METHODS_PROMISE = null;
function loadMethods() {
  if (!METHODS_PROMISE) {
    METHODS_PROMISE = fetchJSON("data/methods.json")
      .then(j => { METHODS = j; return j; })
      .catch(error => { METHODS_PROMISE = null; throw error; });
  }
  return METHODS_PROMISE;
}

// A record's detection methods = record-specific ∪ source-specific ∪
// category-generic (the common-parent feature), de-duplicated by name.
function methodsHtml(r) {
  if (!r) return "";
  const br = Array.isArray(r.dm) ? r.dm : [];
  if (!METHODS && !br.length) return "";
  const bs = (METHODS && METHODS.by_source && METHODS.by_source[r.src]) || [];
  const bc = (METHODS && METHODS.by_category && METHODS.by_category[r.cat]) || [];
  const localId = r.id && r.id.includes(":") ? r.id.slice(r.id.indexOf(":") + 1) : (r.id || "{id}");
  const firstPat = typeof r.pat === "string" && r.pat
    ? r.pat
    : (Array.isArray(r.pat) && r.pat[0] ? String(r.pat[0]) : null);
  const seen = new Set();
  const items = [];
  for (const [group, list] of [["record", br], ["source", bs], ["category", bc]]) {
    for (const m of list) {
      if (!m || seen.has(m.name)) continue;
      seen.add(m.name);
      const mType = m.method_type || m.type || "";
      const mEdam = m.edam || m.edam_operation || "";
      const mEco = m.eco || m.evidence_code || "";
      const mRef = m.ref || m.reference || "";
      let recipe = m.recipe || "";
      if (recipe) {
        if (r.id) recipe = recipe.replace(/\{curie\}/g, r.id).replace(/\{id\}/g, localId);
        if (firstPat) recipe = recipe.replace(/<Regex>/g, firstPat).replace(/\{pat\}/g, firstPat);
      }
      const toolLink = m.tool && m.tool.startsWith("biotools:")
        ? `<a href="${escapeAttr("https://bio.tools/" + encodeURIComponent(m.tool.slice(9)))}" target="_blank" rel="noopener">${escapeHTML(m.tool.slice(9))}</a>`
        : (m.tool && /^https?:\/\//i.test(m.tool)
          ? `<a href="${escapeAttr(m.tool)}" target="_blank" rel="noopener">tool</a>`
          : (m.tool ? `<span class="map-src">${escapeHTML(m.tool)}</span>` : ""));
      const grounding = [mEdam, mEco].filter(Boolean).map(escapeHTML).join(" · ");
      items.push(`<li>
        <strong>${escapeHTML(m.name)}</strong>
        <span class="map-src">${escapeHTML(mType.toLowerCase().replace(/_/g, " "))} · ${group}</span>
        ${toolLink ? " · " + toolLink : ""}
        ${mRef ? " · " + curieLink(mRef) : ""}
        ${recipe ? `<div class="pre" style="margin:.25rem 0 0">${escapeHTML(recipe)}</div>` : ""}
        ${grounding ? `<div class="map-src">${grounding}</div>` : ""}
      </li>`);
    }
  }
  return items.length ? `<ul class="xref-list">${items.join("")}</ul>` : "";
}

// ChEBI sidecar (data/chebi.json): CHEBI id → {name, formula, inchikey}. One
// small (~2 MB) file, fetched once on first chemistry view and cached, so
// formula / InChIKey / canonical name aren't duplicated onto every record.
let CHEBI = null;
let CHEBI_PROMISE = null;
function loadChebi() {
  if (!CHEBI_PROMISE) {
    CHEBI_PROMISE = fetch("data/chebi.json")
      .then(res => (res.ok ? res.json() : {}))
      .then(j => { CHEBI = j; return j; })
      .catch(() => { CHEBI = {}; return {}; });
  }
  return CHEBI_PROMISE;
}

// id → label sidecar (data/labels.json): every corpus record's label, so any id
// the detail view renders shows as `<CURIE> — <label>`. ~4 MB gzipped, fetched
// once on first detail view and cached (independent of lazy record-shard loading).
let LABELS = null;
let LABELS_PROMISE = null;
function loadLabels() {
  if (!LABELS_PROMISE) {
    LABELS_PROMISE = fetchJSON("data/labels.json")
      .then(j => { LABELS = j; return j; })
      .catch(error => { LABELS_PROMISE = null; throw error; });
  }
  return LABELS_PROMISE;
}
// Resolve an id/CURIE to its label — from the labels map, the loaded record
// index, or the ChEBI sidecar. "" when no label is known.
function labelFor(curie) {
  if (LABELS && LABELS[curie]) return LABELS[curie];
  const rec = ID_INDEX.get(curie);
  if (rec && rec.label && rec.label !== curie) return rec.label;
  if (curie.startsWith("CHEBI:") && CHEBI && CHEBI[curie]) {
    const n = CHEBI[curie];
    return (typeof n === "string" ? n : (n && n.name)) || "";
  }
  return "";
}
// " — <label>" HTML suffix for an id, or "" when no label is known.
function labelSuffix(curie) {
  const l = labelFor(curie);
  return l && l !== curie ? ` <span class="curie-label">— ${escapeHTML(l)}</span>` : "";
}

const ROLE_LABEL = {
  SUBSTRATE: "substrate", PRODUCT: "product",
  SUBSTRATE_OR_PRODUCT: "substrate/product", COFACTOR: "cofactor",
  TRANSPORTED: "transported", INHIBITOR: "inhibitor",
};

// One chemistry participant row. Uses the ChEBI sidecar when loaded (name +
// formula + InChIKey); degrades to just the linked ChEBI id + role otherwise.
function chemistryHtml(r) {
  const cps = r.cp || [];
  if (!cps.length) return "";
  return `<ul class="xref-list">
    ${cps.map(([id, role]) => {
      const info = (CHEBI && CHEBI[id]) || null;
      const name = info && info.name ? ` ${escapeHTML(info.name)}` : "";
      const formula = info && info.formula
        ? ` <span class="map-src">${escapeHTML(info.formula)}</span>` : "";
      const ik = info && info.inchikey
        ? ` <span class="map-src">${escapeHTML(info.inchikey)}</span>` : "";
      const rl = ROLE_LABEL[role] || (role || "").toLowerCase();
      return `<li>${curieLink(id)}${name}${formula}${ik}` +
             `${rl ? ` <span class="map-src">— ${escapeHTML(rl)}</span>` : ""}</li>`;
    }).join("")}
   </ul>`;
}

// Detail sidecars are bucketed: r.df is a bucket path (e.g. "detail/023.json.gz")
// holding {record_id: detail} for ~780 records. Everything the list/facet views
// don't need (full definition, path, parents, xrefs, mapped assocs, chemistry,
// examples + their sequences, pattern) lives here so the upfront payload stays
// lean. Cache each bucket's fetch so opening several records in the same bucket
// costs one request.
const DETAIL_CACHE = new Map();
function fetchDetailBucket(file) {
  if (!DETAIL_CACHE.has(file)) {
    DETAIL_CACHE.set(file,
      fetchJSON("data/" + file)
        .catch(error => { DETAIL_CACHE.delete(file); throw error; }));
  }
  return DETAIL_CACHE.get(file);
}

// Merge a record's detail sidecar into the record object (once). Degrades
// gracefully: on any failure the lean fields (label, short def, pills) still
// render.
async function loadDetail(r) {
  if (r._dl) return;
  if (!r.df) { r._dl = true; return; }
  const bucket = await fetchDetailBucket(r.df);
  const d = bucket && bucket[r.id];
  if (!d || typeof d !== "object" || Array.isArray(d)) {
    DETAIL_CACHE.delete(r.df);
    throw new Error("Record detail unavailable");
  }
  Object.assign(r, d);
  r._dl = true;
}

async function loadGraphs(r) {
  if (!r.gf || r.cg !== undefined) return;
  const bucket = await fetchDetailBucket(r.gf);
  if (!bucket || !Array.isArray(bucket[r.id])) {
    DETAIL_CACHE.delete(r.gf);
    throw new Error("Graph content unavailable");
  }
  r.cg = bucket[r.id];
}

// Semantic "related traits" — precomputed nearest neighbors (scripts/
// embed_neighbors.py) live in 256 fixed, uncompressed buckets. New listings
// carry their number in nb; older listings only have the detail path. Lazy-loaded per
// record; absent (feature not built) → the row simply doesn't render.
async function loadNeighbors(r) {
  if (r._nb !== undefined) return;
  r._nb = null;
  if (!r.df) return;
  try {
    const file = Number.isInteger(r.nb) ? `neighbors/${String(r.nb).padStart(3, "0")}.json`
      : r.df.replace("detail/", "neighbors/").replace(/\.gz$/, "");
    const bucket = await fetchDetailBucket(file);
    if (bucket[r.id]) r._nb = bucket[r.id];   // [[neighbor_id, cosine], …]
  } catch (_) { /* no neighbors */ }
}

function renderNotFound(id) {
  document.title = "Record not found — ProteinTraitsMech";
  document.getElementById("results").innerHTML = `
    <div class="detail">
      <div class="breadcrumb">${resultsBreadcrumb()}</div>
      <h1 id="record-title" tabindex="-1">Record not found</h1>
      <p><code>${escapeHTML(id)}</code> is not in the current index.</p>
    </div>`;
  focusFromDiagramCatalogue("record-title");
}

function row(dt, ddHtml, always) {
  if (!always && !ddHtml) return "";
  return `<div><dt>${escapeHTML(dt)}</dt>${ddHtml}</div>`;
}

// The detail sidecar contains only qualified, record-specific locations in occ.
// Do not infer a span from e.len, the generic feature track, or UniProt review.
function exampleCoordinateStatus(e) {
  return (e.occ || []).some(o => o.ranges?.length || o.positions?.length)
    ? "WITH_COORDINATES" : "WITHOUT_COORDINATES";
}

function renderExample(e, lazyPending) {
  const badges = [];
  const hasCoordinates = exampleCoordinateStatus(e) === "WITH_COORDINATES";
  if (hasCoordinates) {
    badges.push('<span class="pill sta">Trait coordinates · qualified</span>');
  } else {
    const label = e.seqsrc === "ProteinReference"
      ? "Protein association · no trait coordinates"
      : "Unverified example · no trait coordinates";
    badges.push(`<span class="pill">${label}</span>`);
  }
  if (e.rev === true)  badges.push(`<span class="pill sta">reviewed</span>`);
  if (e.rev === false) badges.push(`<span class="pill">unreviewed</span>`);
  if (e.asc)           badges.push(`<span class="pill">annotation ${escapeHTML(String(e.asc))}/5</span>`);
  if (e.len)           badges.push(`<span class="pill">${escapeHTML(String(e.len))} aa</span>`);
  if (e.src === "UNIPROTKB_API") badges.push(`<span class="pill src">UniProtKB API</span>`);
  else if (e.src === "CURATOR")  badges.push(`<span class="pill src">curator</span>`);
  else if (e.src === "UNIPROT_GROUNDING") badges.push('<span class="pill src">UniProt grounding</span>');
  else if (e.src === "SWISSPROT_PROFILE") {
    const label = hasCoordinates || e.seqsrc === "ProteinReference"
      ? "Swiss-Prot profile" : "Swiss-Prot profile · suggested";
    badges.push(`<span class="pill src">${label}</span>`);
  }

  const families = (e.fams || []).length
    ? `<div class="ex-families">${e.fams.map(curieLink).join(" ")}</div>`
    : "";
  const idLink = e.id ? curieLink(e.id) : "";
  const tax = e.tax ? `<div class="ex-tax">${escapeHTML(e.tax)}</div>` : "";

  const referenceLabel = /^https?:\/\/api\.github\.com\/repos\/[^/]+\/[^/]+\/git\/blobs\//i.test(e.ref)
    ? "Example reference (GitHub API, Base64-encoded file in JSON)"
    : "Example reference";
  const citation = !e.ref ? "" : /^https?:\/\//i.test(e.ref)
    ? `<a href="${escapeAttr(e.ref)}" target="_blank" rel="noopener">${referenceLabel} ↗</a>`
    : `Example reference · ${curieLink(e.ref)}`;
  const sequenceHtml = e.seq
    ? renderSequenceViewer(e.seq, e.feats || [])
    : "";
  const sequenceReference = e.seq && e.seqsrc === "ProteinReference"
    ? `<div class="ex-seq-reference">Release-pinned UniProt sequence
        ${e.rel ? ` · ${escapeHTML(e.rel)}` : ""}
        ${e.sv ? ` · sequence version ${escapeHTML(String(e.sv))}` : ""}
        ${e.seqsha ? `<br>SHA-256: <code>${escapeHTML(e.seqsha)}</code>` : ""}</div>`
    : "";

  return `
    <li class="ex-item">
      <div class="ex-head">
        <span class="ex-id">${idLink}</span>
        <span class="ex-label">${escapeHTML(e.label || "")}</span>
      </div>
      ${tax}
      <div class="ex-badges">${badges.join(" ")}</div>
      ${families}
      ${citation ? `<div class="ex-reference">${citation}</div>` : ""}
      ${renderTraitCoordinates(e)}
      ${sequenceReference}
      ${sequenceHtml}
    </li>`;
}

function renderTraitCoordinates(e) {
  if (!(e.occ || []).length) return "";
  const methods = {
    UNIPROT_FEATURE: "UniProt feature",
    INTERPRO_MATCH: "Signature match",
    SOURCE_NATIVE_COORDINATES: "Source coordinates",
    SIFTS_RESIDUE_MAPPING: "Structure residue mapping",
    PATTERN_MATCH: "Pattern match",
    SOURCE_MEMBERSHIP: "Source membership",
    SOURCE_ANNOTATION: "Source annotation",
  };
  const rows = e.occ.map(occurrence => {
    const coordinates = [];
    if ((occurrence.ranges || []).length) {
      coordinates.push(occurrence.ranges.map(([start, end]) =>
        start === end ? String(start) : `${start}–${end}`).join(", "));
    }
    if ((occurrence.positions || []).length) {
      coordinates.push(`Residues ${occurrence.positions.join(", ")}`);
    }
    const source = occurrence.source_trait_id ? curieLink(occurrence.source_trait_id) : "";
    const method = methods[occurrence.mapping_method] || occurrence.mapping_method || "";
    const frame = {UNIPROT_ISOFORM: "UniProt isoform", UNIPROT_CANONICAL: "UniProt canonical"}
      [occurrence.coordinate_frame] || occurrence.coordinate_frame || "";
    const parts = [
      method ? escapeHTML(method) : "",
      frame ? escapeHTML(frame) : "",
      occurrence.evidence_source ? escapeHTML(occurrence.evidence_source) : "",
      source,
    ].filter(Boolean);
    const metaSpan = parts.length ? `\n      <span class="ex-location-source">${parts.join(" · ")}</span>` : "";
    const releaseSpan = occurrence.source_release ? `\n      <span class="ex-location-source">Source release: ${escapeHTML(occurrence.source_release)}</span>` : "";
    return `<li><strong>${escapeHTML(coordinates.join("; "))}</strong>${metaSpan}${releaseSpan}</li>`;
  }).join("");
  const reference = [e.sv ? `sequence version ${e.sv}` : "", e.rel ? `UniProt release ${e.rel}` : ""]
    .filter(Boolean).join(" · ");
  return `<div class="ex-locations"><div>Trait coordinates <span class="muted">(1-based, inclusive)</span></div>
    ${reference ? `<div class="ex-location-source">${escapeHTML(reference)}</div>` : ""}
    <ul>${rows}</ul></div>`;
}

/* ------------------------------------------------------------------ */
/* Sequence viewer with overlap-aware feature colouring               */
/* ------------------------------------------------------------------ */

// Colour per trait axis. FUNCTION features aren't localised so they
// don't appear in the per-residue tracks.
// Categorical hues in fixed order, validated with the dataviz skill's checker:
// worst adjacent CVD ΔE 9.1 light / 8.4 dark (target >=8). The previous set
// failed — blue vs purple ΔE 2.6 under protanopia, green vs teal ΔE 10.8 even
// with normal vision (issue #5). Adjacent-pair is the right test: an axis hue
// is always rendered beside its label, so identity is never colour-alone.
const AXIS_COLORS_LIGHT = {SEQUENCE: "#2a78d6", STRUCTURE: "#eb6834", FUNCTION: "#1baf7a", SEQUENCE_STRUCTURE: "#eda100", EVOLUTION: "#e87ba4", OTHER: "#8a8a85"};
const AXIS_COLORS_DARK  = {SEQUENCE: "#3987e5", STRUCTURE: "#d95926", FUNCTION: "#199e70", SEQUENCE_STRUCTURE: "#c98500", EVOLUTION: "#d55181", OTHER: "#9a9a95"};
const AXIS_COLORS = new Proxy({}, {get: (_t, k) => {
  const dark = document.documentElement.dataset.theme === "dark"
    || (!document.documentElement.dataset.theme
        && window.matchMedia("(prefers-color-scheme: dark)").matches);
  return (dark ? AXIS_COLORS_DARK : AXIS_COLORS_LIGHT)[k];
}});


const AXIS_LABELS = {
  SEQUENCE:            "sequence",
  STRUCTURE:           "structure",
  SEQUENCE_STRUCTURE:  "mixed",
};
const ROW_LENGTH = 60;

function renderSequenceViewer(seq, feats) {
  // Normalise feats: [start, end, ft_type, axis, note] tuples.
  // Filter to spans that intersect the sequence and have a localisable axis.
  const featObjs = (feats || [])
    .map(f => ({
      start: f[0], end: f[1], type: f[2], axis: f[3], note: f[4] || ""
    }))
    .filter(f =>
      f.axis && AXIS_COLORS[f.axis] &&
      f.start >= 1 && f.end >= f.start && f.start <= seq.length
    )
    .map(f => f.type === "DISULFID" ? f : { ...f, end: Math.min(f.end, seq.length) });

  // Assign each unique feature a stable colour + row index. Ordering:
  // by axis (SEQUENCE, MIXED, STRUCTURE), then by start position.
  const axisOrder = { SEQUENCE: 0, SEQUENCE_STRUCTURE: 1, STRUCTURE: 2 };
  featObjs.sort((a, b) => {
    const da = (axisOrder[a.axis] || 9) - (axisOrder[b.axis] || 9);
    if (da) return da;
    return a.start - b.start || a.end - b.end;
  });

  // Per-residue: which features touch this position?
  // residueFeats[i] = list of indices into featObjs.
  const residueFeats = new Array(seq.length);
  for (let i = 0; i < seq.length; i++) residueFeats[i] = [];
  featObjs.forEach((f, idx) => {
    // One bond, not an interval. Never clip a remote endpoint onto the last residue.
    if (f.type === "DISULFID") {
      residueFeats[f.start - 1].push(idx);
      if (f.end !== f.start && f.end <= seq.length) residueFeats[f.end - 1].push(idx);
      return;
    }
    for (let p = f.start; p <= f.end; p++) residueFeats[p - 1].push(idx);
  });

  const rowsHtml = [];
  for (let rowStart = 0; rowStart < seq.length; rowStart += ROW_LENGTH) {
    const rowEnd = Math.min(rowStart + ROW_LENGTH, seq.length);
    const cells = [];
    for (let i = rowStart; i < rowEnd; i++) {
      const idxs = residueFeats[i];
      let strips = "";
      if (idxs.length) {
        const h = (100 / idxs.length).toFixed(2);
        for (let k = 0; k < idxs.length; k++) {
          const f = featObjs[idxs[k]];
          const color = AXIS_COLORS[f.axis];
          const tip = `${f.type}${f.note ? ": " + f.note : ""} (${f.start}–${f.end})`;
          strips += `<span class="rstrip" style="background:${color};height:${h}%;" title="${escapeAttr(tip)}"></span>`;
        }
      }
      cells.push(
        `<span class="rcell"><span class="rletter">${escapeHTML(seq[i])}</span><span class="rstrips">${strips}</span></span>`
      );
    }
    const num = String(rowStart + 1).padStart(4, " ");
    rowsHtml.push(
      `<div class="srow"><span class="sn">${num}</span><span class="sr">${cells.join("")}</span></div>`
    );
  }

  const legend = renderLegend(featObjs);
  const summary = featObjs.length
    ? `Sequence &amp; feature map (${seq.length} aa, ${featObjs.length} feature${featObjs.length === 1 ? "" : "s"})`
    : `Sequence (${seq.length} aa; ${(feats || []).length ? "no displayable feature annotations" : "no feature annotations stored"})`;
  return `
    <details class="ex-seq" open>
      <summary>${summary}</summary>
      ${legend}
      <div class="sviewer">${rowsHtml.join("")}</div>
    </details>`;
}

function renderLegend(featObjs) {
  const byAxis = new Map();
  for (const f of featObjs) {
    if (!byAxis.has(f.axis)) byAxis.set(f.axis, new Map());
    const m = byAxis.get(f.axis);
    m.set(f.type, (m.get(f.type) || 0) + 1);
  }
  if (byAxis.size === 0) return "";
  const chips = [];
  for (const [axis, typeCounts] of byAxis) {
    const color = AXIS_COLORS[axis];
    const types = [...typeCounts.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([t, n]) => `${t}×${n}`)
      .join(", ");
    chips.push(
      `<span class="sleg"><span class="sswatch" style="background:${color}"></span> <b>${AXIS_LABELS[axis]}</b> — ${escapeHTML(types)}</span>`
    );
  }
  return `<div class="slegend">${chips.join("")}</div>`;
}

/* ------------------------------------------------------------------ */
/* Helpers                                                            */
/* ------------------------------------------------------------------ */

function curieLink(curie) {
  const display = identifierHTML(curie);
  const idx = curie.indexOf(":");
  if (idx < 0) return `<span class="mono">${display}</span>`;
  const prefix = curie.slice(0, idx);
  const local  = curie.slice(idx + 1);
  const base   = PREFIXES[prefix];
  const suffix = labelSuffix(curie);   // " — <label>" when a label is known
  if (base === null) {
    // Internal CURIE (proteintraitsmech:*) — try to resolve to a record in the index.
    if (ID_INDEX.has(curie) || (LABELS && LABELS[curie])) {
      return `<a href="#record=${encodeURIComponent(curie)}">${display}</a>${suffix}`;
    }
    return `<span class="mono">${display}</span>${suffix}${prefix === "SCOP" ? ' <span class="map-src">(legacy SCOPe source entry unavailable)</span>' : ""}`;
  }
  const url = sourceUrl(curie);
  if (!url) return `<span class="mono">${display}</span>${suffix}`;
  return `<a href="${escapeAttr(url)}" target="_blank" rel="noopener">${display}</a>${suffix}`;
}

function escapeHTML(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function escapeAttr(s) { return escapeHTML(s); }

boot();
