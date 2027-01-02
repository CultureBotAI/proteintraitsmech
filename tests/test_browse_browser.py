"""Offline Chromium checks of the website shells with a two-record index."""

import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

playwright = pytest.importorskip("playwright.sync_api")
DOCS = Path(__file__).resolve().parents[1] / "docs"
SITE = "https://ptm.test/"
CATEGORY = "STRUCT_HOMOLOGOUS_SUPERFAMILY"


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as engine:
        executable = os.environ.get("CHROMIUM_EXECUTABLE")
        if not Path(executable or engine.chromium.executable_path).is_file():
            pytest.skip("Chromium is not installed")
        with engine.chromium.launch(executable_path=executable) as chromium:
            yield chromium


@pytest.fixture
def page(browser):
    records = [{"id": "test:" + name, "label": name, "cat": CATEGORY, "axis": "STRUCTURE"}
               for name in ("Alpha", "Beta")]
    assets = {
        "data/facets.json": {"total": 2, "counts": {"cat": {CATEGORY: 2}},
                             "lookup": {"algorithm": "sha256-first16-mod", "buckets": 1,
                                        "directory": "lookup"}},
        "data/records.json": records,
        "data/labels.json": {r["id"]: r["label"] for r in records},
        "data/lookup/0000.json": {r["id"]: "records.json" for r in records},
    }

    def serve(route):
        path = route.request.url.removeprefix(SITE)
        if path in assets:
            route.fulfill(json=assets[path])
        elif (DOCS / path).resolve().is_relative_to(DOCS) and (DOCS / path).is_file():
            route.fulfill(path=DOCS / path)
        else:
            route.fulfill(status=404)

    with browser.new_page() as tab:
        tab.route("**/*", serve)
        tab.clock.install(time="2026-01-01T00:00:00Z")
        tab.clock.pause_at("2026-01-01T00:00:01Z")
        tab.set_default_timeout(3000)
        yield tab


@pytest.mark.parametrize("action", ["sort", "facet", "wait"])
def test_control_commits_pending_search(page, action):
    page.goto(SITE + "browse.html#q=test")
    cards = page.locator(".card h3")
    playwright.expect(cards).to_have_count(2)
    page.fill("#q", "Beta")
    if action == "sort":
        page.select_option("#sort", "label")
    elif action == "facet":
        page.click('[data-key="cat"] .facet-toggle')
        page.check('[data-facet="cat"]')
    else:
        page.clock.fast_forward(119)
        assert cards.all_text_contents() == ["Alpha", "Beta"]
        page.clock.fast_forward(1)
    assert parse_qs(urlsplit(page.url).fragment)["q"] == ["Beta"]
    assert cards.all_text_contents() == ["Beta"]
    page.clock.fast_forward(121)
    assert cards.all_text_contents() == ["Beta"]


def test_retry_keeps_the_record_instead_of_the_pending_search(page):
    page.route("**/lookup/0000.json", lambda route: route.fulfill(status=503), times=1)
    url = SITE + "browse.html#record=test%3AAlpha"
    page.goto(url)
    page.wait_for_selector("#retry-shard-load")
    page.fill("#q", "Beta")
    page.click("#retry-shard-load")
    page.clock.fast_forward(121)
    assert page.url == url
    assert page.input_value("#q") == ""
    assert page.text_content("#record-title") == "Alpha"


def test_bad_record_escape_does_not_break_navigation(page):
    page.goto(SITE + "browse.html#record=%ZZ")
    assert "invalid" in page.inner_text('[role="alert"]').lower()
    page.click(".breadcrumb a")
    page.goto(SITE + "browse.html#record=test%3ABeta")
    assert page.text_content("#record-title") == "Beta"


@pytest.mark.parametrize("width", [320, 375, 390, 414])
def test_expanding_and_selecting_long_category_fits_phone(page, width):
    page.set_viewport_size({"width": width, "height": 800})
    counts = {"total": 15177, "counts": {"cat": {CATEGORY: 15177}}}
    page.route("**/facets.json", lambda route: route.fulfill(json=counts))
    page.goto(SITE + "browse.html")
    toggle = page.locator('[data-key="cat"] .facet-toggle')
    toggle.wait_for()
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    toggle.click()
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    page.check(f'[data-facet="cat"][value="{CATEGORY}"]')
    page.wait_for_selector(".card")
    assert page.evaluate("document.documentElement.scrollWidth") <= width


@pytest.mark.parametrize("width", [320, 360, 1280])
def test_landing_heading_fits_inside_the_hero(page, width):
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(SITE + "index.html")
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    heading = page.locator(".hero h1")
    assert heading.evaluate("h => h.scrollWidth <= h.clientWidth")
    assert heading.evaluate("h => getComputedStyle(h).textAlign") == "center"
    size = heading.evaluate("h => parseFloat(getComputedStyle(h).fontSize)")
    assert size >= 28
    if width == 1280:
        assert size == pytest.approx(43.2)


@pytest.mark.parametrize(("source", "url"), [
    ("CDD:cd00112", "https://www.ncbi.nlm.nih.gov/Structure/cdd/cddsrv.cgi?uid=cd00112"),
    ("NCBIfam:NF052512", "https://www.ncbi.nlm.nih.gov/genome/annotation_prok/evidence/NF052512"),
])
def test_coordinate_source_links_to_the_accession(page, source, url):
    page.goto(SITE + "browse.html")
    href = page.evaluate("""id => {
        const node = document.createElement('div');
        node.innerHTML = renderTraitCoordinates({occ: [{source_trait_id: id, positions: [5]}]});
        return node.querySelector('a')?.href;
    }""", source)
    assert href == url


BLOB_REFERENCE = "https://api.github.com/repos/example/project/git/blobs/" + "a" * 40


@pytest.mark.parametrize(("reference", "url"), [
    (BLOB_REFERENCE, BLOB_REFERENCE),
    ("https://example.org/receipt?a=1&b=2", "https://example.org/receipt?a=1&b=2"),
    ("DOI:10.1234/test", "https://doi.org/10.1234/test"),
    ("PMID:12345", "https://pubmed.ncbi.nlm.nih.gov/12345"),
    ("javascript:<script>bad()</script>", None),
])
def test_example_citation_is_safe_and_visible_without_sequence(page, reference, url):
    record = {"id": "test:Alpha", "label": "Alpha", "cat": CATEGORY, "axis": "STRUCTURE",
              "ex": [{"ref": reference}]}
    page.route("**/records.json", lambda route: route.fulfill(json=[record]))
    page.goto(SITE + "browse.html#record=test%3AAlpha")
    card = page.locator(".ex-item")
    assert "Example reference" in card.inner_text()
    if reference == BLOB_REFERENCE:
        assert "GitHub API" in card.locator("a").inner_text()
        assert "Base64" in card.locator("a").inner_text()
    else:
        assert "Base64" not in card.inner_text()
    assert card.locator("a").evaluate_all("links => links.map(a => a.href)") == ([url] if url else [])
    assert card.locator("script").count() == 0


@pytest.mark.parametrize("width", [390, 1280])
def test_record_ids_and_search_hint_fit(page, width):
    """#2042: preserve the exact ID and wrap only between its components."""
    page.set_viewport_size({"width": width, "height": 800})
    ident = "proteintraitsmech:EVO_POSITIVELY_SELECTED_DIVERSIFYING"
    record = {"id": ident, "label": "Positively selected diversifying protein"}
    page.route("**/records.json", lambda route: route.fulfill(json=[record]))
    page.route("**/lookup/0000.json", lambda route: route.fulfill(json={ident: "records.json"}))
    page.goto(SITE + "browse.html#record=" + ident.replace(":", "%3A"))
    assert page.locator(".detail .cid").text_content() == ident
    for selector in (".detail .cid", ".detail .map-src"):
        element = page.locator(selector).first
        assert ident in element.text_content()
        assert element.evaluate(r"""el => {
          const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
          const range = new Range();
          while (walker.nextNode()) {
            const text = walker.currentNode;
            for (const m of text.data.matchAll(/[a-z]+/gi)) {
              range.setStart(text, m.index);
              range.setEnd(text, m.index + m[0].length);
              if (range.getClientRects().length > 1) return false;
            }
          }
          return el.scrollWidth <= el.clientWidth;
        }""")
    assert page.locator("#q").evaluate("""input => {
      const style = getComputedStyle(input);
      const ctx = document.createElement("canvas").getContext("2d");
      ctx.font = style.font;
      return input.placeholder && ctx.measureText(input.placeholder).width <=
        input.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    }""")
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_long_record_fields_fit_phone(page):
    """#2042: the ID, provenance and chemical name must all fit their rows."""
    parent = "proteintraitsmech:SEED_SUBCLASS_Stress_Response_Defense_Virulence"
    provenance = ("seq-struct-coord-overlap|UniProtKB:A0A1B0GTW7,UniProtKB:A0A286YEC0,"
                  "UniProtKB:O62446,UniProtKB:Q8BMN4,UniProtKB:Q9VH19")
    chemical = "Bis(dihydroxyphosphoryloxy)tridecacyclo[22.14.1.15,20.19,16.128,35.02,23]"
    example = "ECU01_0070/ECU01_1540/ECU02_1570/ECU04_0080/ECU08_2100"
    record = {"id": "test:Alpha", "label": "Alpha", "pt": [parent],
              "ex": [{"id": "test:Beta", "label": example}],
              "eq": [["test:Beta", "biolink:close_match", provenance]], "def": chemical}
    page.route("**/records.json", lambda route: route.fulfill(json=[record]))
    page.route("**/labels.json", lambda route: route.fulfill(json={parent: "Parent"}))
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(SITE + "browse.html#record=test%3AAlpha")
    for value in (parent, provenance, chemical, example):
        field = page.locator(".detail dd").filter(has_text=value)
        assert field.evaluate("el => el.scrollWidth <= el.clientWidth"), value
    link = page.locator(".detail .xref-list a").filter(has_text=parent)
    assert link.text_content() == parent
    assert link.locator("wbr").count() > 0
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
