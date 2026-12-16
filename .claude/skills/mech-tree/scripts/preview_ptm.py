"""Build a double-clickable trait tree using the published PTM index (Mech tree, 2026-12-12).

Read the current viewer, adapter, style and page shell from --docs. Write one
HTML file to --output. Record shards are fetched as needed when the file opens.
"""

import argparse
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


PUBLIC_SITE = "https://culturebotai.github.io/proteintraitsmech/"


def inline_asset(page, marker, replacement):
    if page.count(marker) != 1:
        raise ValueError(f"expected one {marker} in trait-tree.html")
    return page.replace(marker, replacement)


def render(docs):
    page = (docs / "trait-tree.html").read_text(encoding="utf-8")
    # Ordinary site navigation goes to Pages. Fragment-based tree navigation
    # must continue resolving against the local file, so omit a <base> tag.
    for destination in ("browse.html", "index.html", "map.html"):
        page = page.replace(f'href="{destination}', f'href="{PUBLIC_SITE}{destination}')
    page = page.replace('href="trait-tree.html"', 'href="#"')
    css = (docs / "mech-tree.css").read_text(encoding="utf-8")
    page = inline_asset(page, '<link rel="stylesheet" href="mech-tree.css">', f"<style>{css}</style>")
    for name in ("theme-toggle.js", "mech-tree.js", "trait-tree-adapter.js"):
        code = (docs / name).read_text(encoding="utf-8")
        if "</script" in code.lower():
            raise ValueError(f"unexpected closing script tag in {name}")
        script = f"<script>{code}</script>"
        if name == "trait-tree-adapter.js":
            script = f'<script>window.PTM_TREE_BASE = "{PUBLIC_SITE}";</script>\n' + script
        page = inline_asset(page, f'<script src="{name}"></script>', script)
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, default=Path("docs"), help="ProteinTraitsMech docs directory")
    parser.add_argument("--output", type=Path, required=True, help="Separate .html output")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html" or args.output.resolve() == (args.docs / "trait-tree.html").resolve():
        parser.error("choose a separate .html output")
    temp_path = None
    try:
        page = render(args.docs)
        with NamedTemporaryFile("w", dir=args.output.parent, encoding="utf-8", delete=False) as stream:
            temp_path = Path(stream.name)
            stream.write(page)
        os.replace(temp_path, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
