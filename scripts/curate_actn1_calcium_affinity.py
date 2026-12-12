"""Apply the two 2016 ACTN1 calcium affinity measurements to GO:0005509.

Input: the GO:0005509 trait YAML. Output: the same record with the Table 1
wild-type and D800A results and curation history (#1470, #1471), 2026-12-09.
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
WT_ONLY_SHA256 = "9c1f4c47461902dabb571dd7d4530ad8a4e25e256e0c66e4333db7a651ba889c"
ROW = """  - target_protein_id: UniProtKB:P12814
    target_material: >-
      {construct} human alpha-actinin-1 calmodulin-like domain, residues 743–892.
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
    value: {kd}
    unit: MICROMOLAR
    uncertainty:
      kind: SD
      value: {sd}
      description: Standard deviation across {replicates} experiments.
    replicates: {replicates}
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
      - name: injection_volume
        value: 2 or 4 µL in the reported protocol
      - name: injection_interval
        value: Usually 5 minutes in the reported protocol
    limitations: >-
      The measurement applies to the isolated {construct_lower} domain. The authors
      report 1.5 mM DTT in some titrations. DTT use, exact concentrations and
      injection settings for individual replicates are unspecified.
    source_locator: >-
      Table 1, {table_row} row and footnote; Figure {figure}; Methods, Cloning and protein
      expression, Purification of recombinant proteins, and Isothermal titration calorimetry.
    evidence:
      reference: DOI:10.1038/srep27383
      notes: >-
        Drmota Prebil et al., Scientific Reports (2016), CC BY 4.0.
        {evidence_note}
"""
OBSERVATIONS = "experimental_binding_affinities:\n" + ROW.format(
    construct="Wild-type", construct_lower="wild-type", kd=104.2, sd=15.4, replicates=7,
    table_row="CaMDwt", figure="3a",
    evidence_note="Chain A of PDB:2N8Y maps to residues 743–892 of UniProtKB:P12814.",
) + ROW.format(
    construct="D800A", construct_lower="D800A", kd=82.2, sd=12.9, replicates=8,
    table_row="CaMD_D800A", figure="3d",
    evidence_note="The assayed domain carries the Asp800-to-alanine substitution in EF2.",
)
HISTORY = """curation_history:
  - timestamp: "2026-12-09T21:35:12Z"
    curator: codex
    action: ADD_EXPERIMENTAL_BINDING_AFFINITY
    changes: Added one source-reported calcium dissociation constant for the human ACTN1 domain.
    llm_assisted: true
"""
FOLLOWUP = """curation_history:
  - timestamp: "2026-12-09T21:40:08Z"
    curator: codex
    action: EXTEND_EXPERIMENTAL_BINDING_AFFINITY
    changes: Added the D800A measurement and the study's injection volumes and intervals to both rows.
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
    expected = yaml.safe_load(OBSERVATIONS)["experimental_binding_affinities"]
    events = [yaml.safe_load(block)["curation_history"][0] for block in (HISTORY, FOLLOWUP)]
    observations = record.get("experimental_binding_affinities") or []
    history = record.get("curation_history") or []
    if (record["identifier"] == "GO:0005509"
            and all(observations.count(row) == 1 for row in expected)
            and all(history.count(event) == 1 for event in events)
            and record["mapping_status"] in {"PROPOSED", "REVIEWED"}):
        if errors := validate_one(TARGET):
            parser.error(f"existing record fails validation: {errors[0]['message']}")
        print("GO:0005509 already carries both ACTN1 affinities and curation events.")
        return 0
    digest = hashlib.sha256(text.encode()).hexdigest()
    if digest == INPUT_SHA256 and should_enrich(text):
        out = replace_block(text, "mapping_status", "mapping_status: PROPOSED\n")
        out = append_to_section(out, "experimental_binding_affinities", OBSERVATIONS)
        out = append_to_section(out, "curation_history", HISTORY)
    elif digest == WT_ONLY_SHA256:
        out = replace_block(text, "experimental_binding_affinities", OBSERVATIONS)
    else:
        parser.error("calcium-binding record has changed; re-review the input before applying")
    out = append_to_section(out, "curation_history", FOLLOWUP)
    if args.apply:
        write_validated_record(TARGET, out)
    print(f"GO:0005509: {'updated' if args.apply else 'would update'} the ACTN1 calcium affinities.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
