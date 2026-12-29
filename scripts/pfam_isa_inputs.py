"""Verify and project inputs for the Pfam 38.2 ISA pilot.

Extract the original HMM bytes (hmmfetch can reserialize headers) from the
numbered release with --archive, --model and --output-dir. The scanner reads
those bytes and immutable Git blobs even in a sparse checkout.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
import fcntl
import gzip
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

import yaml

from adhoc.run_enolase_specificity_panel import model_records, profile_header
from adhoc.run_pfam_enolase_control import PFAM_SHA256, archive_digest
from validate_sfld_hmmsearch_receipt import (
    _unique_json_object, canonical_json, canonical_registry_fasta, value_sha256,
)
from validate_uniprot_grounding import (
    RELEASE_RE,
    SHA256_RE,
    UNIPROT_RE,
    validate_protein_reference,
)

# SHA-256 of each complete, unchanged HMM record including its // and final LF.
# The single source is the digest-checked Pfam 38.2 archive in extract_profiles().
PILOT_MODELS = {
    "PF00113.29": ("enolase-c-pf00113", "1018f64c6025a3916ba36786ecfa792b1b7ad4c721005d02f323ea309a1cf5e1"),
    "PF01559.22": ("zein-pf01559", "409fce1149d0d26694b01971aa437d15c13c530cef5e06152e8df78bfe53d334"),
    "PF03952.22": ("enolase-n-pf03952", "6f83d04c85f6b332568cf1a6005d1ca03fa8a274501c34d7fbd7a5459a6c0992"),
    "PF05295.17": ("luciferase-n-pf05295", "daec1c5b7e0efd7a859d4bf532b26c2abc9f073f1b537854cde846187f362dc3"),
    "PF05969.17": ("psii-ycf12-pf05969", "9c7855876f79e57bfd2906f0997acad804437200cc34738311f1002d1c0643f3"),
    "PF06514.18": ("psbu-pf06514", "4f9617e7507e509e3f9128ad311adb269551b03e0643d3b6fba3c6b6a5442149"),
    "PF06596.17": ("psbx-pf06596", "c130b2990623ba1e817324b6b2aa3f658918e552437e8f99b68b7ed8d5cb258d"),
    "PF07465.19": ("psam-pf07465", "fe28a489772baa04b86ca31d7c63c2a085c6450b34f3234b02e3b2b2a0df374d"),
    "PF08041.17": ("petm-pf08041", "dedad630ad796f8dd811b9aae83dc94277084828f0215f7ff94a61c80222ac7f"),
    "PF10285.15": ("luciferase-cat-pf10285", "3da53f30d6c6d55b8127ebeba9fcf527b7b5f5556afa06f5bc11f3554b52564e"),
    "PF07444.17": ("ycf66-n-pf07444", "4af7d9e5e68d311f2a40c5fc7e626fa5b09c0fef3fea672765261be972ec1866"),
    "PF08078.19": ("psax-pf08078", "81cac54f0f59ba0730d23c01041f8ea10bdf99107193dcd73d0b40d267ba1c65"),
    "PF10718.15": ("ycf34-pf10718", "e4ba2975c56559da0744ad2a32874ed0c541902e191bbdd97953ca26ba2d5845"),
    "PF18240.9": ("psii-pbs31-pf18240", "b6d6a4ace25692520d5a85615bfe6daf592350d439b6c8994fae52afc739748b"),
    "PF26623.1": ("psb35-pf26623", "7987f0ecbd55b2d5dfd9824a6aafdb43be668db4b8ac14c21369fd6fe2438b58"),
    "PF30135.1": ("ycf15-a-pf30135", "0c9a691378a2874d916b40e580ac80359bc89e2387653e1a32518ee318014ba5"),
    "PF31141.1": ("ycf73-pf31141", "03ca1ecda15ed5bc2eab9ed4d3ec4b3edb4b05091f02ec71818ce8de0b5366de"),
}
FAMILY_MODELS = frozenset({
    "PF01559.22", "PF05969.17", "PF06514.18", "PF06596.17", "PF07465.19", "PF08041.17",
    "PF07444.17", "PF08078.19", "PF10718.15", "PF26623.1", "PF30135.1", "PF31141.1",
})
ORIGINAL_MODELS = frozenset(PILOT_MODELS)


def _catalogue(raw: bytes, digest: str, prior) -> dict:
    """Check the exact reviewed table and reject unversioned collisions across cohorts."""
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("unexpected Pfam catalogue digest")
    rows = csv.DictReader(io.StringIO(raw.decode("ascii")), delimiter="\t", quoting=csv.QUOTE_NONE)
    if rows.fieldnames != ["model_accession", "category", "slug", "model_sha256", "trait_sha256", "lead_ids"]:
        raise ValueError("unexpected Pfam catalogue header")
    extra = {}
    known = {acc.split(".")[0] for acc in prior}
    for row in rows:
        if None in row or None in row.values():
            raise ValueError(f"wrong Pfam catalogue field count at line {rows.line_num}")
        acc = row["model_accession"]
        key = acc.split(".")[0]
        leads = (row["lead_ids"] or "").split(",")
        if (not re.fullmatch(r"PF\d{5}\.[1-9]\d*", acc) or key in known
                or row["category"] not in {"domain", "family"}
                or not re.fullmatch(r"[a-z0-9-]+-" + key.lower(), row["slug"])
                or not all(SHA256_RE.fullmatch(row[k]) for k in ("model_sha256", "trait_sha256"))
                or sorted(set(leads)) != leads
                or any("-" in pid or not UNIPROT_RE.fullmatch(pid) for pid in leads)):
            raise ValueError(f"invalid or duplicate Pfam model {acc}")
        known.add(key)
        extra[acc] = {**row, "lead_ids": tuple(leads)}
    if not extra:
        raise ValueError("empty Pfam catalogue")
    return extra


def _plant_catalogue(raw: bytes) -> dict:
    return _catalogue(raw, PLANT_CATALOGUE_SHA256, ORIGINAL_MODELS)


def _git_blob(repo: Path, revision: str, path: str) -> bytes:
    blob = subprocess.run(
        ["git", "--no-replace-objects", "-C", repo, "cat-file", "blob", f"{revision}:{path}"], capture_output=True
    )
    if blob.returncode:
        raise ValueError(f"missing pinned PTM file {revision}:{path}")
    return blob.stdout


def _catalogue_bytes(root: Path, path: str) -> bytes:
    """Read the code checkout's manifest, independent of the older trait revision.

    Sparse worktrees may omit data/methods. Source archives have no Git metadata.
    In both cases the caller must check the frozen byte digest before parsing.
    """
    if (root / ".git").exists():
        return _git_blob(root, "HEAD", path)
    return (root / path).read_bytes()


# Immutable batch from PR 1845. Further expansions use separate manifests and plan keys.
PLANT_CATALOGUE = "data/methods/plant-pfam-expansion.tsv"
PLANT_CATALOGUE_SHA256 = "b5fbc8b9c0355341d8ded02389accf86cbf56c2f3516b28a1dae9bc21b418bfb"
PLANT_MODELS = _plant_catalogue(_catalogue_bytes(Path(__file__).resolve().parents[1], PLANT_CATALOGUE))
STRUCTURE_CATALOGUE = "data/methods/structure-pfam-expansion.tsv"
STRUCTURE_CATALOGUE_SHA256 = "3e322e71aa2f442e6e5d18c3ccdabcf8cd2b222abb48545403d68229ec4459a6"
STRUCTURE_MODELS = _catalogue(
    _catalogue_bytes(Path(__file__).resolve().parents[1], STRUCTURE_CATALOGUE),
    STRUCTURE_CATALOGUE_SHA256, ORIGINAL_MODELS.union(PLANT_MODELS),
)
ALL_TAXA_CATALOGUE = "data/methods/all-taxa-pfam-expansion.tsv"
ALL_TAXA_CATALOGUE_SHA256 = "fe54c9e5f4f5c6574d06402b6434f31dbbbe197ded9b2f04f8b67f1afa010f33"
ALL_TAXA_MODELS = _catalogue(
    _catalogue_bytes(Path(__file__).resolve().parents[1], ALL_TAXA_CATALOGUE),
    ALL_TAXA_CATALOGUE_SHA256, ORIGINAL_MODELS.union(PLANT_MODELS, STRUCTURE_MODELS),
)
PAIRED_CATALOGUE = "data/methods/human-mouse-pfam-expansion.tsv"
PAIRED_CATALOGUE_SHA256 = "df4ddc19ac1958b315f1f07c03c7bfce91ed4bdff340da7c920244a62d25c72c"
PAIRED_MODELS = _catalogue(
    _catalogue_bytes(Path(__file__).resolve().parents[1], PAIRED_CATALOGUE),
    PAIRED_CATALOGUE_SHA256, ORIGINAL_MODELS.union(PLANT_MODELS, STRUCTURE_MODELS, ALL_TAXA_MODELS),
)
REFERENCE_CATALOGUE = "data/methods/model-organism-pfam-expansion.tsv"
REFERENCE_CATALOGUE_SHA256 = "aec248b6802439fb57dfb7594c406d9ce323350a71a4a7d6fb964dd4a06d0742"
REFERENCE_MODELS = _catalogue(
    _catalogue_bytes(Path(__file__).resolve().parents[1], REFERENCE_CATALOGUE),
    REFERENCE_CATALOGUE_SHA256, ORIGINAL_MODELS.union(PLANT_MODELS, STRUCTURE_MODELS, ALL_TAXA_MODELS, PAIRED_MODELS),
)
EXPANSION_MODELS = PLANT_MODELS | STRUCTURE_MODELS | ALL_TAXA_MODELS | PAIRED_MODELS | REFERENCE_MODELS
YEAST_MAIZE_CATALOGUE = "data/methods/yeast-maize-pfam-expansion.tsv"
YEAST_MAIZE_CATALOGUE_SHA256 = "d6691899d3bc1494cf393a26990fb2c204964a0afe08c253645d6907ed879834"
YEAST_MAIZE_MODELS = _catalogue(
    _catalogue_bytes(Path(__file__).resolve().parents[1], YEAST_MAIZE_CATALOGUE),
    YEAST_MAIZE_CATALOGUE_SHA256, ORIGINAL_MODELS.union(EXPANSION_MODELS),
)
CELLULAR_CATALOGUE = "data/methods/cellular-pfam-expansion.tsv"
CELLULAR_CATALOGUE_SHA256 = "7f0cf377fd764973072cfa8b5b083f8bcdac2259be82c4f523e652d2e5c6c5e9"
CELLULAR_MODELS = _catalogue(
    _catalogue_bytes(Path(__file__).resolve().parents[1], CELLULAR_CATALOGUE),
    CELLULAR_CATALOGUE_SHA256, ORIGINAL_MODELS.union(EXPANSION_MODELS, YEAST_MAIZE_MODELS),
)
EXPANSION_MODELS.update(YEAST_MAIZE_MODELS | CELLULAR_MODELS)
YEAST_PLANT_CATALOGUE = "data/methods/yeast-plant-pfam-expansion.tsv"
YEAST_PLANT_CATALOGUE_SHA256 = "e89a134d7abf8bd3d2da9d3475c3e1e84797be209290f1e64ff6af7db8d23efb"
YEAST_PLANT_MODELS = _catalogue(
    _catalogue_bytes(Path(__file__).resolve().parents[1], YEAST_PLANT_CATALOGUE),
    YEAST_PLANT_CATALOGUE_SHA256, ORIGINAL_MODELS.union(EXPANSION_MODELS),
)
EXPANSION_MODELS.update(YEAST_PLANT_MODELS)
# Keep historical run names and plan keys stable when adding a new batch.
SUMMARY_COHORTS = {
    "all-taxa": ("all_taxa_catalogue_sha256", ALL_TAXA_CATALOGUE_SHA256, ALL_TAXA_MODELS),
    "human-mouse": ("paired_catalogue_sha256", PAIRED_CATALOGUE_SHA256, PAIRED_MODELS),
    "model-organism": ("reference_catalogue_sha256", REFERENCE_CATALOGUE_SHA256, REFERENCE_MODELS),
    "yeast-maize": ("yeast_maize_catalogue_sha256", YEAST_MAIZE_CATALOGUE_SHA256, YEAST_MAIZE_MODELS),
    "cellular": ("cellular_catalogue_sha256", CELLULAR_CATALOGUE_SHA256, CELLULAR_MODELS),
    "yeast-plant": ("yeast_plant_catalogue_sha256", YEAST_PLANT_CATALOGUE_SHA256, YEAST_PLANT_MODELS),
}
PILOT_MODELS.update({acc: (row["slug"], row["model_sha256"]) for acc, row in EXPANSION_MODELS.items()})
FAMILY_MODELS = FAMILY_MODELS.union(acc for acc, row in EXPANSION_MODELS.items() if row["category"] == "family")

# The older PetM record has the same identifier and exact synonym but describes subunit IV (#1810).
PETM_TRAIT_SHA256 = "eac8a58dbae651c2914874c78349214c22a5a53ec626279e0d460a492160bd00"
PFAM_URL = "https://ftp.ebi.ac.uk/pub/databases/Pfam/releases/Pfam38.2/Pfam-A.hmm.gz"
CATALOGUE = "data/methods/methods.yaml"
CONTROLS = ("data/methods/enolase-specificity-controls.tsv",
            "data/methods/enolase-family-additional-controls.tsv")
RECIPE = "hmmsearch --cut_ga Pfam-A.hmm {input.fasta}"


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _require_commit(repo: Path, revision: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("PTM revision must be a full Git commit SHA")
    # The recorded revision must replay without any checkout-local replacement refs.
    kind = subprocess.run(["git", "--no-replace-objects", "-C", repo, "cat-file", "-t", revision], capture_output=True)
    if kind.returncode or kind.stdout != b"commit\n":
        raise ValueError(f"unavailable PTM commit {revision}")


@contextmanager
def publication_lock(directory: Path):
    """Serialize the final destination check and rename by cooperating Pfam publishers."""
    fd = os.open(directory, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def extract_profiles(archive: Path, models: list[str], output_dir: Path) -> None:
    """Publish selected exact HMMs together, only after verification to archive EOF."""
    aliases = {key.split(".")[0]: key for key in PILOT_MODELS}
    wanted = {aliases.get(model, model) for model in models}
    if not wanted or len(wanted) != len(models) or not wanted <= PILOT_MODELS.keys():
        raise ValueError("expected distinct Pfam pilot model accessions")
    if output_dir.exists() or output_dir.is_symlink():
        raise FileExistsError(output_dir)
    with archive.open("rb") as source:
        before = os.fstat(source.fileno())
        archive_digest(source)
        selected = {}
        with gzip.GzipFile(fileobj=source) as stream:
            for raw in model_records(stream):
                acc = profile_header(raw, "ACC")
                if acc in wanted:
                    if acc in selected or _sha(raw) != PILOT_MODELS[acc][1]:
                        raise ValueError(f"duplicate or changed Pfam archive member {acc}")
                    selected[acc] = raw
        after = os.fstat(source.fileno())
        if (before.st_size, before.st_ctime_ns) != (after.st_size, after.st_ctime_ns):
            raise ValueError("Pfam release archive changed during extraction")
    if selected.keys() != wanted:
        raise ValueError(f"missing Pfam archive members: {sorted(wanted - selected.keys())}")
    with tempfile.TemporaryDirectory(dir=output_dir.parent) as temp:
        stage = Path(temp) / "profiles"
        stage.mkdir(mode=0o700)
        for acc, raw in selected.items():
            (stage / f"{acc}.hmm").write_bytes(raw)
        with publication_lock(output_dir.parent):
            if output_dir.exists() or output_dir.is_symlink():
                raise FileExistsError(output_dir)
            stage.rename(output_dir)


def profile_metadata(profile: bytes, accession: str) -> tuple[str, int, tuple[str, str]]:
    """Verify the named archive member and retain both reported gathering cutoffs."""
    if accession not in PILOT_MODELS or profile_header(profile, "ACC") != accession:
        raise ValueError(f"unsupported or mismatched Pfam model {accession}")
    if _sha(profile) != PILOT_MODELS[accession][1]:
        raise ValueError(f"model differs from pinned Pfam 38.2 archive member {accession}")
    length = int(profile_header(profile, "LENG"))
    ga = profile_header(profile, "GA").removesuffix(";").split()
    if (profile_header(profile, "ALPH") != "amino" or length < 1 or len(ga) != 2
            or not all(math.isfinite(float(n)) for n in ga)):
        raise ValueError(f"invalid amino model or GA thresholds: {accession}")
    return profile_header(profile, "NAME"), length, (ga[0], ga[1])


def load_models(repo: Path, revision: str, model_paths: list[Path]) -> list[tuple[dict, bytes]]:
    """Bind versioned Pfam HMM bytes to an exact trait and runnable catalogue method."""
    _require_commit(repo, revision)
    catalogue_bytes = _git_blob(repo, revision, CATALOGUE)
    catalogue = yaml.safe_load(catalogue_bytes)
    by_source = catalogue.get("by_source") if isinstance(catalogue, dict) else None
    methods = by_source.get("Pfam") if isinstance(by_source, dict) else None
    if not isinstance(methods, list):
        raise ValueError("missing pinned Pfam method catalogue")
    eligible = [m for m in methods if isinstance(m, dict) and m.get("recipe") == RECIPE
                and m.get("tool") == "biotools:hmmer" and m.get("method_type") == "HMM_PROFILE"]
    if len(eligible) != 1:
        raise ValueError("pinned Pfam catalogue lacks a unique supported gathering-cutoff recipe")
    models = {}
    for path in model_paths:
        raw = path.read_bytes()
        accession = profile_header(raw, "ACC")
        if accession in models:
            raise ValueError(f"duplicate Pfam model {accession}")
        name, length, ga = profile_metadata(raw, accession)
        slug, digest = PILOT_MODELS[accession]
        category = "family" if accession in FAMILY_MODELS else "domain"
        trait_path = f"data/traits/sequence/{category}/pfam/{slug}.yaml"
        trait_bytes = _git_blob(repo, revision, trait_path)
        trait = yaml.safe_load(trait_bytes)
        trait_id = f"Pfam:{accession.split('.')[0]}"
        if not isinstance(trait, dict):
            raise ValueError(f"invalid pinned trait record: {trait_path}")
        if ((trait.get("identifier"), trait.get("trait_axis"), trait.get("trait_category"),
             trait.get("term_kind")) != (trait_id, "SEQUENCE", f"SEQ_{category.upper()}", "CLASS")
                or not any(s.get("synonym_type") == "EXACT_SYNONYM" and s.get("synonym_text") == name
                           for s in trait.get("synonyms", []))):
            raise ValueError(f"trait does not map exactly to Pfam model {accession}")
        trait_sha256 = _sha(trait_bytes)
        if accession == "PF08041.17" and trait_sha256 != PETM_TRAIT_SHA256:
            raise ValueError("expected the corrected PetM subunit 7 record from PR #1780")
        mapping = {
            "trait_id": trait_id, "model_accession": accession, "model_name": name,
            "model_length": length, "model_sha256": digest, "sequence_ga": float(ga[0]),
            "domain_ga": float(ga[1]), "pfam_release": "38.2", "source_url": PFAM_URL,
            "archive_sha256": PFAM_SHA256, "license": "CC0-1.0",
            "trait_path": trait_path, "trait_sha256": trait_sha256,
            "catalogue_path": CATALOGUE, "catalogue_sha256": _sha(catalogue_bytes),
            "method": eligible[0],
        }
        mapping_sha = value_sha256(mapping)
        models[accession] = (dict(mapping, revision=revision, mapping_sha256=mapping_sha,
                                  mapping_id=f"isa-mapping:{mapping_sha}"), raw)
    if not models:
        raise ValueError("empty Pfam model selection")
    return [models[key] for key in sorted(models)]


def _control_pins(repo: Path, revision: str) -> tuple[dict, dict]:
    pins, sources = {}, {}
    for pathname in CONTROLS:
        raw = _git_blob(repo, revision, pathname)
        sources[pathname] = _sha(raw)
        for row in csv.DictReader(io.StringIO(raw.decode("utf-8")), delimiter="\t"):
            key = (row["protein_id"], row["uniprot_release"])
            if key in pins:
                raise ValueError(f"duplicate pinned control {key}")
            pins[key] = (int(row["sequence_version"]), row["sequence_sha256"])
    return pins, sources


def load_targets(registry: Path, registry_sha256: str, protein_ids: list[str], release: str,
                 *, repo: Path, revision: str) -> tuple[dict, dict]:
    """Capture reviewed canonical targets from one content-pinned, ordered registry.

    A named selection may come from a mixed durable registry. An empty selection
    means every registry row belongs to the requested collection.
    """
    if not RELEASE_RE.fullmatch(release) or not SHA256_RE.fullmatch(registry_sha256):
        raise ValueError("expected numbered UniProt release and full registry SHA-256")
    wanted = set(protein_ids)
    if len(wanted) != len(protein_ids):
        raise ValueError("duplicate requested target")
    for pid in wanted:
        match = UNIPROT_RE.fullmatch(pid)
        if not match or match.group(2):
            raise ValueError(f"expected canonical UniProtKB protein_id: {pid}")
    _require_commit(repo, revision)
    pins, sources = _control_pins(repo, revision)
    targets: dict[str, dict] = {}
    previous = ""
    number = 0
    file_hash = hashlib.sha256()
    with registry.open("rb") as stream:
        for number, raw in enumerate(stream, 1):
            file_hash.update(raw)
            row = json.loads(raw)
            if not isinstance(row, dict) or (canonical_json(row) + "\n").encode("ascii") != raw:
                raise ValueError(f"noncanonical registry JSONL at line {number}")
            pid = row.get("protein_id")
            match = UNIPROT_RE.fullmatch(pid) if isinstance(pid, str) else None
            if not match or pid <= previous:
                raise ValueError(f"invalid, duplicate or unordered registry accession at line {number}")
            previous = pid
            if wanted and pid not in wanted:
                continue
            findings = validate_protein_reference(row, path=registry, line=number, fetch_staging=True)
            if findings:
                raise ValueError(f"invalid registry target {pid}: {findings[0].message}")
            if (match.group(2) or row["reviewed"] is not True or row["uniprot_release"] != release
                    or "sequence_version" not in row):
                raise ValueError(f"expected a reviewed canonical {release} target with sequence version: {pid}")
            pin = pins.get((pid, release))
            if pin and (pin != (row["sequence_version"], row["sequence_sha256"])
                        or row["taxon_id"] != "NCBITaxon:9606"):
                raise ValueError(f"registry target differs from pinned human control {pid}")
            targets[pid] = dict(row, fragment=row.get("fragment"), registry_line=number,
                                registry_line_sha256=_sha(raw))
    if file_hash.hexdigest() != registry_sha256:
        raise ValueError("registry SHA-256 mismatch")
    if not targets or wanted - targets.keys():
        raise ValueError(f"empty or incomplete target selection: {sorted(wanted - targets.keys())}")
    return targets, {"registry_sha256": registry_sha256, "registry_rows": number,
                     "release": release, "control_pin_files": sources}


# Source identifiers and release counts from select_swiss_prot_pilot.py at
# 0f11a47184772a7c5081d6e605a68a594034933c. Taxa and fragment counts
# are independently reproducible from OX and (Fragment)/(Fragments) in those FASTAs.
# Values are (entries, residues, taxa, fragments).
SWISS_PROT_SOURCES = {
    ("2026_03", "release", "a9c3496aa727e61d25d9e1291c9ba28d2c2ad19c0e26569dc083d53ec4169536"):
        (575_748, 209_017_843, 14_919, 9_308),
    ("2026_03", "control", "a92b37165ccc002665f75c402d82ea199a6292109fceb371a5a68351cf9f6106"):
        (1, 1_241, 1, 0),
    ("2026_03", "control", "344e66285e5111dbc7013e3cbc4944f25902bc266147c3fa6ed820fd64f4f258"):
        (2, 1_675, 2, 0),
}


def _check_selection(manifest: dict, release: str, target_count: int) -> None:
    """Check release membership, source size, and the mode actually used by the selector."""
    if manifest["release"] != release or manifest["source_scope"] not in ("release", "control"):
        raise ValueError("invalid cohort release or source scope")
    source_digest = manifest["input_sha256"]
    if not isinstance(source_digest, str) or not SHA256_RE.fullmatch(source_digest):
        raise ValueError("invalid cohort source digest")
    pin = SWISS_PROT_SOURCES.get((release, manifest["source_scope"], source_digest))
    if pin is None:
        raise ValueError("unregistered cohort source digest for the declared release and scope")
    fields = ("entries", "residues", "taxa", "fragments")
    if canonical_json(manifest["source"]) != canonical_json(dict(zip(fields, pin))):
        raise ValueError("source census differs from registered input")
    requested = manifest["requested_entries"]
    if (type(requested) is not int or not 1 <= requested <= pin[0] or requested != target_count):
        raise ValueError("expected full cohort registry projection of requested size")
    complete = requested == pin[0]
    if manifest["complete_input"] is not complete:
        raise ValueError("complete_input must be the boolean implied by requested and source counts")
    if complete:
        if manifest["algorithm"] != "all-accessions-sorted-v1" or manifest["seed"] is not None:
            raise ValueError("complete input requires sorted-accession projection and null seed")
    elif (manifest["algorithm"] != "taxon-round-robin-sha256-v1"
          or not isinstance(manifest["seed"], str) or not manifest["seed"]):
        raise ValueError("sampled input requires taxon round-robin and a nonempty seed")


def bind_cohort(manifest_path: Path, manifest_sha256: str, registry_sha256: str,
                fasta: bytes, targets: dict, release: str) -> dict:
    """Replay the selector's pinned products before attaching any fragment flags.

    An independent source pin binds the release, input scope, digest and census.
    Check the selected cohort against its complete registry, FASTA and fragment table.
    """
    raw = manifest_path.read_bytes()
    if _sha(raw) != manifest_sha256:
        raise ValueError("cohort manifest SHA-256 mismatch")
    manifest = json.loads(raw, object_pairs_hook=_unique_json_object)
    if not isinstance(manifest, dict) or set(manifest) != {
        "algorithm", "seed", "release", "source_scope", "complete_input", "requested_entries",
        "input_sha256", "outputs", "source", "cohort",
    }:
        raise ValueError("invalid cohort manifest fields")
    _check_selection(manifest, release, len(targets))
    outputs = manifest["outputs"]
    if not isinstance(outputs, dict) or set(outputs) != {"protein_registry.jsonl", "targets.fasta", "fragments.tsv"}:
        raise ValueError("unexpected cohort output paths")
    if outputs["protein_registry.jsonl"] != registry_sha256:
        raise ValueError("expected full cohort registry projection")
    directory = manifest_path.parent
    if (_sha(fasta) != outputs["targets.fasta"] or (directory / "targets.fasta").read_bytes() != fasta
            or canonical_registry_fasta(targets.values()) != fasta):
        raise ValueError("cohort FASTA differs from ordered target sequences or manifest SHA-256")
    flags = {}
    registry_digest = hashlib.sha256()
    fragment_digest = hashlib.sha256()
    with (directory / "protein_registry.jsonl").open("rb") as registry, (directory / "fragments.tsv").open("rb") as fragments:
        header = fragments.readline()
        if header != b"protein_id\tfragment\n":
            raise ValueError("invalid cohort fragment table header")
        fragment_digest.update(header)
        for number, (pid, target) in enumerate(targets.items(), 1):
            row = registry.readline()
            registry_digest.update(row)
            if not row or target["registry_line"] != number or target["registry_line_sha256"] != _sha(row):
                raise ValueError(f"cohort registry row differs from projection at {pid}")
            # Bind the target identity itself as well as the original line locator.
            record = json.loads(row)
            projected = {k: v for k, v in target.items() if k not in {"registry_line", "registry_line_sha256"}}
            if "fragment" not in record:
                projected.pop("fragment", None)
            if projected["protein_id"] != pid or (canonical_json(projected) + "\n").encode("ascii") != row:
                raise ValueError(f"cohort target metadata disagrees with pinned registry row for {pid}")
            line = fragments.readline()
            fragment_digest.update(line)
            if line == f"{pid}\ttrue\n".encode("ascii"):
                flag = True
            elif line == f"{pid}\tfalse\n".encode("ascii"):
                flag = False
            else:
                raise ValueError(f"invalid or out-of-order cohort fragment row for {pid}")
            if target["fragment"] is not None and target["fragment"] is not flag:
                raise ValueError(f"cohort fragment flag conflicts with registry for {pid}")
            flags[pid] = flag
        if registry.readline() or fragments.readline():
            raise ValueError("cohort registry or fragment table contains extra rows")
    if registry_digest.hexdigest() != registry_sha256 or fragment_digest.hexdigest() != outputs["fragments.tsv"]:
        raise ValueError("cohort registry or fragment table SHA-256 mismatch")
    lengths = [row["sequence_length"] for row in targets.values()]
    census = {"entries": len(targets), "residues": sum(lengths), "fragments": sum(flags.values()),
              "taxa": len({row["taxon_id"] for row in targets.values()}),
              "shortest": min(lengths), "longest": max(lengths)}
    if canonical_json(census) != canonical_json(manifest["cohort"]):
        raise ValueError("cohort census differs from verified projection")
    source = manifest["source"]
    remaining = source["entries"] - census["entries"]
    if (any(source[k] < census[k] for k in source)
            or census["taxa"] != min(census["entries"], source["taxa"])
            or source["fragments"] - census["fragments"] > remaining
            or source["residues"] - census["residues"] < remaining
            or (remaining == 0 and source["residues"] != census["residues"])):
        raise ValueError("pinned source census contradicts cohort census")
    for pid, flag in flags.items():
        targets[pid]["fragment"] = flag
    return dict(manifest, manifest_sha256=manifest_sha256)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--model", required=True, action="append", help="one Pfam pilot accession")
    parser.add_argument("--output-dir", type=Path, required=True, help="new directory for exact HMMs")
    args = parser.parse_args()
    try:
        extract_profiles(args.archive, args.model, args.output_dir)
    except (ValueError, OSError, EOFError) as error:
        parser.exit(1, f"Pfam input extraction failed: {error}\n")


if __name__ == "__main__":
    main()
