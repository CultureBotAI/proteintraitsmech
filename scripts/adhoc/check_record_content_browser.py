"""Check the ProteinTraitsMech record-content pilot (2026-12-12).

Inputs: built docs/data shards and their source YAML, or a served candidate and baseline
manifest. Output: source/strip agreement, full-cohort IDs, first-page payload and timings.
Run with the source checkout's Python (PyYAML), or uv run --no-project --with playwright
--with PyYAML python for the Chrome checks. The check only reads the sources and sites.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import time
from collections import Counter
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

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


def source_vectors():
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    vectors = {}
    for path in (ROOT / "data" / "traits").rglob("*.yaml"):
        row = yaml.load(path.read_bytes(), Loader=loader)
        rid = row["identifier"]
        assert rid not in vectors
        present = (
            any(str(e.get("reference") or "").strip() for e in row.get("evidence") or []),
            any(str(s.get("synonym_text") or "").strip() for s in row.get("synonyms") or []),
            any(str(x).strip() for x in row.get("xrefs") or []),
        )
        vectors[rid] = "".join("+" if flag else "-" for flag in present)
    return vectors


def receipt(vectors):
    pairs = json.dumps(sorted(vectors.items()), ensure_ascii=False, separators=(",", ":"))
    tree = subprocess.check_output(["git", "rev-parse", "HEAD:data/traits"], cwd=ROOT, text=True).strip()
    return {"traits_tree": tree, "features": list(KEYS), "records": len(vectors),
            "sha256": hashlib.sha256(pairs.encode()).hexdigest()}


def browser_checks(site, baseline, baseline_site, manifest, records, screenshots):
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
        categories = Counter(c for shard in manifest["shards"] for c in shard["categories"])
        sample = min((s for s in manifest["shards"] if len(s["categories"]) == 1
                      and categories[s["categories"][0]] == 1), key=lambda shard: shard["bytes"])
        cat = sample["categories"][0]
        native = site + "#" + urlencode({"cat": cat})
        signed = native + "&content-evidence=present"

        def damage_vector(route):
            part = route.fetch().json()
            part[0]["cf"] = "invalid"
            route.fulfill(json=part)

        for fault in ("helper", "profile", "legacy", "counts", "vector"):
            with chrome.new_context() as context:
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                if fault == "helper":
                    page.route("**/record-facets.js", lambda route: route.abort())
                elif fault == "vector":
                    page.route("**/" + sample["file"], damage_vector)
                else:
                    def damage_metadata(route):
                        payload = route.fetch().json()
                        if fault == "legacy":
                            del payload["content"]
                        elif fault == "counts":
                            del payload["content"]["counts"]["evidence"]
                        else:
                            payload["content"]["profile"]["version"] = 0
                        route.fulfill(json=payload)
                    page.route("**/facets.json", damage_metadata)
                page.goto(native)
                expect(page.locator(".card")).to_have_count(min(60, sample["count"]))
                expect(page.locator(".summary").first).to_contain_text(f"{sample['count']:,} record")
                expect(page.locator(".card .mech-content-strip")).to_have_count(0)
                page.goto(signed)
                expect(page.locator("#content-results-status")).to_contain_text("unavailable")
                expect(page.locator(".card")).to_have_count(0)
                assert "content-evidence=present" in page.url
                page.locator("#clear-facets").click()
                expect(page.locator(".landing")).to_be_visible()
                assert "content-evidence=" not in page.url and not errors, errors
        with chrome.new_context() as context:
            page = context.new_page()
            page.goto(site)
            expect(page.locator(".axis-cards")).to_be_visible()
            note = page.locator("#facet-info-text")
            native_note = note.inner_text()
            counts = page.locator("#facet-scroll .facet-item .count")
            native_counts = counts.all_text_contents()
            assert native_counts
            page.route("**/records.*.json", damage_vector)
            page.goto(site + "#content-evidence=present")
            expect(page.locator("#content-results-status")).to_contain_text("unavailable")
            expect(note).to_have_text(native_note)
            assert counts.all_text_contents() == native_counts, "Native sidebar retained content-filtered counts"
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
                status = page.locator("#content-results-status")
                expect(status).to_be_empty()
                assert not [url for url in requests if "/records." in url or "/detail/" in url]
                started = time.monotonic()
                page.goto(query_url)
                cards = page.locator("#results .card")
                ids = cards.locator(".cid")
                expect(ids.first).to_have_text(ordered[0])
                expect(page.locator(".results-header .summary").first).to_contain_text(
                    f"{len(selected):,} records")
                expect(status).to_contain_text(f"{len(selected):,} matching records")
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
                expect(page.locator(".detail .cid")).to_have_text(ordered[60])
                expect(status).to_be_empty()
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
                expect(status).to_be_empty()
                expect(control.locator('option[value="unassessed"]')).to_have_count(0)
                page.goto(site + "#content-synonyms=invalid")
                expect(control.locator("option:checked")).to_have_text("Any")
                assert "content-synonyms" not in page.url
                if width == 1280:
                    sample_ids = {
                        next(rid for rid, (vector, _, _) in records.items() if vector[i] == code)
                        for i in range(len(KEYS)) for code in ("+", "-")
                    }
                    for rid in sorted(sample_ids):
                        page.goto(site + "#record=" + quote(rid, safe=""))
                        expect(page.locator(".detail .cid")).to_have_text(rid)
                        expect(page.get_by_text("Record details could not be loaded.", exact=False)).to_have_count(0)
                        actual = (
                            bool(page.locator("dt").filter(has_text="Evidence (").count()),
                            bool(page.get_by_text("Synonyms", exact=True).and_(page.locator("dt")).count()),
                            bool(page.locator('dt:text-is("Cross-references") + dd li').count()),
                        )
                        assert "".join("+" if present else "-" for present in actual) == records[rid][0]
                    # Use two native single-shard queries to verify the prior
                    # count clears when a new fetch fails, then succeeds on Retry.
                    categories = Counter(s["categories"][0] for s in manifest["shards"])
                    small = sorted((s for s in manifest["shards"]
                                    if categories[s["categories"][0]] == 1),
                                   key=lambda s: s["bytes"])
                    with chrome.new_context() as failure_context:
                        failure = failure_context.new_page()
                        failure.goto(site + "#" + urlencode({"cat": small[0]["categories"][0]}))
                        region = failure.locator("#content-results-status")
                        expect(region).to_contain_text("matching records")
                        failure.route("**/" + small[1]["file"], lambda r: r.fulfill(status=503), times=1)
                        failure.goto(site + "#" + urlencode({"cat": small[1]["categories"][0]}))
                        expect(failure.get_by_role("button", name="Retry")).to_be_visible()
                        expect(region).to_be_empty()
                        failure.get_by_role("button", name="Retry").click()
                        expect(region).to_contain_text(f"{small[1]['count']:,} matching records")
                assert not errors, errors
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        if baseline:
            before = read_json(baseline)
            assert before["total"] == manifest["total"]
            before_bytes = sum(s["bytes"] for s in before["shards"])
            after_bytes = sum(sizes.values())
            print(f"Complete listing: {before_bytes:,} baseline bytes, {after_bytes:,} candidate bytes.")
            if baseline_site:
                # Same native query and cohort in both releases. Report network
                # environments and timings separately instead of attributing them to JS.
                by_category = Counter(cat for _, cat, _ in records.values())
                single = [s for s in before["shards"] if len(s["categories"]) == 1
                          and s["count"] == by_category[s["categories"][0]] and s["count"] > 60]
                sample = min(single, key=lambda shard: shard["bytes"])
                category = sample["categories"][0]
                for label, url, release in (("baseline", baseline_site, before), ("candidate", site, manifest)):
                    with chrome.new_context() as context:
                        page = context.new_page()
                        requests = set()
                        page.on("request", lambda r, seen=requests: seen.add(Path(urlsplit(r.url).path).name))
                        started = time.monotonic()
                        page.goto(url + "#" + urlencode({"cat": category}))
                        expect(page.locator(".summary").first).to_contain_text(f"{sample['count']:,} records")
                        expect(page.locator(".card")).to_have_count(60)
                        fetched = [s for s in release["shards"] if s["file"] in requests]
                        assert len(fetched) == 1
                        print(f"{label} {urlsplit(url).netloc}: {category} first result page in "
                              f"{time.monotonic()-started:.2f}s / {fetched[0]['bytes']:,} raw listing bytes")
                        if label == "candidate":
                            sample_ids = [rid for rid in records if records[rid][1] == category]
                            probe = sorted(sample_ids)[-1]
                            state = NAMES[records[probe][0][0]]
                            match_ids = {rid for rid in sample_ids if NAMES[records[rid][0][0]] == state}
                            constraints = {"cat": category, "content-evidence": state, "sort": "label-desc"}
                            page.goto(url + "#" + urlencode(constraints))
                            expect(page.locator(".summary").first).to_contain_text(f"{len(match_ids):,} record")
                            sort_ok = page.locator(".card h3").evaluate_all(
                                "rows => rows.every((r,i) => !i || rows[i-1].textContent.localeCompare(r.textContent) >= 0)"
                            )
                            assert sort_ok
                            page.get_by_role("searchbox").fill(probe)
                            expect(page.locator(".card .cid").filter(has_text=re.compile(f"^{re.escape(probe)}$"))).to_be_visible()
        chrome.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-source-receipt", type=Path,
                        help="Independently scan the full YAML release and write a compact receipt")
    parser.add_argument("--compare-source-receipt", type=Path,
                        help="Compare every released ID and state to the independently scanned YAML")
    parser.add_argument("--site", help="URL of the candidate browse.html")
    parser.add_argument("--baseline-manifest", type=Path)
    parser.add_argument("--baseline-site", help="Browse URL serving the baseline manifest")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    if args.write_source_receipt:
        output = receipt(source_vectors())
        args.write_source_receipt.write_text(json.dumps(output, indent=2) + "\n")
        print(f"Source receipt for {output['records']:,} YAML records: {output['sha256']}")
        return
    manifest, records = load_release()
    if args.compare_source_receipt:
        expected = read_json(args.compare_source_receipt)
        assert expected == receipt({rid: v for rid, (v, _, _) in records.items()})
        print(f"All {len(records):,} source IDs and {len(records) * len(KEYS):,} states matched.")
    if args.site:
        browser_checks(args.site, args.baseline_manifest, args.baseline_site, manifest, records,
                       args.screenshots)


if __name__ == "__main__":
    main()
