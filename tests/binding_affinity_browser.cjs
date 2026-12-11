// Browser regressions for experimental affinity, public and synthetic inputs only.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

function renderComparators(sourcePath) {
  const source = fs.readFileSync(sourcePath, "utf8");
  const context = {window: {}, BrowseShards: {createLoader: () => ({loaded: new Set()})}};
  assert.match(source, /\nboot\(\);\s*$/);
  vm.createContext(context);
  vm.runInContext(source.replace(/\nboot\(\);\s*$/, "\n"), context);
  const synthetic = {
    value: 0.02, metric: "KA", unit: "PER_NANOMOLAR", method: "SPR",
    target_protein_id: "UniProtKB:P12814", partner_id: "CHEBI:29108",
    target_material: "isolated domain", partner_material: "calcium ion",
    source_locator: "<Table A>", evidence: {reference: "https://example.org/measurement"},
  };
  for (const [relation, symbol] of Object.entries({EQUAL: "=", APPROXIMATE: "≈", LT: "&lt;", LE: "≤", GT: "&gt;", GE: "≥"})) {
    context.measurement = {...synthetic, relation, interpretation: "APPARENT"};
    const html = vm.runInContext("affinityHtml(measurement)", context);
    const summary = html.split("</summary>")[0];
    assert.ok(summary.includes(`Apparent KA ${symbol} 0.02 nM⁻¹`), html);
    assert.ok(summary.includes("isolated domain") && summary.includes("calcium ion"), summary);
    assert.ok(html.includes("https://example.org/measurement"), html);
    assert.ok(html.includes("&lt;Table A&gt;"), html);
    assert.ok(!html.includes("<Table A>"));
  }
  context.measurement = {...synthetic, relation: "EQUAL", uncertainty: {
    kind: "CI", lower: 0.01, upper: 0.03, description: "95% interval",
  }};
  const interval = vm.runInContext("affinityHtml(measurement)", context);
  for (const text of ["0.01", "0.03", "95% interval", "CI"]) assert.ok(interval.includes(text), interval);
  assert.ok(!interval.includes("±"), interval);
  context.measurement.uncertainty = {kind: "95% CI", upper: 0.03, description: "lower limit unbounded"};
  const oneSided = vm.runInContext("affinityHtml(measurement)", context).split("</summary>")[0];
  assert.ok(oneSided.includes("KA = 0.02 nM⁻¹ (95% CI upper 0.03 nM⁻¹)"), oneSided);
  context.measurement = {...synthetic, relation: "EQUAL", uncertainty: {
    kind: "instrument resolution", value: 0.001, description: "reported resolution",
  }};
  const resolution = vm.runInContext("affinityHtml(measurement)", context).split("</summary>")[0];
  assert.ok(resolution.includes("instrument resolution 0.001 nM⁻¹"), resolution);
  assert.ok(!resolution.includes("±"), resolution);
}

async function browse(preview) {
  let chromium;
  try {
    ({chromium} = require("playwright"));
  } catch (error) {
    if (error.code !== "MODULE_NOT_FOUND") throw error;
  }
  if (!chromium || !fs.existsSync(chromium.executablePath())) {
    console.error("Playwright with installed Chromium is unavailable");
    process.exitCode = 77;
    return;
  }
  const browser = await chromium.launch({executablePath: chromium.executablePath()});
  try {
    for (const width of [1280, 390]) {
      const page = await browser.newPage({viewport: {width, height: 844}});
      // Fulfil the normal public page and data requests from the single-record build.
      // Playwright intercepts every request, so the smoke requires no web server.
      await page.route("**/*", async route => {
        const url = new URL(route.request().url());
        const relative = url.pathname.slice(1);
        if (url.origin !== "https://ptm.test" || !relative || relative.includes("..")) {
          return route.abort();
        }
        const file = path.join(preview, relative);
        if (!fs.existsSync(file)) return route.fulfill({status: 404, body: "Unavailable"});
        return route.fulfill({path: file});
      });
      await page.goto("https://ptm.test/browse.html#record=GO%3A0005509");
      const summary = page.locator("summary").filter({hasText: "KD = 104.2 ± 15.4 µM (SD)"});
      await summary.waitFor();
      const details = summary.locator("..");
      assert.equal(await details.evaluate(el => el.open), false);
      const collapsed = await summary.innerText();
      for (const field of ["ITC", "Wild-type", "743–892", "calcium chloride"]) {
        assert.ok(collapsed.includes(field), collapsed);
      }
      const mutant = page.locator("summary").filter({hasText: "KD = 82.2 ± 12.9 µM (SD)"});
      assert.ok((await mutant.innerText()).includes("D800A"));
      await summary.focus();
      await page.keyboard.press("Enter");
      assert.equal(await details.evaluate(el => el.open), true);
      const text = await details.innerText();
      for (const fragment of ["P12814", "CHEBI:29108", "743–892", "PURIFIED_IN_VITRO", "NCBITaxon:9606",
                              "NCBITaxon:562", "7.6", "25", "100 mM NaCl", "Table 1", "CaMDwt", "7 experiments"]) {
        assert.ok(text.includes(fragment), `Missing ${fragment} at ${width}px: ${text}`);
      }
      const citation = details.getByRole("link", {name: "DOI:10.1038/srep27383"});
      assert.equal(decodeURIComponent(await citation.getAttribute("href")), "https://doi.org/10.1038/srep27383");
      const bounds = await summary.boundingBox();
      assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= width + 1, JSON.stringify({width, bounds}));
      await summary.click();
      assert.equal(await details.evaluate(el => el.open), false);
      await page.close();
    }
  } finally {
    await browser.close();
  }
}

const [mode, input] = process.argv.slice(2);
if (mode === "render") renderComparators(input);
else if (mode === "browse") browse(input).catch(error => {console.error(error); process.exitCode = 1;});
else throw Error("Expected render or browse mode");
