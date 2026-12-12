"""Check the ProteinTraitsMech record-content pilot (2026-12-12).

Inputs: built docs/data shards and their source YAML, or a served candidate and baseline
manifest. Output: source/strip agreement, full-cohort IDs, first-page payload and timings.
Run with the source checkout's Python (PyYAML), or uv run --no-project --with playwright
--with PyYAML python for the Chrome checks. The check only reads the sources and sites.
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import yaml


ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "docs" / "data"
KEYS = ("evidence", "synonyms", "cross-references")
NAMES = {"+": "present", "-": "missing", "?": "unassessed", "/": "inapplicable"}


def read_json(path):
    return json.loads(path.read_bytes())


def load_release():
    manifest = read_json(DATA / "facets.json")
    assert [f["key"] for f in manifest["content"]["profile"]["features"]] == list(KEYS)
    records = {}
    for shard in manifest["shards"]:
        part = read_json(DATA / shard["file"])
        assert len(part) == shard["count"]
        assert shard["firstId"] == min(row["id"] for row in part)
        patterns = set()
        for row in part:
            rid, vector = row["id"], row["cf"]
            assert len(vector) == len(KEYS) and set(vector) <= set(NAMES)
            assert rid not in records
            records[rid] = (vector, row["cat"], shard["file"])
            patterns.add(vector)
        assert set(shard["contentVectors"]) == patterns
    assert len(records) == manifest["total"]
    for i, key in enumerate(KEYS):
        counts = Counter(NAMES[v[i]] for v, _, _ in records.values())
        expected = manifest["content"]["counts"][key]
        assert {state: counts[state] for state in NAMES.values()} == expected
        assert 0 < counts["present"] < len(records)
        print(key, dict(counts))
    return manifest, records


def check_sources(records):
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    seen = set()
    for path in (ROOT / "data" / "traits").rglob("*.yaml"):
        row = yaml.load(path.read_bytes(), Loader=loader)
        rid = row["identifier"]
        assert rid not in seen
        seen.add(rid)
        present = (
            any(str(e.get("reference") or "").strip() for e in row.get("evidence") or []),
            any(str(s.get("synonym_text") or "").strip() for s in row.get("synonyms") or []),
            any(str(x).strip() for x in row.get("xrefs") or []),
        )
        assert records[rid][0] == "".join("+" if flag else "-" for flag in present), rid
    assert seen == records.keys()
    print(f"All {len(seen):,} source IDs and {len(seen) * len(KEYS):,} assessments matched.")


def browser_checks(site, baseline, manifest, records, screenshots):
    from playwright.sync_api import expect, sync_playwright

    selected = {rid for rid, (v, _, _) in records.items() if v[0] == "+" and v[1] == "-"}
    ordered = sorted(selected)
    assert len(selected) > 120 and len({records[rid][2] for rid in selected}) > 1
    sizes = {shard["file"]: shard["bytes"] for shard in manifest["shards"]}
    mixed = {"content-evidence": "present", "content-synonyms": "missing"}
    query_url = site + "#" + urlencode(mixed)
    print(f"Mixed cohort has {len(selected):,} records across "
          f"{len({records[rid][2] for rid in selected})} shards.")
    with sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        for width, height in ((1280, 880), (390, 844)):
            with chrome.new_context(viewport={"width": width, "height": height}) as context:
                page = context.new_page()
                page.set_default_timeout(30000)
                errors, requests = [], []
                page.on("pageerror", lambda event, errors=errors: errors.append(str(event)))
                page.on("request", lambda r, requests=requests: requests.append(urlsplit(r.url).path))
                page.goto(site)
                form = page.get_by_role("group", name="Record content")
                expect(form).to_be_visible()
                assert not [url for url in requests if "/records." in url or "/detail/" in url]
                started = time.monotonic()
                page.goto(query_url)
                cards = page.locator("#results .card")
                ids = cards.locator(".cid")
                expect(ids.first).to_have_text(ordered[0])
                expect(page.locator(".results-header .summary").first).to_contain_text(
                    f"{len(selected):,} records")
                assert ids.all_text_contents() == ordered[:60]
                assert not errors, errors
                loaded = {Path(url).name for url in requests if Path(url).name in sizes}
                assert len(loaded) < len(manifest["shards"])
                assert not any("/detail/" in url for url in requests)
                print(f"{width}px: first 60 mixed matches in {time.monotonic()-started:.2f}s; "
                      f"{len(loaded)} shards / {sum(sizes[s] for s in loaded):,} raw bytes")
                for rid, card in zip(ordered, cards.all()):
                    cells = card.locator(".mech-content-strip > [data-feature]")
                    assert cells.evaluate_all(
                        "rows => rows.map(e => [e.dataset.feature, e.dataset.state])"
                    ) == [[key, NAMES[code]] for key, code in zip(KEYS, records[rid][0])]
                if screenshots:
                    screenshots.mkdir(parents=True, exist_ok=True)
                    cards.first.scroll_into_view_if_needed()
                    page.screenshot(path=screenshots / f"proteintraits-cards-{width}.png")
                page.get_by_role("button", name="Next ›").first.click()
                expect(ids.first).to_have_text(ordered[60])
                assert ids.all_text_contents() == ordered[60:120]
                page.reload()
                expect(ids.first).to_have_text(ordered[60])
                assert ids.all_text_contents() == ordered[60:120]
                cards.first.locator("a.card-main").click()
                expect(page.locator("#record-title")).to_be_visible()
                expect(page.locator("dt").filter(has_text="Evidence").first).to_be_visible()
                expect(page.locator("dt").filter(has_text="Synonyms")).to_have_count(0)
                page.go_back()
                expect(ids.first).to_have_text(ordered[60])
                expect(form.get_by_label("Evidence references")).to_have_value("present")
                control = form.get_by_label("Synonyms")
                control.focus()
                expect(control).to_be_focused()
                page.goto(site + "#content-synonyms=unassessed")
                expect(page.locator("#results")).to_contain_text("No records match")
                page.get_by_role("button", name="Clear all").press("Enter")
                expect(page.locator(".axis-cards")).to_be_visible()
                assert not errors, errors
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        if baseline:
            before = read_json(baseline)
            assert before["total"] == manifest["total"]
            before_bytes = sum(s["bytes"] for s in before["shards"])
            after_bytes = sum(sizes.values())
            print(f"Complete listing: {before_bytes:,} baseline bytes, {after_bytes:,} candidate bytes.")
        chrome.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-sources", action="store_true")
    parser.add_argument("--site", help="URL of the candidate browse.html")
    parser.add_argument("--baseline-manifest", type=Path)
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    manifest, records = load_release()
    if args.verify_sources:
        check_sources(records)
    if args.site:
        browser_checks(args.site, args.baseline_manifest, manifest, records, args.screenshots)


if __name__ == "__main__":
    main()
