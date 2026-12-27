"""Audit the seven public Pfam ISA table pairs after #1869, 2026-12-23.

Join the published selections to Git trait blobs and print aggregate JSON.
This measures coverage, not the validity of new alignments or canonical links.
"""

import argparse
from collections import Counter
import csv
import io
import json
from pathlib import Path
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import pfam_isa_inputs as inputs  # noqa: E402
from adhoc.plant_panel_inputs import sha  # noqa: E402
from adhoc.summarize_all_taxa_pfam import PAIRED_TAXA  # noqa: E402
from validate_uniprot_grounding import SHA256_RE, TAXON_RE, UNIPROT_RE  # noqa: E402

# The public excerpts lack the complete payload for recomputing occurrence IDs.
# Bind the exact reviewed bytes and leave native replay to the cohort verifiers.
EXAMPLES = {
    "plant": "9de2f080a8a555a0cf0aa00d82c47cbf374a5108644a6a0b7f2cf37e9917e385",
    "structure": "f5e830106427d307e467332478f5ad8eb30794260f0f34f2cf4ee2b51913ff52",
    "all-taxa": "b4ca6d8a4c7a40e0319ecb8764a25ae5bfa58ef2ad0651be42fa2dc4744a8458",
    "human-mouse": "f888b0190fb0b4e7cdbe41af16c75fdd407446898b357bb4d8fde4aa791a4486",
    "model-organism": "36976dbdada454f5ddaa739a825eda20bc252e5fd33a716ab9e99e33b4d61ea5",
    "yeast-maize": "7e74c81bd9923f9d72b15b5135695f08da77105a98df31c68e4b64ff6a3886c9",
    "cellular": "b8d5ec178f6937a5d9a733c6fce74d0b83be9b875b8fc83b6b2a6576b6ecbbe0",
}
CATALOGUES = {
    "plant": inputs.PLANT_CATALOGUE_SHA256,
    "structure": inputs.STRUCTURE_CATALOGUE_SHA256,
    **{name: digest for name, (_, digest, _) in inputs.SUMMARY_COHORTS.items()},
}
CONTROL = "PF04702.18"


class UniqueKeyLoader(yaml.SafeLoader):
    """Refuse a repeated key, which safe_load would settle by keeping the last value."""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key_node, _ in node.value:
            if isinstance(key_node, yaml.ScalarNode):
                key = self.construct_object(key_node)
                if key in seen:
                    raise yaml.constructor.ConstructorError(None, None, "duplicate key", key_node.start_mark)
                seen.add(key)
        return super().construct_mapping(node, deep)


def git(*args, data=None):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT, input=data)


def commit(revision):
    return git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()


def trait_id(model):
    return "Pfam:" + model.partition(".")[0]


def check_rows(cohort, models, rows):
    """Require a selected lead per model, or one per requested species for paired models."""
    targets = PAIRED_TAXA if cohort == "human-mouse" else (None,)
    expected = Counter((model, target) for model in models for target in targets)
    if Counter((r["model_accession"], r.get("target_taxon_id")) for r in rows) != expected:
        raise ValueError(f"{cohort}: incomplete or repeated model and target")
    for row in rows:
        model = row["model_accession"]
        if (row["trait_id"] != trait_id(model) or row["protein_id"] not in models[model]["lead_ids"]
                or row["evidence_class"] != "ISA" or row["uniprot_release"] != "2026_04"
                or not row["occurrence_id"].startswith("ptm-isa:")
                or not SHA256_RE.fullmatch(row["occurrence_id"].removeprefix("ptm-isa:"))):
            raise ValueError(f"{cohort}: invalid ISA identity")
        if cohort != "plant" and (not TAXON_RE.fullmatch(row["taxon_id"])
                                  or not SHA256_RE.fullmatch(row["sequence_sha256"])
                                  or row.get("target_taxon_id", row["taxon_id"]) != row["taxon_id"]):
            raise ValueError(f"{cohort}: inconsistent taxon or sequence metadata")
        if not (1 <= int(row["alignment_from"]) <= int(row["alignment_to"]) <= int(row["sequence_length"])
                and 1 <= int(row["hmm_from"]) <= int(row["hmm_to"]) <= int(row["model_length"])):
            raise ValueError(f"{cohort}: interval outside sequence or model")


def tables(revision, control):
    models, rows, cohorts = {}, [], {}
    for name in ["plant"] if control else EXAMPLES:
        path = f"data/methods/{name}-pfam"
        catalogue = inputs._git_blob(ROOT, revision, path + "-expansion.tsv")
        group = inputs._catalogue(catalogue, CATALOGUES[name], inputs.ORIGINAL_MODELS.union(models))
        raw = inputs._git_blob(ROOT, revision, path + "-examples.tsv")
        if sha(raw) != EXAMPLES[name]:
            raise ValueError(f"{name}: published example table digest mismatch")
        selected = list(csv.DictReader(io.StringIO(raw.decode("ascii")), delimiter="\t"))
        if control:
            group = {CONTROL: group[CONTROL]}
            selected = [row for row in selected if row["model_accession"] == CONTROL]
        check_rows(name, group, selected)
        models.update(group)
        rows.extend(selected)
        cohorts[name] = {"traits": len(group), "selections": len(selected)}
    if len({row["occurrence_id"] for row in rows}) != len(rows):
        raise ValueError("duplicate occurrence ID across selections")
    if len({(row["trait_id"], row["protein_id"]) for row in rows}) != len(rows):
        raise ValueError("duplicate selected protein and trait")
    return models, rows, cohorts


def read_traits(revision, models):
    """Read the exact catalogue paths, including in a sparse checkout."""
    paths = [f"data/traits/sequence/{m['category']}/pfam/{m['slug']}.yaml" for m in models.values()]
    request = "".join(f"{revision}:{path}\n" for path in paths).encode()
    stream = io.BytesIO(git("cat-file", "--batch", data=request))
    for model, path in zip(models, paths):
        header = stream.readline().split()
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError(f"missing expected trait at {path}")
        raw = stream.read(int(header[2]))
        if stream.read(1) != b"\n":
            raise ValueError(f"truncated Git response for {path}")
        yield model, raw


def parse_trait(model, raw, category):
    """Return a trait record, or name the trait and the field that is wrong."""
    key = trait_id(model)
    try:
        record = yaml.load(raw, Loader=UniqueKeyLoader)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark else ""
        raise ValueError(f"{key}: {getattr(error, 'problem', None) or 'unreadable YAML'}{where}") from None
    if not isinstance(record, dict):
        raise ValueError(f"{key}: record is not a mapping")
    identity = {"identifier": key, "trait_axis": "SEQUENCE", "trait_category": "SEQ_" + category.upper()}
    for field, expected in identity.items():
        if record.get(field) != expected:
            raise ValueError(f"{key}: unexpected trait identity in {field}")
    return record


def summarize(models, rows, blobs):
    """Distinguish overlap at the trait and exact primary accession levels."""
    changed, populated, canonical = set(), set(), set()
    seen = set()
    for model, raw in blobs:
        key = trait_id(model)
        record = parse_trait(model, raw, models[model]["category"])
        if model in seen:
            raise ValueError(f"{key}: trait read twice")
        seen.add(model)
        if sha(raw) != models[model]["trait_sha256"]:
            changed.add(key)
        examples = record.get("canonical_examples", [])
        if not isinstance(examples, list) or not all(isinstance(e, dict) for e in examples):
            raise ValueError(f"{key}: malformed canonical example list")
        for example in examples:
            protein = example.get("protein_id")
            if not isinstance(protein, str) or not UNIPROT_RE.fullmatch(protein):
                raise ValueError(f"{key}: invalid canonical protein_id")
            populated.add(key)
            canonical.add((key, protein))
    if seen != models.keys():
        raise ValueError("missing trait data")
    pairs = {(r["trait_id"], r["protein_id"]) for r in rows}
    return {
        "traits": len(seen),
        "distinct_proteins": len({pid for _, pid in pairs}),
        "distinct_protein_trait_pairs": len(pairs),
        "selected_occurrences": len(rows),
        "missing_taxon_rows": sum(not r.get("taxon_id") for r in rows),
        "missing_sequence_sha256_rows": sum(not r.get("sequence_sha256") for r in rows),
        "traits_changed_since_catalogue": len(changed),
        "traits_with_canonical_examples": len(populated),
        "traits_without_canonical_examples": len(seen) - len(populated),
        "pairs_in_canonical_examples": len(pairs & canonical),
    }


def audit(traits_revision=None, control=False, plan=False):
    if traits_revision is not None and not traits_revision.strip():
        raise ValueError("--traits-revision is blank")
    published = commit("HEAD")
    current = published if traits_revision is None else commit(traits_revision)
    models, rows, cohorts = tables(published, control)
    result = dict(tables_revision=published, traits_revision=current, control=control, cohorts=cohorts)
    if not plan:
        result["coverage"] = summarize(models, rows, read_traits(current, models))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--traits-revision", help="Compare against this commit instead of HEAD")
    parser.add_argument("--control", action="store_true", help="Restrict the audit to one plant model")
    parser.add_argument("--plan", action="store_true", help="Check the selected tables without reading trait blobs")
    print(json.dumps(audit(**vars(parser.parse_args())), indent=2, sort_keys=True))
