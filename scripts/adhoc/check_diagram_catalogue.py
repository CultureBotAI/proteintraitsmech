"""Verify ProteinTraitsMech diagram discovery for issue #1535 (2026-12-10).
Input is a built Pages directory served over HTTP. Print the checked routes per viewport.
"""
import argparse
import re
from urllib.parse import unquote, urljoin

from playwright.sync_api import expect, sync_playwright


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", help="URL of the built site directory, ending in /")
    parser.add_argument("--channel", help="Installed Chromium channel, e.g. chrome")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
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
            assert examples and len({href for _, href in examples}) == len(examples)
            for label, href in examples:
                item = page.get_by_role("link", name=label, exact=True)
                item.focus()
                page.keyboard.press("Enter")
                expect(page.locator(".detail h1")).to_have_text(label, timeout=60000)
                expect(page).to_have_title(f"{label} — ProteinTraitsMech")
                expect(page.locator(".detail .cid")).to_have_text(unquote(href.split("=", 1)[1]))
                expect(page.locator(".causal-figure svg").first).to_be_visible()
                back = page.get_by_role("link", name=re.compile("back to catalytic diagrams"))
                back.focus()
                page.keyboard.press("Enter")
                expect(heading).to_be_focused()
                expect(page).to_have_title(catalogue_title)
            assert not errors, errors
            print(f"{width}px: both entry points, {len(examples)} named diagrams, keyboard return")
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
