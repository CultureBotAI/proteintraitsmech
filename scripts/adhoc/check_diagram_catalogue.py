"""Verify ProteinTraitsMech diagram discovery for issue #1535 (2026-12-10).
Includes history, input timing, focus and lookup failures for #1539–1544 (2026-12-11).
Input is a built Pages directory served over HTTP. Print the checked routes per viewport.
"""
import argparse
import re
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


def select_source(page):
    page.locator('.facet-group[data-key="src"] .facet-head').click()
    page.locator('input[data-facet="src"][value="M-CSA"]').check()
    expect(page).to_have_url(re.compile(r"#src=M-CSA$"))


def check_catalogue_controls(page, base_url):
    """Changing a catalogue control must preserve the catalogue in browser history."""
    page.goto(urljoin(base_url, "index.html"))
    page.get_by_role("link", name=re.compile(r"^Catalytic diagrams")).click()
    expect(page.locator("#diagram-list-title")).to_be_focused()
    select_source(page)
    page.go_back()
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.go_forward()
    expect(page.locator('input[data-facet="src"][value="M-CSA"]')).to_be_checked()


def check_removed_query(page, base_url):
    """A Home search must stay cleared after moving to another view and reloading."""
    page.goto(urljoin(base_url, "browse.html?q=previous#diagrams"))
    expect(page.locator("#diagram-list-title")).to_be_focused()
    select_source(page)
    page.reload()
    expect(page.locator('input[data-facet="src"][value="M-CSA"]')).to_be_checked()
    expect(page.locator("#q")).to_have_value("")


def check_record_history(page, base_url):
    """History traversal must retain the breadcrumb belonging to the record entry."""
    query = "browse.html#src=M-CSA&q=triosephosphate+isomerase"
    page.goto(urljoin(base_url, query))
    record = page.locator('a[href="#record=MCSA%3A324"]').first
    expect(record).to_be_visible(timeout=60000)
    filtered_url = page.url
    record.click()
    back = page.get_by_role("link", name=re.compile("back to results"))
    expect(back).to_be_visible(timeout=60000)
    page.get_by_role("link", name=re.compile(r"^Catalytic diagrams")).click()
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.go_back()
    expect(back).to_be_visible(timeout=10000)
    expect(page.locator("#q")).to_have_value("triosephosphate isomerase")
    expect(page.locator('input[data-facet="src"][value="M-CSA"]')).to_be_checked()
    back.click()
    expect(page).to_have_url(filtered_url)


def check_pending_search(page, base_url):
    """Navigation takes precedence over a pending debounced input from the old route."""
    page.goto(urljoin(base_url, "browse.html"))
    expect(page.locator("#results .landing")).to_be_visible()
    page.evaluate("""() => {
        const input = document.getElementById("q");
        input.value = "previous";
        input.dispatchEvent(new Event("input", {bubbles: true}));
        document.querySelector('a[href="#diagrams"]').click();
    }""")
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.evaluate("() => new Promise(resolve => setTimeout(resolve, 250))")
    expect(page.locator("#diagram-list-title")).to_be_focused()


def check_cancelled_record_search(page, base_url):
    page.goto(urljoin(base_url, "browse.html#diagrams"))
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.evaluate("""() => {
        const input = document.getElementById("q");
        input.value = "review-1537-no-match";
        input.dispatchEvent(new Event("input", {bubbles: true}));
        document.querySelector("#results li a").click();
    }""")
    expect(page.locator(".detail h1")).to_be_visible(timeout=60000)
    expect(page.locator("#q")).to_have_value("")
    select_source(page)
    page.reload()
    expect(page.locator('input[data-facet="src"][value="M-CSA"]')).to_be_checked()
    expect(page.locator("#q")).to_have_value("")


def check_current_navigation(page, base_url):
    page.goto(urljoin(base_url, "browse.html#diagrams"))
    expect(page.locator("#diagram-list-title")).to_be_focused()
    current = page.locator("nav [aria-current=page]")
    expect(current).to_have_text("Catalytic diagrams")
    expect(page.locator("#sort")).to_be_disabled()
    expect(page.locator("#clear-facets")).to_be_disabled()
    select_source(page)
    expect(current).to_have_text("Browse")
    expect(page.locator("#sort")).to_be_enabled()


def check_detail_focus(page, base_url):
    page.goto(urljoin(base_url, "browse.html#diagrams"))
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.locator(".detail h1")).to_be_visible(timeout=60000)
    expect(page.locator(".detail h1")).to_be_focused()
    page.keyboard.press("Shift+Tab")
    expect(page.get_by_role("link", name=re.compile("back to catalytic diagrams"))).to_be_focused()


def check_lookup_error(page, base_url):
    page.goto(urljoin(base_url, "browse.html#diagrams"))
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.route("**/data/lookup/*.json", lambda route: route.fulfill(status=503, body="unavailable"))
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("could not be loaded")
    expect(page).to_have_title("Record unavailable — ProteinTraitsMech")
    expect(page.get_by_role("button", name="Retry")).to_be_focused()
    back = page.get_by_role("link", name=re.compile("back to catalytic diagrams"))
    back.click()
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.unroute("**/data/lookup/*.json")
    page.route("**/data/lookup/*.json", lambda route: route.fulfill(json={}))
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    missing = page.get_by_role("heading", name="Record not found")
    expect(missing).to_be_focused()
    expect(page).to_have_title("Record not found — ProteinTraitsMech")


def check_empty_search(page, base_url):
    page.goto(urljoin(base_url, "browse.html#diagrams"))
    expect(page.locator("#diagram-list-title")).to_be_focused()
    page.locator("#q").fill(" ")
    page.evaluate("() => new Promise(resolve => setTimeout(resolve, 250))")
    expect(page.locator("#diagram-list-title")).to_be_visible()


def check_copied_records(page, base_url):
    page.goto(urljoin(base_url, "browse.html?mode=compact&q=previous#diagrams"))
    expect(page.locator("#diagram-list-title")).to_be_focused()
    copied_urls = page.locator("#results li a").evaluate_all("links => links.map(link => link.href)")
    assert len(set(copied_urls)) == 7
    assert all(parse_qs(urlsplit(url).query) == {"mode": ["compact"]} for url in copied_urls)
    stale = []
    for url in copied_urls:
        fresh = page.context.browser.new_page()
        try:
            fresh.goto(url)
            back = fresh.get_by_role("link", name=re.compile("back to results"))
            expect(back).to_be_visible(timeout=60000)
            back.click()
            expect(fresh).to_have_title("Browse — ProteinTraitsMech")
            query = fresh.locator("#q").input_value()
            if query or parse_qs(urlsplit(fresh.url).query) != {"mode": ["compact"]}:
                stale.append((urlsplit(url).fragment, query))
        finally:
            fresh.close()
    assert not stale, f"Copied record URLs restored an obsolete query: {stale}"
    # Previously copied URLs can still contain an obsolete Home query.
    page.goto(urljoin(base_url, "browse.html?q=legacy#record=MCSA%3A324"))
    expect(page.locator(".detail h1")).to_be_visible(timeout=60000)
    assert "q" not in parse_qs(urlsplit(page.url).query)
    print(f"{len(copied_urls)} copied records passed in fresh contexts; a legacy URL also cleared its stale query.")


def check_history(browser, base_url):
    failures = []
    for check in (check_catalogue_controls, check_removed_query, check_record_history, check_pending_search,
                  check_cancelled_record_search, check_current_navigation, check_detail_focus, check_lookup_error,
                  check_empty_search, check_copied_records):
        page = browser.new_page()
        try:
            check(page, base_url)
        except AssertionError as failure:
            summary = "\n".join(str(failure).splitlines()[:3])
            failures.append(f"{check.__name__}: {summary}")
        finally:
            page.close()
    assert not failures, "\n".join(failures)
    print("Catalogue history, query reload, pending input, navigation state, record focus, and lookup failure passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", help="URL of the built site directory, ending in /")
    parser.add_argument("--channel", help="Installed Chromium channel, e.g. chrome")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        check_history(browser, args.base_url)
        for width in (1280, 390):
            page = browser.new_page(viewport={"width": width, "height": 800})
            errors = []
            page.on("pageerror", lambda error, *, captured=errors: captured.append(str(error)))
            heading = page.get_by_role("heading", name="Catalytic diagrams")
            catalogue_title = "Catalytic diagrams — ProteinTraitsMech"
            page.goto(urljoin(args.base_url, "browse.html#diagrams"))
            expect(heading).to_be_focused()
            expect(page).to_have_title(catalogue_title)
            for entry in ("index.html", "browse.html"):
                page.goto(urljoin(args.base_url, entry))
                link = page.get_by_role("link", name=re.compile(r"^Catalytic diagrams"))
                link.focus()
                page.keyboard.press("Enter")
                expect(heading).to_be_focused()
                expect(page).to_have_title(catalogue_title)
            links = page.locator("#results li a")
            examples = [(link.inner_text(), link.get_attribute("href")) for link in links.all()]
            assert len(examples) == len({href for _, href in examples}) == 7
            for index, (label, href) in enumerate(examples):
                item = page.get_by_role("link", name=label, exact=True)
                for _ in range(index + 1):
                    page.keyboard.press("Tab")
                expect(item).to_be_focused()
                page.keyboard.press("Enter")
                expect(page.locator(".detail h1")).to_have_text(label, timeout=60000)
                expect(page).to_have_title(f"{label} — ProteinTraitsMech")
                expect(page.locator(".detail .cid")).to_have_text(unquote(href.split("=", 1)[1]))
                expect(page.locator(".causal-figure svg").first).to_be_visible()
                expect(page.locator(".detail h1")).to_be_focused()
                back = page.get_by_role("link", name=re.compile("back to catalytic diagrams"))
                page.keyboard.press("Shift+Tab")
                expect(back).to_be_focused()
                page.keyboard.press("Enter")
                expect(heading).to_be_focused()
                expect(page).to_have_title(catalogue_title)
            assert not errors, errors
            print(f"{width}px: both entry points, {len(examples)} named diagrams, keyboard return")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
