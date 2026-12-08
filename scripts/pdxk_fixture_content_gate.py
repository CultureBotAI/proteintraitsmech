"""Replay the installed PDXK fixture's source checks with the original PANTHER/InterPro facts."""

from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from uniprot_record_content_gate import (
    ContentGateError,
    DEFAULT_INTERPRO_XML,
    DEFAULT_PANTHER_CLASSIFICATIONS,
    INTERPRO_109_XML_SHA256,
    PANTHER_19_CLASSIFICATIONS_SHA256,
    InterProEntry,
    PantherEntry,
    RecordContentGate,
    _value_sha256,
)

ROOT = Path(__file__).resolve().parents[1]
PROJECTION = ROOT / "data/grounding_snapshots/pdxk-4en4/public-thr148/legacy-content.json"
PROJECTION_SHA256 = "1fce19bb25d52859a769421f796bd26d10678a5168b730544674660766d79b47"
IDS = {"proteintraitsmech:METAL_BINDING_SITE", "CDD:cd01173", "PANTHER:PTHR10534"}


def projection(records, config):
    """Extract exactly the entries read by the unmodified full-file provider loaders."""
    if {r["identifier"] for r in records} != IDS or len(records) != len(IDS):
        raise ContentGateError("expected the three PDXK fixture records")
    if (
        config.interpro_xml_sha256 != INTERPRO_109_XML_SHA256
        or config.panther_classifications_sha256 != PANTHER_19_CLASSIFICATIONS_SHA256
    ):
        raise ContentGateError("unexpected release pins for legacy PDXK content")
    full = RecordContentGate(records, config)
    (ipr,) = full.interpro_entries.values()
    (panther,) = full.panther_entries.values()
    if (
        ipr.accession != "IPR004625"
        or panther.accession != "PTHR10534"
        or full.pfam_entries
        or full.pfam_integrations
    ):
        raise ContentGateError("unexpected native content sources for PDXK rehearsal")
    (record,) = (r for r in records if r["identifier"] == "PANTHER:PTHR10534")
    fields = asdict(ipr)
    abstract = fields.pop("abstract")
    if record["definition"] != abstract:
        raise ContentGateError(
            "installed PANTHER record no longer retains the native InterPro abstract"
        )
    return {
        "interpro": {
            "attribution": "EMBL-EBI InterPro 109.0, https://www.ebi.ac.uk/interpro/entry/InterPro/IPR004625/",
            "source_sha256": full.interpro_binding["sha256"],
            "entry": fields,
            "abstract_sha256": hashlib.sha256(abstract.encode()).hexdigest(),
            "entry_sha256": _value_sha256(ipr.projection()),
            "panther_projection_sha256": _value_sha256(ipr.panther_projection()),
        },
        "panther": {
            "attribution": "PANTHER 19.0, https://www.pantherdb.org/, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
            "source_sha256": full.panther_binding["sha256"],
            "entry": asdict(panther),
            "entry_sha256": _value_sha256(panther.projection()),
        },
    }


class PdxkContentGate(RecordContentGate):
    """Only source loading differs. All record and candidate checks run on the native entry types."""

    def __init__(self, records, config):
        if {r["identifier"] for r in records} != IDS or len(records) != len(IDS):
            raise ContentGateError("pinned legacy content requires the three PDXK fixture records")
        try:
            raw = PROJECTION.read_bytes()
        except OSError as exc:
            raise ContentGateError(f"PDXK legacy content snapshot unavailable: {exc}") from exc
        if hashlib.sha256(raw).hexdigest() != PROJECTION_SHA256:
            raise ContentGateError("PDXK legacy content snapshot digest mismatch")
        self.snapshot = json.loads(raw)
        self.definition = next(
            r["definition"] for r in records if r["identifier"] == "PANTHER:PTHR10534"
        )
        super().__init__(records, config)

    def _read_interpro(self, config, wanted_iprs, wanted_hamap, wanted_pfam, wanted_panther):
        if config.interpro_xml.exists():
            return super()._read_interpro(
                config, wanted_iprs, wanted_hamap, wanted_pfam, wanted_panther
            )
        data = self.snapshot["interpro"]
        if (
            wanted_iprs != {"IPR004625"}
            or wanted_hamap
            or wanted_pfam
            or wanted_panther != {"PTHR10534"}
            or config.interpro_xml != DEFAULT_INTERPRO_XML
            or data["source_sha256"] != config.interpro_xml_sha256
            or hashlib.sha256(self.definition.encode()).hexdigest() != data["abstract_sha256"]
        ):
            raise ContentGateError("unexpected source request for the PDXK InterPro entry")
        ipr = InterProEntry(abstract=self.definition, **data["entry"])
        if (
            _value_sha256(ipr.projection()) != data["entry_sha256"]
            or _value_sha256(ipr.panther_projection()) != data["panther_projection_sha256"]
        ):
            raise ContentGateError("native InterPro entry projection mismatch")
        return (
            {ipr.accession: ipr},
            {},
            {
                "kind": "INTERPRO_XML",
                "path": str(DEFAULT_INTERPRO_XML.relative_to(ROOT)),
                "sha256": data["source_sha256"],
            },
        )

    def _read_panther(self, config, wanted):
        if config.panther_classifications.exists():
            return super()._read_panther(config, wanted)
        data = self.snapshot["panther"]
        entry = PantherEntry(**data["entry"])
        if (
            wanted != {entry.accession}
            or config.panther_classifications != DEFAULT_PANTHER_CLASSIFICATIONS
            or data["source_sha256"] != config.panther_classifications_sha256
            or _value_sha256(entry.projection()) != data["entry_sha256"]
        ):
            raise ContentGateError("native PANTHER entry projection mismatch")
        return {entry.accession: entry}, {
            "kind": "PANTHER_HMM_CLASSIFICATIONS",
            "path": str(DEFAULT_PANTHER_CLASSIFICATIONS.relative_to(ROOT)),
            "sha256": data["source_sha256"],
        }
