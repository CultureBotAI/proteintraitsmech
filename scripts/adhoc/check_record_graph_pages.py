"""Check the record diagrams for ProteinTraitsMech PR #1533 (2026-12-10).
Read a built or hosted Pages URL, exercise its normal record route, and print counts.
Use --preview-assets to exercise local JS and CSS against a hosted site's graph sidecars.
"""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Record permalink for a graph-bearing example")
    parser.add_argument("--preview-assets", action="store_true")
    parser.add_argument("--channel", help="Optional installed browser, e.g. chrome")
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=args.channel)
        for width in (1280, 390):
            page = browser.new_page(viewport={"width": width, "height": 800})
            errors = []
            page.on("pageerror", lambda error, *, captured=errors: captured.append(str(error)))
            if args.preview_assets:
                for name in ("browse.css", "browse.js"):
                    page.route("**/" + name, lambda route: route.fulfill(path=ROOT / "docs" / route.request.url.rsplit("/", 1)[-1]))
            page.goto(args.url)
            figures = page.locator(".causal-figure")
            figures.first.wait_for(timeout=90000)
            for figure in figures.all():
                svg = figure.get_by_role("img")
                assert svg.get_attribute("aria-labelledby")
                nodes = svg.locator(".causal-node")
                edges = svg.locator(".causal-edge path")
                assert nodes.count() > 0 and edges.count() == figure.locator(".causal-key li").count()
                assert edges.evaluate_all("""paths => paths.every(p => {
                  const id = p.getAttribute('marker-end').slice(5, -1);
                  return p.ownerSVGElement.querySelector('marker').id === id;
                })""")
                assert nodes.evaluate_all("""groups => groups.every(group => {
                  const box = group.querySelector('text').getBBox();
                  return box.x >= 0 && box.x + box.width <= group.querySelector('circle').cx.baseVal.value;
                })"""), "node label outside diagram"
                region = figure.get_by_role("region")
                region.focus()
                assert region.evaluate("region => document.activeElement === region")
                assert region.evaluate("region => region.getBoundingClientRect().right <= innerWidth"), "graph overflows page"
                summary = figure.locator("summary")
                summary.focus()
                page.keyboard.press("Enter")
                assert figure.locator("details").evaluate("d => d.open && d.querySelector('dl.structured-data') !== null")
                print(f"{width}px: {nodes.count()} nodes, {edges.count()} directed edges, evidence accessible")
            assert not errors, errors
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
