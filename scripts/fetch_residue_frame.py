#!/usr/bin/env python3
"""Residue-frame sidecar for the exemplar proteins (issue #7, phase 10).

`build_sequence_structure_alignment.py` (Path 1) links two trait records when
they share a `canonical_examples` protein **and overlap on that protein's UniProt
residue coordinates**. Its offline `stored` provider reads those coordinates from
`canonical_examples[].sequence` and `[].features`.

Phases 5-9 added `SWISSPROT_PROFILE` exemplars to ~131,700 records, which made
34,227 proteins shared by two or more records — a large new supply of candidate
pairs. But those exemplars carry no sequence and no features: **33 records in the
whole corpus have a stored sequence.** So Path 1 cannot see any of it.

Inlining sequences and feature tables into every record would repeat the same
protein hundreds of times (one protein is an exemplar of up to 574 records) and
add tens of MB of YAML. This fetches them once into a sidecar keyed by accession
instead, which a new `profile` provider reads.

Output: `data/raw/align_cache/residue_frame.json` (gitignored, regenerable)
  {"<ACC>": {"seq": "MSTA…", "ft": [[start, end, "<trait_category>"], …]}, …}

Feature types are routed to the same trait categories `seed_uniprot.py` targets,
so a sidecar interval is comparable to a record's own `trait_category` exactly as
a stored `features[]` entry would be. The routing table is *not* shared with that
seeder: it is keyed on UniProt's JSON labels rather than flat-file FT keywords,
and it deliberately drops two of the seeder's types (see `_UNROUTED`) because a
category match on them localizes falsely.

Bounded by --query / --organisms (same shorthand as build_swissprot_profiles).
Dry-run unless --apply. Stdlib-only.

`_meta.completeness` (issue #1070) records the queries and whether each paginated
to its end: a query cut short by --limit or by a failed page makes it
`complete: false`. A top-up-only run inherits the stamp of the frame it extends,
and leaves an unstamped frame unstamped (#1108). A failed top-up makes a stamped
frame incomplete until retried. Only successful lookups can confirm absence.
The printed content digest (`sidecar.content_sha256`, issue #1071) ignores the
build date, so it is what a byte-pinned consumer can pin across rebuilds.

  just fetch-residue-frame --organisms --apply
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sidecar  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
OUT = REPO_ROOT / "data" / "raw" / "align_cache" / "residue_frame.json"

# UniProt's JSON feature `type` is a human-readable label ("Active site",
# "Disulfide bond"), NOT the flat-file FT keyword ("ACT_SITE", "DISULFID"). Keys
# here are those labels normalised to lowercase alphanumerics, because keying off
# the flat-file names silently dropped active sites, binding sites, modified
# residues, disulfides and glycosylation — every category Path 1 most needs.
FT_CATEGORY = {
    "activesite":       "STRUCT_ACTIVE_SITE",
    "bindingsite":      "STRUCT_BINDING_SITE",   # re-routed to metal below
    "site":             "STRUCT_BINDING_SITE",
    "disulfidebond":    "STRUCT_DISULFIDE",
    "modifiedresidue":  "SEQ_MODIFIED_RESIDUE",
    "glycosylation":    "SEQ_GLYCOSYLATION_SITE",
    "lipidation":       "SEQ_LIPIDATION_SITE",
    "crosslink":        "SEQ_CROSSLINK_SITE",
    "signal":           "SEQ_SIGNAL_PEPTIDE",
    "transitpeptide":   "SEQ_TRANSIT_PEPTIDE",
    "propeptide":       "SEQ_PROPEPTIDE",
    "compositionalbias": "SEQ_COMPOSITION",
    "motif":            "SEQ_MOTIF",
    "shortsequencemotif": "SEQ_MOTIF",
}

# Deliberately NOT routed, because a category match would localize a record
# falsely rather than precisely:
#   • Domain — 12,055 of 30,574 proteins carry more than one, so a category match
#     would assign a record every domain of the protein rather than its own. The
#     right coordinate source for a domain/family record is the `interpro`
#     provider, which knows *which* signature matched *where*.
#   • Helix / Beta strand / Turn — per-protein secondary-structure elements, tens
#     per protein (they were 75% of a first cut's intervals). Matching a
#     STRUCT_SECONDARY record to all of them localizes nothing meaningful.
_UNROUTED = {"domain", "helix", "betastrand", "turn"}
# A BINDING feature carries a ligand; a metal ligand routes to the metal-site
# category, the same re-route seed_uniprot.py applies.
#
# Matching bare element symbols with \b is wrong in both directions: a hyphen is
# a word boundary so "co-factor" matched cobalt, a stray capital matched
# potassium ("a K+ channel ligand"), and spelled-out metals were missed entirely
# ("sodium"). A symbol now only counts when it carries a charge or oxidation
# marker, which is how UniProt writes ions (`Zn(2+)`, `Fe cation`, `K(+)`), and
# the spelled-out names are listed explicitly. A misroute is one-directional
# damage: it fabricates a metal-site interval that then localizes a
# STRUCT_METAL_SITE record onto the wrong residues.
_METAL_SYMBOL = r"(?:zn|fe|mg|mn|ca|cu|co|ni|cd|mo|se|w|k|na)"
_METAL_RE = re.compile(
    rf"\b{_METAL_SYMBOL}\s*(?:\(\s*[0-9]*\s*[+-]\s*\)|[0-9]*\s*[+]|\s+(?:cation|ion))"
    r"|\b(?:zinc|iron|magnesium|manganese|calcium|copper|cobalt|nickel|cadmium|"
    r"molybdenum|potassium|sodium|tungsten|metal|heme iron)\b",
    re.I)

FIELDS = ("accession,sequence,ft_domain,ft_act_site,ft_binding,ft_site,"
          "ft_disulfid,ft_signal,ft_transit,ft_propep,ft_mod_res,ft_lipid,"
          "ft_carbohyd,ft_crosslnk,ft_motif,ft_compbias,ft_helix,ft_strand,"
          "ft_turn")

ORGANISMS = (9606, 10090, 7227, 6239, 3702, 559292, 36329, 83333, 224308, 243232)

TRAITS = REPO_ROOT / "data" / "traits"
# `\s*` not `\s+`: fetch_uniprot_examples.py writes its blocks through
# PyYAML, which emits list items at column 0 ("- protein_id:"). Requiring
# leading whitespace silently skipped 27,325 records — every UNIPROTKB_API
# exemplar block in the corpus.
_PID = re.compile(r"(?m)^\s*-\s+protein_id:\s*(\S+)")


def corpus_exemplars_missing(frame: dict, absent: set | None = None) -> list:
    """Exemplar accessions referenced by records but absent from the sidecar.

    The ten proteomes cover the SWISSPROT_PROFILE picks, but CURATOR and
    UNIPROTKB_API exemplars point anywhere — 19,371 SEQ_EPITOPE records name an
    antigen outside them, and an epitope needs only its antigen's *sequence*
    because the peptide is already the record's `sequence_pattern`.
    """
    want = set()
    for p in TRAITS.rglob("*.yaml"):
        text = p.read_text(encoding="utf-8", errors="replace")
        i = text.find("\ncanonical_examples:")
        if i < 0:
            continue
        for pid in _PID.findall(text[i:]):
            acc = pid.split(":")[-1]
            if acc not in frame and acc not in (absent or ()):
                want.add(acc)
    return sorted(want)


def _result_count(value: object) -> int | None:
    """Accept non-negative integer counts, including decimal HTTP headers."""
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        try:
            return int(value)
        except ValueError:  # longer than Python's integer conversion limit
            return None
    if type(value) is int and value >= 0:
        return value
    return None


def _has_accession(row) -> bool:
    accession = row.get("primaryAccession") if isinstance(row, dict) else None
    return isinstance(accession, str) and bool(accession.strip())


_dropped: list = []


def fetch_accessions(accs, batch: int = 100, sleep: float = 0.15):
    """Yield entries for an explicit accession list, 100 per request.

    Far cheaper than a proteome crawl for a scattered set: ~200 requests for
    ~20,000 proteins instead of one paged crawl per organism.
    """
    def _batch(chunk):
        """Fetch one chunk; on failure split it so one bad accession costs one.

        The endpoint rejects the whole request if any accession in it is
        malformed or withdrawn, so a flat retry loses the other 99 — which is
        exactly what a first run did. Splitting isolates the offender in
        log2(100) ≈ 7 extra requests instead of discarding the batch.
        """
        url = ("https://rest.uniprot.org/uniprotkb/accessions?"
               + urllib.parse.urlencode({"accessions": ",".join(chunk),
                                         "fields": FIELDS, "format": "json"}))
        data, link = _get(url)
        rows = data.get("results") if isinstance(data, dict) else data
        total = data.get("total") if isinstance(data, dict) else None
        # Only a terminal singleton can establish absence. Split a short or
        # inconsistent batch before trusting any of its returned identities.
        if (isinstance(rows, list) and all(map(_has_accession, rows)) and not link
                and (total is None or _result_count(total) == len(rows))):
            if not rows and len(chunk) == 1:
                return
            if sorted(row["primaryAccession"] for row in rows) == sorted(chunk):
                yield from rows
                return
        if len(chunk) == 1:
            # A failed request cannot distinguish an invalid accession (#54)
            # from a transient outage. Leave it eligible for the next top-up.
            _dropped.append(chunk[0])
            return
        mid = len(chunk) // 2
        time.sleep(sleep)
        yield from _batch(chunk[:mid])
        time.sleep(sleep)
        yield from _batch(chunk[mid:])

    for i in range(0, len(accs), batch):
        yield from _batch(accs[i:i + batch])
        time.sleep(sleep)


def _get(url: str, tries: int = 4):
    for i in range(tries):
        try:
            req = urllib.request.Request(
                url, headers={"Accept": "application/json",
                              "User-Agent": "ProteinTraitsMech-residue-frame/1.0"})
            with urllib.request.urlopen(req, timeout=90) as r:
                data = json.loads(r.read().decode("utf-8"))
                if getattr(r.headers, "defects", ()):
                    return None, ""
                totals = [_result_count(v) for k, v in r.headers.items()
                          if k.lower() == "x-total-results"]
                if isinstance(data, dict) and data.get("total") is not None:
                    totals.append(_result_count(data["total"]))
                known = set(totals) - {None}
                if len(known) > 1 or ("accessions?" in url and None in totals):
                    return None, ""
                if isinstance(data, list):
                    data = {"results": data}
                if isinstance(data, dict) and known:
                    data["total"] = known.pop()
                return data, ", ".join(v for k, v in r.headers.items() if k.lower() == "link")
        except Exception as e:                       # noqa: BLE001
            if i == tries - 1:
                print(f"  fetch failed: {e}", file=sys.stderr)
                return None, ""
            time.sleep(2.0 * (i + 1))
    return None, ""


def stream(query: str, limit: int, page: int = 200, status: dict | None = None):
    """Yield entries; record {"complete": bool, "expected": int} in `status`.

    A failed page ends the crawl for this query. Without a status flag that
    truncation is invisible: the sidecar is written, the count looks plausible
    (the ten proteomes span 321 to 20,431 entries, so a short one does not stand
    out) and Path 1 simply finds fewer edges — indistinguishable from those
    records genuinely having no features (issue #53).
    """
    url = ("https://rest.uniprot.org/uniprotkb/search?"
           + urllib.parse.urlencode({"query": query, "fields": FIELDS,
                                     "format": "json", "size": min(page, 500)}))
    if limit <= 0:
        raise ValueError("limit must be positive")
    if status is None:
        status = {}
    status.update(complete=True, expected=None, truncated=False)
    seen, requested = set(), set()
    while url:
        requested.add(url)
        data, link = _get(url)
        rows = data.get("results") if isinstance(data, dict) else None
        if not isinstance(rows, list) or not all(map(_has_accession, rows)):
            status["complete"] = False
            return
        total = _result_count(data.get("total"))
        if total is not None:
            if status["expected"] not in (None, total):
                # Preserve usable rows under --allow-partial. A cap reached
                # on this page is both a truncation and a count mismatch.
                status["complete"] = False
            else:
                status["expected"] = total
        links = []
        for target, quoted, bare in re.findall(
                r'<([^<>]+)>[^<>]*?;\s*rel\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^,;\s]+))',
                link or "", re.I):
            relations = re.sub(r"\\(.)", r"\1", quoted) if quoted else bare
            if "next" in relations.lower().split():
                links.append(target)
        next_url = urllib.parse.urljoin(url, links[0]) if links else None
        if len(links) > 1 or next_url in requested:
            status["complete"] = False
            return
        for index, entry in enumerate(rows, 1):
            acc = entry["primaryAccession"]
            if acc in seen:
                status["complete"] = False
                return
            seen.add(acc)
            yield entry
            if len(seen) == limit:
                status["truncated"] = (not status["complete"] or status["expected"] != limit
                                       or index < len(rows) or next_url is not None)
                return
        if not status["complete"]:
            return
        if not next_url:
            if status["expected"] is None:
                status["complete"] = len(rows) < min(page, 500)
            else:
                status["complete"] = len(seen) == status["expected"]
            return
        url = next_url
        time.sleep(0.15)


def entry_intervals(entry: dict) -> list:
    """[[start, end, trait_category], …] for the supported FT types."""
    out = []
    for f in entry.get("features") or []:
        t = re.sub(r"[^a-z0-9]", "", (f.get("type") or "").lower())
        if not t or t in _UNROUTED:
            continue
        loc = f.get("location") or {}
        s = (loc.get("start") or {}).get("value")
        e = (loc.get("end") or {}).get("value")
        if s is None or e is None:
            continue
        cat = FT_CATEGORY.get(t)
        if cat == "STRUCT_BINDING_SITE":
            # Test `ligand.name` — the authoritative field — and fall back to the
            # free-text description only when there is no ligand. Testing both
            # together let prose about the protein decide the ligand's identity:
            # "a K+ channel ligand" names potassium but is not a potassium ligand.
            lig = ((f.get("ligand") or {}).get("name") or "").strip()
            if not lig:
                lig = f.get("description") or ""
            if _METAL_RE.search(lig):
                cat = "STRUCT_METAL_SITE"
        if not cat:
            continue
        out.append([int(s), int(e), cat])
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        allow_abbrev=False,
    )
    ap.add_argument("--query", action="append", metavar="Q")
    ap.add_argument("--organisms", action="store_true",
                    help="the ten proteomes of the standard matrix")
    ap.add_argument("--limit", type=int, default=25000, help="cap per query")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--top-up", action="store_true",
                    help="after the queries, fetch every exemplar accession the "
                         "corpus references that is still missing (CURATOR / "
                         "UNIPROTKB_API picks outside the ten proteomes)")
    ap.add_argument("--allow-stale", action="store_true",
                    help="resume from a sidecar built against a different release")
    ap.add_argument("--allow-partial", action="store_true",
                    help="write even if a query's pagination aborted early")
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    if args.limit <= 0:
        ap.error("--limit must be positive")

    queries = list(args.query or [])
    if args.organisms:
        queries += [f"reviewed:true AND organism_id:{t}" for t in ORGANISMS]

    frame: dict = {}
    meta: dict = {}
    absent: set = set()
    outp_existing = Path(args.out)
    release = sidecar.uniprot_release()
    if args.top_up and not queries and outp_existing.exists():
        # top-up alone extends the sidecar in place rather than re-crawling the
        # proteomes that built it
        frame, meta = sidecar.read(outp_existing, "proteins")
        if not sidecar.check_release(meta, release, outp_existing, args.allow_stale):
            return 2
        print(f"loaded {len(frame):,} proteins from {outp_existing.name} "
              f"(release {meta.get('release')})", file=sys.stderr)
    elif not queries and not args.top_up:
        queries = ["reviewed:true AND organism_id:9606"]

    n_ft = 0
    if not args.apply:
        # A dry run must not hit the network. It previously streamed every
        # proteome and only gated the *write*, so "dry run" cost a full crawl
        # and, with --top-up, ~200 more requests.
        print(f"planned queries ({len(queries)}):")
        for q in queries:
            print(f"    {q}")
        if args.top_up:
            absent = set(meta.get("absent") or [])
            missing = corpus_exemplars_missing(frame, absent)
            if absent:
                print(f"skipping {len(absent):,} accessions previously confirmed "
                      f"absent from UniProt", file=sys.stderr)
            print(f"top-up would fetch {len(missing):,} exemplar accessions "
                  f"not yet in the frame")
        print(f"frame currently holds {len(frame):,} proteins")
        print("Dry-run — pass --apply to fetch and write.")
        return 0

    incomplete = []
    truncated = []
    for q in queries:
        before = len(frame)
        st: dict = {}
        for entry in stream(q, args.limit, status=st):
            acc = entry.get("primaryAccession")
            if not acc or acc in frame:
                continue
            seq = ((entry.get("sequence") or {}).get("value")) or ""
            ft = entry_intervals(entry)
            n_ft += len(ft)
            frame[acc] = {"seq": seq, "ft": ft}
        if not st.get("complete", True):
            incomplete.append(q)
        if st.get("truncated"):
            truncated.append(q)
        print(f"  {q!r}: +{len(frame)-before:,}"
              + ("  ** INCOMPLETE — pagination aborted **" if not st.get("complete", True) else ""),
              file=sys.stderr)

    failed = set()
    if args.top_up:
        absent = set(meta.get("absent") or [])
        missing = corpus_exemplars_missing(frame, absent)
        if absent:
            print(f"skipping {len(absent):,} accessions previously confirmed "
                  f"absent from UniProt", file=sys.stderr)
        print(f"top-up: {len(missing):,} exemplar accessions not yet in the frame",
              file=sys.stderr)
        _dropped.clear()
        got = 0
        for entry in fetch_accessions(missing):
            if entry is None:
                continue
            acc = entry.get("primaryAccession")
            if not acc or acc in frame:
                continue
            ft = entry_intervals(entry)
            n_ft += len(ft)
            frame[acc] = {"seq": ((entry.get("sequence") or {}).get("value")) or "",
                          "ft": ft}
            got += 1
        # Only a confirmed singleton miss is cached as absent.
        failed = set(_dropped) - frame.keys()
        still_missing = set(missing) - frame.keys() - failed
        absent |= still_missing
        print(f"top-up: +{got:,} proteins; {len(still_missing):,} confirmed "
              f"absent from UniProt (recorded, will not be retried)",
              file=sys.stderr)
        if failed:
            print(f"top-up: {len(failed)} failed lookup(s), will retry on the next "
                  f"top-up: {', '.join(sorted(failed)[:12])}",
                  file=sys.stderr)

    with_seq = sum(1 for v in frame.values() if v["seq"])
    with_ft = sum(1 for v in frame.values() if v["ft"])
    print(f"proteins: {len(frame):,} | with sequence: {with_seq:,} | "
          f"with >=1 routed feature: {with_ft:,} | intervals: {n_ft:,}")
    if incomplete:
        print(f"\n{len(incomplete)} of {len(queries)} queries ended early "
              f"(failed or inconsistent result pages):", file=sys.stderr)
        for q in incomplete:
            print(f"    {q}", file=sys.stderr)
        if not args.allow_partial:
            print("refusing to write a partial sidecar — re-run, or pass "
                  "--allow-partial to accept it.", file=sys.stderr)
            return 1
        print("--allow-partial given; writing anyway.", file=sys.stderr)
    if truncated:
        print(f"{len(truncated)} of {len(queries)} queries stopped at --limit "
              f"{args.limit:,}; the frame is stamped incomplete.", file=sys.stderr)
    stamp: dict | None = {
        "complete": not incomplete and not truncated,
        "basis": "crawl",
        "target_set": "uniprot-queries" + ("+corpus-exemplars" if args.top_up else ""),
        "queries": list(queries),
        "incomplete_queries": incomplete,
        "truncated_queries": truncated,
    }
    if not queries:
        # Top-up alone extends an existing frame and crawls no query, so it can only
        # carry that frame's query record forward. An unstamped frame stays unstamped
        # (#1108): its query record is unknown, which is not the same as incomplete.
        previous = meta.get("completeness") if isinstance(meta, dict) else None
        if isinstance(previous, dict):
            stamp = {**stamp,
                     "complete": previous.get("queries_complete", previous.get("complete")) is True,
                     "queries": list(previous.get("queries") or []),
                     "incomplete_queries": list(previous.get("incomplete_queries") or []),
                     "truncated_queries": list(previous.get("truncated_queries") or [])}
        else:
            stamp = None
    if stamp is not None and failed:
        # A retry can resolve top-up failures, but cannot finish a truncated crawl.
        stamp["queries_complete"] = stamp["complete"]
        stamp["failed_accessions"] = sorted(failed)
        stamp["complete"] = False
    outp = Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    payload = sidecar.wrap("proteins", frame, "UniProt", release, stamp)
    known_absent = sorted(absent) if args.top_up else sorted(meta.get("absent") or [])
    if known_absent:
        payload["_meta"]["absent"] = known_absent
    sidecar.write_atomic(outp, payload)
    try:
        shown = outp.relative_to(REPO_ROOT)
    except ValueError:
        shown = outp
    print(f"WROTE {shown} ({outp.stat().st_size/1e6:.1f} MB); "
          f"completeness: "
          f"{'UNSTAMPED' if stamp is None else 'COMPLETE' if stamp['complete'] else 'INCOMPLETE'}; "
          f"content sha256 {sidecar.content_sha256(payload)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
