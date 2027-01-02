// On-demand Playwright smoke for the shared tree, using the real page and a tiny adapter.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

function configureFixture() {
  const category = {id: "optics", label: "Optics", count: 2};
  const otherCategories = Array.from({length: 9}, (_, i) => ({
    id: "tone-" + i, label: "Tone " + i, count: 1
  }));
  const rows = {
    A: {id: "A", label: "Amber", relations: [
      {predicate: "is_a", target: "B", label: "Blue"},
      {predicate: "related_to", target: "ext:unknown"}
    ]},
    B: {id: "B", label: "Blue", group: "colour", categories: ["optics"], relations: [
      {predicate: "is_a", target: "C", label: "Clear"},
      {predicate: "is_a", target: "A", label: "Amber", url: "https://example.org/amber", targetLocal: true},
      {predicate: "references", target: "ext:sourced", label: "External label",
        url: "https://example.org/source", targetLocal: false},
      {predicate: "references", target: "ext:identifier", url: "https://example.org/id", targetLocal: false},
      {predicate: "references", target: "ext:unresolved", targetLocal: false},
      {predicate: "references", target: "ext:unsupported", label: "Archive entry",
        url: "ftp://example.org/archive", targetLocal: false}
    ]},
    C: {id: "C", label: "Clear", group: "colour",
      categories: otherCategories.map(category => category.id), relations: []}
  };
  let fail = true;
  window.ProteinTraitTree = {
    title: "Test Mech", groupsPartitionRecords: true,
    relationshipsNote: new URLSearchParams(location.search).get("note"),
    groups: async () => new URLSearchParams(location.search).has("empty")
      ? [{id: "empty", label: "Empty", count: 0, children: []}]
      : [{id: "colour", label: "Colour", count: 3, children: [category, ...otherCategories]}],
    async records(group, cat, page) {
      if (group === "colour" && otherCategories.some(c => c.id === cat))
        return {items: [rows.C], total: 1, pages: 1, page: 1};
      if (group !== "colour" || cat !== "optics") throw Error("Unexpected group");
      if (fail) { fail = false; throw Error("Transient"); }
      page = Math.min(page, 2);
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
    function serveLocalPage(route) {
      const asset = new URL(route.request().url()).pathname.slice(1);
      if (asset === "data/facets.json") return route.fulfill({json: {shards: []}});
      if (!["trait-tree.html", "theme-toggle.js", "mech-tree.css", "mech-tree.js", "trait-tree-adapter.js"].includes(asset))
        return route.abort();
      return route.fulfill({path: path.join(__dirname, "../docs", asset)});
    }
    const phone = await browser.newPage({viewport: {width: 320, height: 840}});
    const longCategory = "STRUCT_HOMOLOGOUS_SUPERFAMILY";
    const snapshot = {title: "Test Mech", records: [
      {id: "A", label: "Amber", group: "Structure", categories: [longCategory, "Other"]}
    ]};
    const adapter = fs.readFileSync(path.join(__dirname, "../.claude/skills/mech-tree/assets/portable-adapter.js"), "utf8");
    await phone.route("https://tree.test/**", route => {
      if (new URL(route.request().url()).pathname === "/trait-tree-adapter.js")
        return route.fulfill({contentType: "text/javascript",
          body: adapter + `\nwindow.ProteinTraitTree = createPortableTree(${JSON.stringify(snapshot)});`});
      return serveLocalPage(route);
    });
    await phone.goto("https://tree.test/trait-tree.html#record=A");
    const membership = phone.locator(".mt-membership");
    assert.equal(await membership.textContent(), "Categories in Structure: " + longCategory + ", Other");
    const widths = await membership.evaluate(p => ({
      text: p.scrollWidth, box: p.clientWidth, page: document.documentElement.scrollWidth
    }));
    assert.ok(widths.text <= widths.box && widths.page <= 320,
      `320px membership: text ${widths.text}px, box ${widths.box}px, page ${widths.page}px`);
    await phone.close();
    const insecure = await browser.newPage();
    await insecure.addInitScript(configureFixture);
    await insecure.route("http://tree.test/**", route => {
      if (new URL(route.request().url()).pathname === "/trait-tree-adapter.js")
        return route.fulfill({contentType: "text/javascript", body: ""});
      return serveLocalPage(route);
    });
    await insecure.goto("http://tree.test/trait-tree.html");
    await insecure.getByRole("link", {name: "Tone 8 1"}).click();
    await insecure.getByRole("link", {name: "Clear C"}).click();
    const published = insecure.getByRole("link", {name: "Open this selection on GitHub Pages"});
    assert.equal(await published.getAttribute("href"),
      "https://culturebotai.github.io/proteintraitsmech/trait-tree.html" + new URL(insecure.url()).hash);
    await insecure.getByRole("link", {name: "Return to the local tree"}).click();
    await insecure.getByRole("link", {name: "Clear C"}).waitFor();
    await insecure.close();
    const retry = await browser.newPage();
    let requests = 0;
    await retry.route("https://tree.test/**", route => {
      if (route.request().url().endsWith("/facets.json") && ++requests === 1)
        return route.fulfill({status: 503});
      return serveLocalPage(route);
    });
    await retry.goto("https://tree.test/trait-tree.html");
    await retry.getByRole("button", {name: "Retry"}).press("Enter");
    const restored = retry.getByRole("heading", {name: "Largest categories"});
    await restored.waitFor();
    assert.equal(requests, 2);
    assert.ok(await restored.evaluate(el => el === document.activeElement), "focus after Retry");
    await retry.reload();
    await restored.waitFor();
    assert.ok(await retry.evaluate(() => document.activeElement === document.body), "no initial autofocus");
    await retry.close();
    const cold = await browser.newPage();
    const errors = [];
    cold.on("pageerror", error => errors.push(error.message));
    cold.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
    await cold.route("http://tree.test/**", serveLocalPage);
    const original = "#group=STRUCTURE&category=STRUCT_METAL_SITE&record=example";
    await cold.goto("http://tree.test/trait-tree.html" + original);
    assert.equal(await cold.getByRole("link", {name: "Open this selection on GitHub Pages"}).getAttribute("href"),
      "https://culturebotai.github.io/proteintraitsmech/trait-tree.html" + original);
    await cold.getByRole("link", {name: "Return to the local tree"}).click();
    await cold.getByRole("navigation", {name: "Category tree"}).getByRole("link", {name: "ProteinTraitsMech"}).waitFor();
    const overview = cold.getByRole("region", {name: "Tree selection"});
    await overview.getByRole("heading", {name: "Unknown classification"}).waitFor();
    await overview.getByRole("link", {name: "Return to overview"}).click();
    await overview.getByRole("heading", {name: "Largest categories"}).waitFor();
    assert.equal(await overview.getByRole("alert").count(), 0);
    assert.deepEqual(errors, []);
    await cold.close();

    // The listing, not the browser alone, determines whether a record needs gzip.
    const archive = await browser.newPage();
    await archive.addInitScript(() => {
      window.PTM_TREE_BASE = "/archive/";
      window.DecompressionStream = undefined;
    });
    const axis = "FUNCTION", cat = "FUNC_ENZYMATIC_ACTIVITY";
    const file = "records.function.json", id = "EC:1.1.1.1";
    const data = {
      "facets.json": {
        shards: [{file, axis, categories: [cat], count: 2}],
        lookup: {directory: "lookup", algorithm: "sha256-first16-mod", buckets: 1}
      },
      "lookup/0000.json": {[id]: file, "EC:2": file},
      [file]: [
        {axis, cat, id, label: "alcohol dehydrogenase", df: "detail/119.json"},
        {axis, cat, id: "EC:2", label: "Compressed", df: "detail/002.json.gz"}
      ],
      "detail/119.json": {[id]: {pt: [["EC:1.1.1.-", "biolink:subclass_of"]]}}
    };
    await archive.route("https://tree.test/**", route => {
      const url = new URL(route.request().url());
      if (!url.pathname.startsWith("/archive/data/")) return serveLocalPage(route);
      const item = data[url.pathname.slice("/archive/data/".length)];
      return item ? route.fulfill({json: item}) : route.fulfill({status: 404});
    });
    const category = "#group=" + axis + "&category=" + cat;
    await archive.goto("https://tree.test/trait-tree.html" + category + "&record=" + id);
    await archive.locator(".mt-primary-id:visible, #record-recovery:visible").first().waitFor();
    assert.equal(await archive.locator("#record-recovery").isVisible(), false, "plain archive needs no gzip");
    await archive.getByRole("link", {name: "EC:1.1.1.-", exact: true}).waitFor();
    await archive.getByRole("link", {name: "Return to category"}).click();
    await archive.getByRole("link", {name: "Compressed EC:2"}).click();
    await archive.getByText(/browser cannot open compressed record data/i).waitFor();
    assert.equal(await archive.locator("#published-record").isVisible(), false);
    await archive.getByRole("link", {name: "Return to the local tree"}).click();
    await archive.getByRole("link", {name: "alcohol dehydrogenase " + id}).click();
    await archive.getByRole("heading", {name: "alcohol dehydrogenase"}).waitFor();
    await archive.close();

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
      await page.goto("https://tree.test/trait-tree.html?empty");
      const disclosure = page.locator(".mt-branch");
      await disclosure.waitFor();
      assert.equal(await disclosure.evaluate(el => el.open), false, "empty group");
      await page.goto("https://tree.test/trait-tree.html?empty#group=empty");
      await page.getByRole("heading", {name: "Empty", exact: true}).waitFor();
      assert.equal(await disclosure.evaluate(el => el.open), false, "empty group link");
      await page.goto("https://tree.test/trait-tree.html");
      await page.getByText("3 records · 10 categories across 1 group").waitFor();
      const pane = page.getByRole("region", {name: "Tree selection"});
      const nav = page.getByRole("navigation", {name: "Category tree"});
      const branch = nav.locator("summary");
      assert.equal(await disclosure.evaluate(el => el.open), true, "populated group");
      const lastCategory = nav.getByRole("link", {name: "Tone 8 1"});
      assert.equal(await pane.getByRole("link", {name: /Tone 8/}).count(), 0);
      assert.equal(await lastCategory.isVisible(), true);
      await lastCategory.focus();
      await lastCategory.press("Enter");
      await pane.getByRole("link", {name: "Clear C"}).click();
      await pane.getByText("No outgoing relationships are listed for this record.").waitFor();
      await nav.getByRole("link", {name: "Test Mech"}).click();
      await branch.focus();
      await branch.press("Enter");
      assert.equal(await branch.evaluate(el => el.parentElement.open), false);
      await branch.press("Enter");
      await nav.getByRole("link", {name: "Optics 2"}).click();
      await page.getByRole("alert").waitFor();
      await page.getByRole("button", {name: "Retry"}).click();
      const status = page.getByRole("status");
      await pane.getByRole("heading", {name: "Optics · Page 1 of 2"}).waitFor();
      const firstPage = await page.evaluate(() => history.length);
      await pane.getByRole("link", {name: "Next"}).click();
      assert.equal(await page.evaluate(() => history.length), firstPage + 1);
      await pane.getByRole("heading", {name: "Optics · Page 2 of 2"}).waitFor();
      assert.equal(await status.textContent(), "Optics · Page 2 of 2");
      await pane.getByRole("link", {name: "Previous"}).click();
      await pane.getByRole("heading", {name: "Optics · Page 1 of 2"}).waitFor();
      assert.equal(await status.textContent(), "Optics · Page 1 of 2");
      await page.goto("https://tree.test/trait-tree.html#group=colour&category=optics&page=99");
      await pane.getByRole("heading", {name: "Optics · Page 2 of 2"}).waitFor();
      assert.equal(await status.textContent(), "Optics · Page 2 of 2");
      await pane.getByRole("link", {name: "Blue B"}).click();
      await pane.getByRole("heading", {name: "Blue", exact: true}).waitFor();
      const external = pane.getByRole("link", {name: "External label ext:sourced"});
      assert.equal(await external.getAttribute("href"), "https://example.org/source");
      assert.equal(await external.getAttribute("data-mt-route"), null);
      const identifier = pane.getByRole("link", {name: "ext:identifier", exact: true});
      assert.equal(await identifier.getAttribute("href"), "https://example.org/id");
      assert.equal(await identifier.getAttribute("data-mt-route"), null);
      assert.equal(await identifier.evaluate(el => el.classList.contains("mt-target")), true);
      assert.equal(await pane.getByRole("link", {name: "Source", exact: true}).getAttribute("href"),
        "https://example.org/amber");
      assert.equal(await pane.getByRole("link", {name: "ext:unresolved"}).count(), 0);
      await pane.getByText("ext:unresolved", {exact: true}).waitFor();
      const archive = pane.locator(".mt-edge").filter({hasText: "Archive entry"});
      await archive.getByText("ext:unsupported", {exact: true}).waitFor();
      assert.equal(await archive.getByRole("link").count(), 0);
      const deepLink = page.url();
      assert.equal(await pane.locator(".mt-membership").count(), 1);
      assert.equal(await pane.locator(".mt-membership").textContent(), "Categories in Colour: Optics");
      await pane.getByRole("link", {name: "Clear C"}).click();
      await pane.getByRole("heading", {name: "Clear", exact: true}).waitFor();
      assert.equal(await pane.locator(".mt-membership").textContent(),
        "Categories in Colour: " + Array.from({length: 9}, (_, i) => "Tone " + i).join(", "));
      assert.equal(await nav.locator("[aria-current]").count(), 0);
      const origin = pane.getByRole("link", {name: /Return to category.*Optics/});
      assert.equal(await origin.getAttribute("href"), "#group=colour&category=optics&page=2");
      await pane.getByRole("button", {name: "Back"}).click();
      await pane.getByRole("heading", {name: "Blue", exact: true}).waitFor();
      assert.equal(page.url(), deepLink);
      await pane.getByRole("link", {name: "Amber A"}).click();
      await pane.getByRole("link", {name: "Blue B"}).click();
      await pane.getByRole("button", {name: "Back"}).click();
      await pane.getByRole("heading", {name: "Amber", exact: true}).waitFor();
      await pane.getByRole("link", {name: "ext:unknown"}).click();
      await pane.getByText("This identifier has no local record.").waitFor();
      const backBox = await pane.getByRole("button", {name: "Back"}).boundingBox();
      const categoryBox = await pane.getByRole("link", {name: "Return to category"}).boundingBox();
      assert.ok(categoryBox.x > backBox.x + backBox.width || categoryBox.y > backBox.y + backBox.height);
      await page.goBack();
      await pane.getByRole("heading", {name: "Amber", exact: true}).waitFor();
      assert.equal(await pane.locator("code").allTextContents().then(values => values.join(",")), "is_a,related_to");
      await page.goto(deepLink);
      await pane.getByRole("heading", {name: "Blue", exact: true}).waitFor();
      await nav.getByLabel("Open a record by ID").fill("ext:unknown");
      await nav.getByRole("button", {name: "Open", exact: true}).click();
      await pane.getByText("This identifier has no local record.").waitFor();
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
      // A literal colon and its escaped spelling represent the same lookup.
      await page.goto("https://tree.test/trait-tree.html?lookup#group=colour&category=tone-0");
      await pane.getByRole("heading", {name: "Tone 0"}).waitFor();
      await page.evaluate(() => { location.hash = "record=ext:unknown"; });
      await pane.getByText("This identifier has no local record.").waitFor();
      const entries = await page.evaluate(() => history.length);
      const field = nav.getByLabel("Open a record by ID");
      await field.fill("ext:unknown");
      await field.press("Enter");
      assert.equal(await page.evaluate(() => history.length), entries);
      await page.goBack();
      await pane.getByRole("heading", {name: "Tone 0"}).waitFor();
      assert.equal(new URL(page.url()).hash, "#group=colour&category=tone-0");
      await page.goto("https://tree.test/trait-tree.html?fresh=1#record=unknown");
      await pane.getByRole("link", {name: "Category overview"}).waitFor();
      assert.equal(await pane.getByRole("button", {name: "Back"}).count(), 0);
      await page.goto("https://tree.test/trait-tree.html?cold=1#group=colour&category=optics&page=2&record=unknown");
      const returnToCategory = pane.getByRole("link", {name: "Return to category"});
      assert.equal(await returnToCategory.getAttribute("href"), "#group=colour&category=optics&page=2");
      assert.equal(await pane.getByRole("button", {name: "Back"}).count(), 0);
      await returnToCategory.click();
      await pane.getByRole("button", {name: "Retry"}).click();
      await pane.getByRole("heading", {name: "Optics · Page 2 of 2"}).waitFor();
      for (const query of ["", "?note=", "?note=+%09+"]) {
        await page.goto("https://tree.test/trait-tree.html" + query + "#record=C");
        await pane.getByRole("heading", {name: "Clear"}).waitFor();
        assert.equal(await pane.locator(".mt-muted").textContent(),
          "No outgoing relationships are listed for this record.", query);
      }
      const note = "See <details> & more.";
      await page.goto("https://tree.test/trait-tree.html?note=" + encodeURIComponent(note) + "#record=C");
      await pane.getByRole("heading", {name: "Clear"}).waitFor();
      assert.equal(await pane.locator(".mt-muted").textContent(), note);
      assert.equal(await pane.locator(".mt-muted *").count(), 0);
      await page.goto("https://tree.test/trait-tree.html?note=" + encodeURIComponent(note) + "#record=A");
      await pane.getByRole("link", {name: "Blue B"}).waitFor();
      assert.equal(await pane.getByText(note).count(), 0);
      await page.close();
    }
    console.log("Mech tree interactions passed at 1280px and 390px. The 320px membership fits.");
  } finally { await browser.close(); }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
