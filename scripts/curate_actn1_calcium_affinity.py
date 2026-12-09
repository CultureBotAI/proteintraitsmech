"""Add the 2016 ACTN1 calcium affinity measurement to GO:0005509.

Input: the GO:0005509 trait YAML. Output: the same record with the Table 1
CaMDwt result and a curation event. Experimental affinity pilot, 2026-12-09.
"""

import argparse
import hashlib
from pathlib import Path

import yaml

from record_io import append_to_section, is_curated, replace_block, write_validated_record
from validate_strict import validate_one


TARGET = (Path(__file__).resolve().parents[1] / "data/traits/function/molecular_function/go/"
          "calcium-ion-binding-go0005509.yaml")
INPUT_SHA256 = "1848c0467a06f90d5b5f60cafc54f2896f1dea1df1f1e8888b1bd0e0a70ef82c"
OBSERVATION = """experimental_binding_affinities:
  - target_protein_id: UniProtKB:P12814
    target_material: >-
      Wild-type human alpha-actinin-1 calmodulin-like domain, residues 743–892.
      His6 tag removed; the recombinant domain retains an N-terminal GSS linker.
    target_source_taxon_id: NCBITaxon:9606
    expression_host_taxon_id: NCBITaxon:562
    partner_id: CHEBI:29108
    partner_kind: METAL_ION
    partner_material: Calcium(2+) supplied as calcium chloride.
    assay_system: PURIFIED_IN_VITRO
    method: ITC
    method_details: MicroITC200 with buffer titration blanks to correct for mixing and dilution.
    binding_model: Single-site model fitted in SEDPHAT.
    metric: KD
    relation: EQUAL
    value: 104.2
    unit: MICROMOLAR
    uncertainty:
      kind: SD
      value: 15.4
      description: Standard deviation across seven experiments.
    replicates: 7
    conditions:
      ph: 7.6
      temperature_celsius: 25
      buffer: 20 mM HEPES with 100 mM NaCl.
    assay_parameters:
      - name: expression_host_strain
        value: Escherichia coli BL21(DE3) pLysS
      - name: sample_pretreatment
        value: Chelex 100
      - name: cell_protein_concentration
        value: 0.26–0.72 mM across wild-type and mutant titrations
      - name: syringe_calcium_chloride_concentration
        value: 5–20 mM across titrations
    limitations: >-
      The measurement applies to the isolated wild-type domain. The authors
      report 1.5 mM DTT in some titrations. DTT use and the exact concentrations
      for each of the seven wild-type experiments are unspecified.
    source_locator: >-
      Table 1, CaMDwt row and footnote; Figure 3a; Methods, Cloning and protein
      expression, Purification of recombinant proteins, and Isothermal titration calorimetry.
    evidence:
      reference: DOI:10.1038/srep27383
      notes: >-
        Drmota Prebil et al., Scientific Reports (2016), CC BY 4.0.
        Chain A of PDB:2N8Y maps to residues 743–892 of UniProtKB:P12814.
"""
HISTORY = """curation_history:
  - timestamp: "2026-12-09T21:35:12Z"
    curator: codex
    action: ADD_EXPERIMENTAL_BINDING_AFFINITY
    changes: Added one source-reported calcium dissociation constant for the human ACTN1 domain.
    llm_assisted: true
"""


def should_enrich(text: str) -> bool:
    return not is_curated(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    if TARGET.is_symlink() or TARGET.resolve() != TARGET:
        parser.error("expected a regular file in the trait tree")
    text = TARGET.read_text(encoding="utf-8")
    record = yaml.safe_load(text)
    expected = yaml.safe_load(OBSERVATION)["experimental_binding_affinities"][0]
    event = yaml.safe_load(HISTORY)["curation_history"][0]
    if (record["identifier"] == "GO:0005509"
            and (record.get("experimental_binding_affinities") or []).count(expected) == 1
            and (record.get("curation_history") or []).count(event) == 1
            and record["mapping_status"] in {"PROPOSED", "REVIEWED"}):
        if errors := validate_one(TARGET):
            parser.error(f"existing record fails validation: {errors[0]['message']}")
        print("GO:0005509 already carries the ACTN1 affinity and curation event.")
        return 0
    if not should_enrich(text) or hashlib.sha256(text.encode()).hexdigest() != INPUT_SHA256:
        parser.error("calcium-binding record has changed; re-review the input before applying")
    out = replace_block(text, "mapping_status", "mapping_status: PROPOSED\n")
    out = append_to_section(out, "experimental_binding_affinities", OBSERVATION)
    out = append_to_section(out, "curation_history", HISTORY)
    if args.apply:
        write_validated_record(TARGET, out)
    print(f"GO:0005509: {'added' if args.apply else 'would add'} the ACTN1 calcium affinity.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
