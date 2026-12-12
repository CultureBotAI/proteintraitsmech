"""Render a Mech tree JSON snapshot to standalone HTML (Mech tree skill, 2026-12-12).

Run with an input JSON file and --output tree.html. The page embeds the common
tree view, private data and styles, and can be opened directly from disk.
"""

import argparse
import html
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit


ASSETS = Path(__file__).resolve().parents[1] / "assets"


def text_value(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


def optional_url(row, field):
    if "url" not in row:
        return
    url = text_value(row["url"], f"{field}.url")
    if "\\" in url or any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in url):
        raise ValueError(f"{field}.url has unsafe characters")
    try:
        parsed = urlsplit(url)
        # urlsplit validates the port only when that component is accessed.
        parsed.port
    except ValueError as error:
        raise ValueError(f"{field}.url is invalid") from error
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username is not None:
        raise ValueError(f"{field}.url must be an absolute HTTP(S) URL without credentials")


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get("records"), list):
        raise ValueError("expected an object containing a records array")
    text_value(data.get("title"), "title")
    ids = set()
    for index, record in enumerate(data["records"]):
        field = f"records[{index}]"
        if not isinstance(record, dict):
            raise ValueError(f"{field} must be an object")
        for key in ("id", "label", "group"):
            text_value(record.get(key), f"{field}.{key}")
        if record["id"] in ids:
            raise ValueError(f"duplicate record ID {record['id']!r}")
        ids.add(record["id"])
        categories = record.get("categories")
        if not isinstance(categories, list) or not categories:
            raise ValueError(f"{field}.categories must be a nonempty array")
        for category in categories:
            text_value(category, f"{field}.categories[]")
        if len(set(categories)) != len(categories):
            raise ValueError(f"{field}.categories repeats a category")
        optional_url(record, field)
        relations = record.get("relations", [])
        if not isinstance(relations, list):
            raise ValueError(f"{field}.relations must be an array")
        for number, relation in enumerate(relations):
            location = f"{field}.relations[{number}]"
            if not isinstance(relation, dict):
                raise ValueError(f"{location} must be an object")
            for key in ("predicate", "target"):
                text_value(relation.get(key), f"{location}.{key}")
            if "label" in relation:
                text_value(relation["label"], f"{location}.label")
            optional_url(relation, location)


def render(data):
    validate(data)
    # HTML tokenization precedes JSON parsing; a literal end tag can close a script
    # of any MIME type. JSON escapes preserve the original text after JSON.parse.
    payload = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    payload = payload.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    css = (ASSETS / "mech-tree.css").read_text(encoding="utf-8")
    view = (ASSETS / "mech-tree.js").read_text(encoding="utf-8")
    adapter = (ASSETS / "portable-adapter.js").read_text(encoding="utf-8")
    title = html.escape(data["title"])
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>{title}</title><style>{css}</style></head>
<body class="mt-page"><main class="mt-wrap"><header class="mt-intro"><h1>{title}</h1></header>
<div id="mech-tree"></div><noscript>Enable JavaScript to explore the tree.</noscript></main>
<script id="mech-tree-data" type="application/json">{payload}</script>
<script>{view}</script>
<script>{adapter}</script>
<script>MechTree.mount(document.getElementById("mech-tree"),
  createPortableTree(JSON.parse(document.getElementById("mech-tree-data").textContent)));</script>
</body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Neutral Mech tree JSON snapshot")
    parser.add_argument("--output", type=Path, required=True, help="Standalone .html output")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html" or args.input.resolve() == args.output.resolve():
        parser.error("choose a separate .html output")
    temp_path = None
    try:
        page = render(json.loads(args.input.read_text(encoding="utf-8")))
        with NamedTemporaryFile("w", dir=args.output.parent, encoding="utf-8", delete=False) as stream:
            temp_path = stream.name
            stream.write(page)
        os.replace(temp_path, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    finally:
        if temp_path is not None:
            Path(temp_path).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
