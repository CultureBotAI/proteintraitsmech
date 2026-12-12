// On-demand Playwright smoke for the shared tree, using the real page and a tiny adapter.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

function configureFixture() {
  const category = {id: "optics", label: "Optics", count: 2};
  const rows = {
    A: {id: "A", label: "Amber", relations: [
      {predicate: "is_a", target: "B", label: "Blue"},
      {predicate: "related_to", target: "ext:unknown"}
    ]},
    B: {id: "B", label: "Blue", relations: [{predicate: "is_a", target: "A", label: "Amber"}]}
  };
  let fail = true;
  window.ProteinTraitTree = {
    title: "Test Mech", groupsPartitionRecords: true,
    groups: async () => [{id: "colour", label: "Colour", count: 2, children: [category]}],
    async records(group, cat, page) {
      if (group !== "colour" || cat !== "optics") throw Error("Unexpected group");
      if (fail) { fail = false; throw Error("Transient"); }
      return {items: [page === 1 ? rows.A : rows.B], total: 2, pages: 2, page};
    },
    record: async id => rows[id] || null
  };
}

async function run() {
  let chromium;
  try { ({chromium} = require("playwright")); }
  catch (error) { if (error.code !== "MODULE_NOT_FOUND") throw error; }
  if (!chromium || !fs.existsSync(chromium.executablePath())) {
    console.error("Playwright with installed Chromium is unavailable");
    process.exitCode = 77;
    return;
  }
  const browser = await chromium.launch({executablePath: chromium.executablePath()});
  try {
    for (const width of [1280, 390]) {
      const page = await browser.newPage({viewport: {width, height: 840}});
      await page.addInitScript(configureFixture);
      await page.route("**/*", async route => {
        const location = new URL(route.request().url());
        if (location.origin !== "https://tree.test") return route.abort();
        const asset = location.pathname.slice(1);
        if (asset === "trait-tree-adapter.js") return route.fulfill({contentType: "text/javascript", body: ""});
        if (!["trait-tree.html", "mech-tree.js", "mech-tree.css", "theme-toggle.js"].includes(asset))
          return route.fulfill({status: 404});
        return route.fulfill({path: path.join(__dirname, "../docs", asset)});
      });
      await page.goto("https://tree.test/trait-tree.html");
      await page.getByText("2 records · 1 category across 1 group").waitFor();
      const pane = page.getByRole("region", {name: "Tree selection"});
      const nav = page.getByRole("navigation", {name: "Category tree"});
      const branch = nav.locator("summary");
      await branch.focus();
      await branch.press("Enter");
      assert.equal(await branch.evaluate(el => el.parentElement.open), false);
      await branch.press("Enter");
      await nav.getByRole("link", {name: "Optics 2"}).click();
      await page.getByRole("alert").waitFor();
      await page.getByRole("button", {name: "Retry"}).click();
      await pane.getByRole("link", {name: "Next"}).click();
      await pane.getByRole("link", {name: "Blue B"}).click();
      await pane.getByRole("heading", {name: "Blue", exact: true}).waitFor();
      const deepLink = page.url();
      await pane.getByRole("link", {name: "Amber A"}).click();
      await pane.getByRole("link", {name: "Blue B"}).click();
      await pane.getByRole("button", {name: "Back"}).click();
      await pane.getByRole("heading", {name: "Amber", exact: true}).waitFor();
      await pane.getByRole("link", {name: "ext:unknown"}).click();
      await pane.getByText("This identifier has no local record.").waitFor();
      await page.goBack();
      await pane.getByRole("heading", {name: "Amber", exact: true}).waitFor();
      assert.equal(await pane.locator("code").allTextContents().then(values => values.join(",")), "is_a,related_to");
      await page.goto(deepLink);
      await pane.getByRole("heading", {name: "Blue", exact: true}).waitFor();
      await nav.getByLabel("Open a record by ID").fill("ext:unknown");
      await nav.getByRole("button", {name: "Open", exact: true}).click();
      await pane.getByText("This identifier has no local record.").waitFor();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      await page.close();
    }
    console.log("Mech tree interactions passed at 1280px and 390px.");
  } finally { await browser.close(); }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
