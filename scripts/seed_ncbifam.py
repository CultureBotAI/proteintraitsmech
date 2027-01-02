#!/usr/bin/env python3
"""Seed protein-family traits from the mixed-source NCBIfam/PGAP collection
→ SEQUENCE (SEQ_DOMAIN / SEQ_FAMILY-superfamily / SEQ_REPEAT) or FUNCTION
(FUNC_PROTEIN_FAMILY for equivalog/subfamily) — routed by TIGRFAM isology type;
see route().

NCBIfam is NCBI's curated library of ~38k prokaryotic protein-family HMMs (the
PGAP set, which absorbed TIGRFAMs). Each HMM defines a family/domain — a trait
class, like Pfam. EC / GO assignments are NCBIfam-curated (source-direct → xrefs).

Input (fetch via `just fetch-ncbifam`, gitignored):
  data/raw/ncbifam/hmm_PGAP.tsv  — tab table, columns include:
    ncbi_accession, source_identifier, label, …, family_type, …, product_name,
    gene_symbol, gene_synonyms, ec_numbers, go_terms, …

Dry-run unless --apply. Use the historical member repair for Pfam records with
the blanket public-domain label (#1498). Changes to records pinned by
cross-Mech coverage or qualified grounding require a receipt-aware migration.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import NamedTuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trait_yaml import YAML_ERRORS, YAML_LOADER  # noqa: E402
import grounding_registry_layout as layout  # noqa: E402
from record_io import RESEED_FORCE_HELP, decode_record_snapshot, merge_on_reseed, ncbifam_writer_lock, write_record  # noqa: E402
from yaml_emit import folded, slugify as _slugify, yaml_escape  # noqa: E402

# The definition composer is shared with enrich_ncbifam_definitions.py so a fresh
# seed and the post-seed enrichment produce byte-identical definitions.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from enrich_ncbifam_definitions import (  # noqa: E402
    compose as compose_definition, load_ec_names, load_go_names, SOURCE as DEF_SOURCE)

REPO_ROOT = Path(__file__).resolve().parent.parent
RAW = REPO_ROOT / "data" / "raw" / "ncbifam" / "hmm_PGAP.tsv"
OUT_DIR = REPO_ROOT / "data" / "traits"
PUBLIC_DOMAIN = "US Government public domain"
TIGRFAMS_LICENSE = "CC-BY-SA-4.0"
TIGRFAMS_ATTRIBUTION = (
    "ProteinTraitsMech adapted the TIGRFAMs family annotations developed by "
    "The Institute for Genomic Research and the J. Craig Venter Institute and "
    "maintained by NCBI. Source: https://www.ncbi.nlm.nih.gov/refseq/annotation_prok/tigrfams/ "
    "License: https://creativecommons.org/licenses/by-sa/4.0/"
)
_SLUG_RE = re.compile(r"[^A-Za-z0-9]+")


def is_tigrfams_member(accession: str, source: str = "") -> bool:
    """NCBI identifies a TIGRFAMs model by its TIGR accession or JCVI source."""
    return source.strip() == "JCVI" or re.fullmatch(r"TIGR[0-9]+(?:\.[0-9]+)?", accession) is not None


def member_terms(accession: str, source: str, source_identifier: str) -> tuple[str, str | None]:
    if is_tigrfams_member(accession, source):
        if source not in ("", "JCVI"):
            raise ValueError(f"{accession}: TIGRFAMs accession conflicts with PGAP source {source!r}")
        return TIGRFAMS_LICENSE, TIGRFAMS_ATTRIBUTION
    if source in {"NCBIFAM", "NCBI Protein Cluster (PRK)"}:
        return PUBLIC_DOMAIN, None
    # The EBI-EMBL field identifies the contributor. A Pfam entry in that
    # contributor's source_identifier identifies the CC0 member collection.
    if source == "EBI-EMBL" and re.fullmatch(r"PF[0-9]{5}(?:\.[0-9]+)?", source_identifier):
        family = source_identifier.split(".")[0]
        return "CC0-1.0", (
            f"Pfam {family} family data (CC0-1.0, https://creativecommons.org/publicdomain/zero/1.0/) via NCBI PGAP. "
            "PTM uses PGAP annotations to describe the trait. Separately sourced annotations retain their terms."
        )
    raise ValueError(f"{accession}: unreviewed PGAP source {source!r}, identifier {source_identifier!r}")


def existing_records() -> dict[str, tuple[Path, str | None, str | None, bytes]]:
    """Index existing records by accession, independently of labels and attribution."""
    records = {}
    for path in OUT_DIR.glob("*/*/ncbifam/*.yaml"):
        snapshot = path.read_bytes()
        record = yaml.load(snapshot.decode("utf-8"), Loader=YAML_LOADER)
        if not isinstance(record, dict):
            raise ValueError(f"{path}: expected a trait record")
        identifier = record.get("identifier")
        if not identifier or identifier in records:
            raise ValueError(f"{path}: missing or duplicate NCBIfam identifier")
        records[identifier] = (path, record.get("license"), record.get("source_attribution"),
                               hashlib.sha256(snapshot).digest())
    return records


def slugify(text: str) -> str:
    """Shared implementation, with this source's length and fallback (#93)."""
    return _slugify(text, 70, 'ncbifam')


# NCBIfam/TIGRFAM models are sequence-profile HMMs, so their trait axis follows
# the *representation* (sequence space), not the biology:
#   repeat                                   → SEQUENCE / SEQ_REPEAT
#   *_domain, domain, signature              → SEQUENCE / SEQ_DOMAIN
#   superfamily                              → SEQUENCE / SEQ_HOMOLOGOUS_SUPERFAMILY
#   equivalog, subfamily, exception, paralog → FUNCTION / FUNC_PROTEIN_FAMILY
#     (whole-protein families whose defining property is a conserved function)
# The TIGRFAM "isology type" distinguishes these; `*_domain` variants (e.g.
# equivalog_domain) are domain-level and stay on SEQ_DOMAIN.
# Function-conserved whole-protein family types → FUNCTION. `pfameq` (PfamEq) is
# NCBI's equivalog-like Pfam-derived family type and belongs here too (axis-split
# review 1). `*_domain` variants (e.g. equivalog_domain) are domain-level → SEQUENCE.
_FUNC_FAMILY_TYPES = {"equivalog", "subfamily", "exception", "hypoth_equivalog",
                      "paralog", "pfameq"}


# family_type → (axis, category, subdir)
def route(family_type: str):
    ft = (family_type or "").lower()
    if "repeat" in ft:
        return "SEQUENCE", "SEQ_REPEAT", "sequence/repeat/ncbifam"
    if ft.endswith("_domain") or ft in ("domain", "signature"):
        return "SEQUENCE", "SEQ_DOMAIN", "sequence/domain/ncbifam"
    if ft == "superfamily":
        return "SEQUENCE", "SEQ_HOMOLOGOUS_SUPERFAMILY", "sequence/homologous_superfamily/ncbifam"
    if ft in _FUNC_FAMILY_TYPES:
        return "FUNCTION", "FUNC_PROTEIN_FAMILY", "function/protein_family/ncbifam"
    # `pfamautoeq` is a weaker, auto-generated equivalog — a whole-protein *family*
    # (not a domain) but not asserted function-conserved → SEQ_FAMILY.
    if ft == "pfamautoeq":
        return "SEQUENCE", "SEQ_FAMILY", "sequence/family/ncbifam"
    # Any other non-blank isology is unhandled — surface it rather than silently
    # emitting SEQ_DOMAIN (axis-split review 1).
    if ft:
        raise ValueError(f"unhandled NCBIfam family_type: {family_type!r}")
    return "SEQUENCE", "SEQ_DOMAIN", "sequence/domain/ncbifam"


def build_yaml(acc, label, definition, axis, category, ecs, gos, gene, family_type,
               model="", *, license_tag, attribution):
    lines = [f"identifier: NCBIfam:{acc}", f"label: {yaml_escape(label)}"]
    f = folded(definition)
    lines += [f"definition: {f[0]}", *f[1:]]
    lines += [f"definition_source: {DEF_SOURCE}",
              f"trait_axis: {axis}", f"trait_category: {category}",
              "term_kind: CLASS", "mapping_status: SEEDED"]
    # synonyms: gene symbol + the HMM model name (kept discoverable now that the
    # readable product_name is the label), deduped against the label.
    syns = [s for s in (gene, model) if s and s != label]
    if syns:
        lines.append("synonyms:")
        for s in dict.fromkeys(syns):
            lines += [f"  - synonym_text: {yaml_escape(s)}",
                      "    synonym_type: EXACT_SYNONYM", "    source: NCBIfam"]
    # EC + GO are NCBIfam-curated assignments on the family → source-direct xrefs.
    xrefs = [f"EC:{e}" for e in ecs] + list(gos)
    if xrefs:
        lines += ["xrefs:"] + [f"  - {x}" for x in xrefs]
    lines.append(f"license: {license_tag}")
    if attribution:
        lines.append(f"source_attribution: {yaml_escape(attribution)}")
    return "\n".join(lines) + "\n"


def check_seed_preimage(path: Path, expected: bytes | None) -> None:
    """Compare to the exact input used for the license check, including a missing file."""
    try:
        current = hashlib.sha256(path.read_bytes()).digest()
    except FileNotFoundError:
        current = None
    if current != expected:
        raise ValueError(f"{path}: record changed after PGAP license preflight")


class PlannedSeed(NamedTuple):
    identifier: str
    path: Path
    text: str
    expected: bytes | None


def checked_seed_batch(pending: list[PlannedSeed], apply: bool) -> int:
    """Count or install seeds after checking every affected external record pin."""
    if not pending:
        return 0
    grounding = REPO_ROOT / "data/grounding"
    with ExitStack() as locks:
        if apply:
            locks.enter_context(layout.registry_lock(grounding))
        coverage = json.loads((REPO_ROOT / "data/cross_mech/coverage.json").read_bytes())
        pins = {path: {digest} for path, digest in coverage["record_sha256"].items()}
        bindings = layout.read_registry(grounding / "qualified_record_bindings.jsonl.d")
        if bindings.kind != "sharded" or bindings.issues:
            raise ValueError(f"{bindings.path}: expected verified qualified bindings, got "
                             f"{bindings.kind}, {bindings.issues[:1]}")
        for _, _, line in bindings.lines:
            row = json.loads(line)
            pins.setdefault(row["record_path"], set()).add(row["record_sha256"])

        writable = []
        for seed in pending:
            path = seed.path
            hashes = pins.get(path.relative_to(REPO_ROOT).as_posix())
            if hashes is None:
                writable.append(seed)
                continue
            if path.is_file():
                before = path.read_bytes()
                if (hashes == {hashlib.sha256(before).hexdigest()} and
                        merge_on_reseed(decode_record_snapshot(before), seed.text,
                                        dry_run=not apply).encode("utf-8") == before):
                    continue  # Matching receipts and unchanged bytes need no write.
            raise ValueError(f"{path}: a coverage or grounding receipt pins this record; "
                             "use a receipt-aware migration before reseeding")
        if apply:
            directories = {seed.path.parent for seed in writable}
            new_ids = {seed.identifier for seed in writable if seed.expected is None}
            if new_ids:
                directories.update(OUT_DIR.glob("*/*/ncbifam"))
            for directory in sorted(directories):
                directory.mkdir(parents=True, exist_ok=True)
                locks.enter_context(ncbifam_writer_lock(directory))
            if new_ids:
                # A competing seed may have claimed the accession under a different
                # label or family-type directory since our first lookup.
                owners = existing_records()
                claimed = new_ids.intersection(owners)
                if claimed:
                    identifier = min(claimed)
                    raise ValueError(f"{identifier} already exists at {owners[identifier][0]}; "
                                     "resolve manually before reseeding")
            # Refuse the entire batch if a checked target changed while planning.
            for seed in writable:
                check_seed_preimage(seed.path, seed.expected)
        for seed in writable:
            if apply:
                # A manual file edit can bypass the cooperating writer locks.
                check_seed_preimage(seed.path, seed.expected)
            write_record(seed.path, seed.text, dry_run=not apply)
    return len(writable)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true", help=RESEED_FORCE_HELP)
    args = ap.parse_args()
    if not RAW.exists():
        print("missing data/raw/ncbifam/hmm_PGAP.tsv; run `just fetch-ncbifam`",
              file=sys.stderr)
        return 2

    go_names, ec_names = load_go_names(), load_ec_names()  # EC/GO → readable names
    lines_in = RAW.read_text(encoding="utf-8", errors="replace").splitlines()
    header = lines_in[0].lstrip("#").split("\t")
    idx = {c: i for i, c in enumerate(header)}
    skipped = deferred_pfam = total = 0
    first_deferred_pfam = ""
    pending = []
    seen = set()
    prior_records = None
    for line in lines_in[1:]:
        cols = line.split("\t")
        if len(cols) < len(header):
            cols += [""] * (len(header) - len(cols))

        def g(k): return cols[idx[k]].strip() if k in idx and idx[k] < len(cols) else ""
        acc = g("ncbi_accession").split(".")[0]
        if not acc:
            continue
        model = g("label")
        product = g("product_name")
        # readable product_name is the label; the terse HMM model name (e.g.
        # trim_DfrA1_rpt) is demoted to a synonym.
        label = product or model
        if not label:
            continue
        if acc in seen:
            print(f"{acc}: multiple PGAP rows for the same accession", file=sys.stderr)
            return 2
        seen.add(acc)
        try:
            license_tag, attribution = member_terms(acc, g("source"), g("source_identifier"))
        except ValueError as exc:
            print(exc, file=sys.stderr)
            return 2
        family_type = g("family_type")
        gene = g("gene_symbol")
        ecs = [e.strip() for e in re.split(r"[;, ]+", g("ec_numbers")) if e.strip()]
        gos = [x.strip() for x in re.split(r"[;, ]+", g("go_terms")) if x.strip().startswith("GO:")]
        axis, category, subdir = route(family_type)
        # Compose the definition from the source metadata (shared composer).
        meta = {"product": product or model, "gene": gene, "ftype": family_type,
                "ec": [e for e in ecs if re.fullmatch(r"\d+\.\d+\.\d+\.\d+", e)],
                "go": gos, "taxon": g("taxonomic_range_name")}
        definition = compose_definition(meta, acc, axis, ec_names, go_names)
        total += 1
        path = OUT_DIR / subdir / f"{slugify(label)}-{acc.lower()}.yaml"
        if prior_records is None:
            try:
                prior_records = existing_records()
            except (OSError, ValueError, *YAML_ERRORS) as exc:
                print(exc, file=sys.stderr)
                return 2
        previous = prior_records.get(f"NCBIfam:{acc}")
        expected = None
        if previous is None and path.exists():
            print(f"{path}: existing identifier differs from NCBIfam:{acc}; resolve manually",
                  file=sys.stderr)
            return 2
        if previous:
            old_path, old_license, old_attribution, expected = previous
            if old_path != path:
                print(f"{acc} already exists at {old_path}; resolve manually before "
                      f"seeding {path}", file=sys.stderr)
                return 2
            # An absent new credit can keep a curator's credit under the same terms.
            # The TIGRFAMs credit itself must remain paired with its member source.
            compare_credit = attribution is not None or old_attribution == TIGRFAMS_ATTRIBUTION
            # The old importer applied the public-domain label to every member.
            legacy_label = old_license == PUBLIC_DOMAIN and not old_attribution
            if legacy_label and license_tag == "CC0-1.0":
                deferred_pfam += 1
                first_deferred_pfam = first_deferred_pfam or acc
                continue  # Historical Pfam terms are audited and migrated separately (#1498).
            license_conflict = old_license != license_tag and not legacy_label
            if license_conflict or (old_attribution and compare_credit and old_attribution != attribution):
                print(f"{old_path}: incoming PGAP record {acc} conflicts with an existing "
                      "source attribution, license, or record path; resolve manually before reseeding",
                      file=sys.stderr)
                return 2
            if not args.force:
                # CC0 Pfam records from the preceding seeder lack a source note.
                # They can be skipped normally or acquire it on a forced reseed.
                if old_license != license_tag or (attribution == TIGRFAMS_ATTRIBUTION and not old_attribution):
                    print(f"{old_path}: {acc} lacks the incoming {license_tag} terms or "
                          "required attribution; resolve manually before reseeding",
                          file=sys.stderr)
                    return 2
                skipped += 1
                continue
            attribution = old_attribution or attribution
        text = build_yaml(acc, label, definition, axis, category, ecs, gos, gene,
                          family_type, model, license_tag=license_tag, attribution=attribution)
        pending.append(PlannedSeed(f"NCBIfam:{acc}", path, text, expected))

    if deferred_pfam:
        print(f"Deferred {deferred_pfam} historical Pfam record(s) with the blanket "
              f"public-domain label (first: {first_deferred_pfam}); see #1498.", file=sys.stderr)
    try:
        writes = checked_seed_batch(pending, args.apply)
    except (OSError, ValueError, KeyError, *YAML_ERRORS) as exc:
        print(exc, file=sys.stderr)
        return 2
    skipped += len(pending) - writes
    print(f"{total} NCBIfam families → SEQ_DOMAIN / SEQ_HOMOLOGOUS_SUPERFAMILY / "
          f"SEQ_REPEAT / FUNC_PROTEIN_FAMILY (by isology type).")
    if args.apply:
        print(f"Wrote {writes}; skipped {skipped} existing.")
    else:
        print(f"Dry-run — would write {writes}; skipped {skipped} existing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
