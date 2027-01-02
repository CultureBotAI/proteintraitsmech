#!/usr/bin/env python3
"""Restore the cross-references `clean_abstract` deleted from definitions (#159).

Every seeder that reads an InterPro abstract stripped inline `<db_xref/>`
elements along with the markup, deleting the accession the sentence was about:

    This domain is usually find associated with <db_xref db="PFAM" dbkey="PF07730"/> .
    ->  This domain is usually find associated with .

`interpro_text.clean_abstract` now substitutes those as CURIEs. This rewrites the
records already on disk.

WHY NOT JUST RE-SEED
--------------------
A `--force` re-seed goes through `record_io.write_record` -> `merge_on_reseed`,
which for a curated record restores `CURATED_SCALARS` from the file -- so
`definition` reverts to the damaged text -- and drops the fresh `definitions[]`
entry as a same-source restatement (#148). The re-seed would report success and
change nothing. This is an in-place edit and writes directly.

THE SAFETY GATE
---------------
A record is rewritten only when its stored definition is byte-identical to what
the OLD cleaner produced from the same abstract. That proves the text is
untouched seeder output; anything a curator has edited no longer matches and is
skipped. The old cleaner is reproduced here verbatim rather than imported,
because the point is to compare against behaviour that no longer exists.

Dry-run by default; --apply writes.
"""
from __future__ import annotations

import argparse
import gzip
import html
import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trait_yaml import YAML_LOADER  # noqa: E402

from interpro_text import clean_abstract  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
INTERPRO = REPO_ROOT / "data" / "raw" / "interpro" / "interpro.xml.gz"
TRAITS = REPO_ROOT / "data" / "traits"
DEF_CAP = 1800

_IPR_IN_SOURCE = re.compile(r"(IPR\d{6})")
_DEF = re.compile(r"^definition: >-\r?\n  ([^\r\n]*)\r?$", re.M)
# The detector recognizes more block styles than the single-line rewrite.
# Only report a wrapped definition after identifying its InterPro source,
# finding the raw abstract and matching repairable old output. A curator's
# revised text and definitions already correct are outside this check.
_BLOCK_HEADER = r"^definition:[ \t]*[|>](?:[1-9][-+]?|[-+][1-9]?)?[ \t]*(?:#[^\n]*)?\r?\n"
_CONTENT_LINE = r"(?:[ \t]*\r?\n)*[ \t]+\S.*(?:\n|$)"
_DEF_MULTILINE = re.compile(_BLOCK_HEADER + rf"(?:{_CONTENT_LINE}){{2,}}", re.M)
_DEF_OTHER = re.compile(_BLOCK_HEADER + _CONTENT_LINE, re.M)
_SRC = re.compile(r"^definition_source: (.*)$", re.M)
_IDENT = re.compile(r"^identifier: (\S+)", re.M)


def old_clean_string(raw: str) -> str:
    """seed_panther / seed_interpro_members, before #159."""
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = html.unescape(txt)
    txt = re.sub(r"\[\s*(,\s*)*\]", "", txt)
    txt = re.sub(r"\s+([.,;:])", r"\1", txt)
    return " ".join(txt.split())


def old_clean_element(raw: str) -> str:
    """seed_interpro, before #159: itertext() plus a wider bracket sweep.

    `itertext()` yields only text nodes, so an empty `<db_xref/>` contributed
    nothing at all -- which is why InterPro's own records show no empty-paren
    tell while PANTHER's do. Same deletion, different leftovers.
    """
    txt = re.sub(r"<[^>]+>", " ", raw)
    txt = html.unescape(txt)
    txt = " ".join(txt.split())
    txt = re.sub(r"\s*[\[(]\s*(?:,\s*)*[\])]", "", txt)
    return " ".join(txt.split())


def interpro_abstracts() -> dict[str, str]:
    """InterPro accession -> the RAW abstract XML, so both cleaners can run."""
    if not INTERPRO.exists():
        print(f"missing {INTERPRO} — run `just fetch-interpro`", file=sys.stderr)
        raise SystemExit(2)
    out: dict[str, str] = {}
    cur = None
    inabs = False
    buf: list[str] = []
    ent = re.compile(r'<interpro id="(IPR\d+)"')
    with gzip.open(INTERPRO, "rt", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = ent.search(line)
            if m:
                cur, inabs, buf = m.group(1), False, []
                continue
            if cur is None:
                continue
            a = re.search(r"<abstract[^>]*>", line)
            if a:
                inabs = "</abstract>" not in line
                body = ([] if inabs
                        else [line[a.end():].split("</abstract>", 1)[0]])
                buf = body
                if not inabs:
                    out[cur] = " ".join(buf)
                continue
            if inabs:
                if "</abstract>" in line:
                    inabs = False
                    out[cur] = " ".join(buf)
                else:
                    buf.append(line)
    return out


def _cap(text: str) -> str:
    """seed_interpro's cap: truncate and mark it."""
    return text[: DEF_CAP - 1].rstrip() + "…" if len(text) > DEF_CAP else text


def _slice(text: str) -> str:
    """seed_panther's and seed_interpro_members' cap: a plain slice, no marker.

    Two different truncations of the same abstract, so a repair that models only
    one silently skips every long record seeded by the other -- 271 of 2,394 in
    HAMAP alone, which is what surfaced this.
    """
    return text[:DEF_CAP]


def _collapse(text: str) -> str:
    """What `folded()` writes: whitespace collapsed to single spaces."""
    return " ".join(text.split())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("path", nargs="?", default=str(TRAITS))
    args = ap.parse_args()

    abstracts = interpro_abstracts()
    print(f"InterPro abstracts indexed: {len(abstracts):,}", file=sys.stderr)

    repaired = already = unchanged = skipped = 0
    restored = stranded = 0
    paths = sorted(Path(args.path).rglob("*.yaml"))
    limited = False
    for index, path in enumerate(paths, 1):
        text = path.read_bytes().decode("utf-8")
        sm, dm = _SRC.search(text), _DEF.search(text)
        if not sm:
            continue
        # Only the seeder's one-line layout is safe to splice. Other styles
        # still participate in the same full-text eligibility check.
        layout = _DEF_MULTILINE.search(text)
        if not dm or dm[1][:1].isspace():
            layout = layout or _DEF_OTHER.search(text)
            if not layout:
                continue
        src = sm.group(1)
        if "InterPro" not in src:
            continue
        # Two shapes. Member-DB seeders name the entry in the source
        # ("InterPro:IPR012345 abstract (...)"); seed_interpro writes a bare
        # `definition_source: InterPro` and the accession is the record's own
        # identifier. Keying only on the source excluded all 21,357 of the
        # latter -- the largest single group of affected records.
        ipr_m = _IPR_IN_SOURCE.search(src)
        if ipr_m is None:
            im = _IDENT.search(text)
            ipr_m = _IPR_IN_SOURCE.search(im.group(1)) if im else None
        raw = abstracts.get(ipr_m.group(1)) if ipr_m else None
        if raw is None:
            continue
        new = clean_abstract(raw)
        # Compare the complete block with the seeder's output. The normalized
        # value is for eligibility only, never for replacement in the file.
        current = _collapse(layout[0].partition("\n")[2]) if layout else dm[1]
        # Two old cleaners produced two different strings from one abstract;
        # a record could have come from either.
        olds = (old_clean_string(raw), old_clean_element(raw))
        # THREE truncation variants, not two. `folded()` collapses whitespace on
        # the way to disk, so a plain slice that happens to end on a space
        # reaches the file one character shorter -- 1,799 where the slice is
        # 1,800. Matching only the uncollapsed forms left those records
        # permanently unrepairable, which is what the residual `( )` records
        # turned out to be.
        candidates = {g(f(o)) for o in olds for f in (_cap, _slice, str)
                      for g in (str, _collapse)}
        # Reproduce the cap the record was written with, so a repaired long
        # definition keeps the same length policy it had.
        capped_new = _slice(new) if current in {_slice(o) for o in olds} | \
            {_collapse(_slice(o)) for o in olds} else _cap(new)
        if current in (capped_new, new, _cap(new), _slice(new),
                       _collapse(capped_new)):
            already += 1
            continue
        if current not in candidates:
            skipped += 1                  # curated, or from a different release
            continue
        if capped_new == current:
            unchanged += 1
            continue

        if layout:
            stranded += 1
            print(f"  STRANDED {path.name}: cannot safely rewrite this definition layout")
            continue

        # A title, quotation or history entry can contain the same words.
        # Check uniqueness only for files that would actually be rewritten.
        root = yaml.compose(text, Loader=YAML_LOADER)
        if sum(k.value == "definition" for k, _ in root.value) != 1:
            stranded += 1
            print(f"  STRANDED {path.name}: ambiguous definition")
            continue
        out = text[:dm.start(1)] + capped_new + text[dm.end(1):]
        if args.apply:
            # In-place edit, not a re-seed: merge_on_reseed would revert it (#148).
            path.write_bytes(out.encode("utf-8"))
        repaired += 1
        restored += len(re.findall(r'<db_xref\s', raw))
        if args.limit and repaired >= args.limit and index < len(paths):
            limited = True
            break

    verb = "repaired" if args.apply else "would repair"
    print(f"{verb}: {repaired:,} records; ~{restored:,} cross-references restored")
    print(f"  already correct                 : {already:,}")
    if unchanged:
        print(f"  no change once re-cleaned       : {unchanged:,}")
    if skipped:
        print(f"  skipped (curated or unmatched)  : {skipped:,}")
    if limited:
        print(f"  PARTIAL: stopped at --limit {args.limit}. The remaining files are unscanned."
              " Re-run without --limit for a complete stranded-record check.")
    if stranded:
        print(f"FAIL: {stranded:,} eligible definition(s) require manual repair.")
    if not args.apply:
        print("dry run -- pass --apply to write")
    if limited:
        return 2
    return 1 if stranded else 0


if __name__ == "__main__":
    raise SystemExit(main())
