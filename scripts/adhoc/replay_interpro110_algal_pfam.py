"""Replay the two algal Pfam discovery pilots from frozen Parquet and FASTA (2026-12-15).

Inputs are the InterPro 110.0 manifest, shard 21 footer and selected row group,
plus the Swiss-Prot 2026_03 canonical FASTA. Output is a JSON observation on
stdout. See research/interpro110-algal-pfam.md for byte ranges and provenance.
"""

import argparse
import gzip
import io
import json
import tempfile
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from verify_plant_carbon_evidence import HASHES, check, digest, verified_stream

MANIFEST = "uniprotkb_matches_manifest.snappy.parquet"
SHARD = "uniprotkb_matches_00021.snappy.parquet"
MANIFEST_SHA256 = "7d82cd3c2184a3d77900f248c6d0dcee88e5127c51162f5bb9c9ecad3262ff4c"
FOOTER_SHA256 = "08c2d7b15f3f74c58e1c4af29b84e8480a0eb13c601abc8df7ae623aa3d9714a"
PILOTS = {
    "psbx": ("PF06596", {"P51197"}, 58, "4096fac4fdf2d4442c3de3e4567003f1e122f8a46773edfd98ee2d3ae1844f06"),
    "petm": ("PF08041", {"P51275", "Q42496"}, 171, "f0adf5628fc37e13fa57d90d917bead7eff3306965c890eeb43c52a29bab4227"),
}


def pinned_bytes(path, expected_digest):
    raw = path.read_bytes()
    check(digest(raw) == expected_digest, f"{path.name}: digest differs from acquisition")
    return raw


def reviewed_sequences(fasta, accessions):
    records = {}
    selected = None
    with verified_stream(fasta, HASHES["fasta"]) as raw, gzip.open(raw, "rt", encoding="ascii") as lines:
        for line in lines:
            if line.startswith(">"):
                prefix, accession, description = line.rstrip().split("|", 2)
                selected = accession if accession in accessions else None
                if selected:
                    check(prefix == ">sp" and selected not in records, f"{selected}: FASTA identity")
                    fields = dict(token.split("=", 1) for token in description.split() if "=" in token)
                    records[selected] = (fields["OX"], int(fields["SV"]), [])
            elif selected:
                records[selected][2].append(line.strip())
    check(records.keys() == accessions, "missing FASTA record")
    return records


def matching_groups(parquet, signature):
    index = parquet.schema.names.index("match_accession")
    matches = []
    for i in range(parquet.num_row_groups):
        stats = parquet.metadata.row_group(i).column(index).statistics
        check(stats is not None and stats.has_min_max, "row group lacks signature statistics")
        if stats.min <= signature <= stats.max:
            matches.append(i)
    return matches


def archived_group(source, pilot):
    signature, _, group_no, group_sha256 = PILOTS[pilot]
    manifest = pq.read_table(io.BytesIO(pinned_bytes(source / MANIFEST, MANIFEST_SHA256)))
    shards = [
        item for item in manifest.to_pylist()
        if item["first_match_accession"].upper() <= signature <= item["last_match_accession"].upper()
    ]
    check(len(shards) == 1 and shards[0]["file_name"] == SHARD, "signature shard differs")
    shard = shards[0]
    check(shard["release_number"] == "110.0", "release mismatch")
    footer = pinned_bytes(source / "shard21-footer.bin", FOOTER_SHA256)
    data = pinned_bytes(source / f"rg{group_no}.bin", group_sha256)
    with tempfile.TemporaryFile() as view:
        view.write(b"PAR1")
        view.seek(shard["file_size_bytes"] - len(footer))
        view.write(footer)
        view.flush()
        parquet = pq.ParquetFile(view)
        check(matching_groups(parquet, signature) == [group_no], "signature row groups differ")
        group = parquet.metadata.row_group(group_no)
        chunks = [group.column(i) for i in range(group.num_columns)]
        spans = []
        for chunk in chunks:
            start = chunk.dictionary_page_offset if chunk.has_dictionary_page else chunk.data_page_offset
            spans.append((start, start + chunk.total_compressed_size))
        first = min(start for start, _ in spans)
        last = max(end for _, end in spans)
        check(last - first == len(data), "row group range differs from footer")
        view.seek(first)
        view.write(data)
        view.flush()
        group_rows = parquet.read_row_group(group_no)
    return group_rows, first, last


def observations(source, pilot, fasta):
    signature, accessions, group_no, group_sha256 = PILOTS[pilot]
    group_rows, first, last = archived_group(source, pilot)
    selected = group_rows.filter(
        pc.and_(pc.equal(group_rows["match_accession"], signature),
                pc.is_in(group_rows["protein_accession"], value_set=pa.array(sorted(accessions))))
    ).to_pylist()
    check(sorted(row["protein_accession"] for row in selected) == sorted(accessions),
          "expected one complete match per pilot protein")
    records = reviewed_sequences(fasta, accessions)
    for row in selected:
        accession = row["protein_accession"]
        taxon, sequence_version, parts = records[accession]
        sequence = "".join(parts)
        check(row["match_database"] == "PFAM" and row["match_database_version"] == "38.2",
              "Pfam version mismatch")
        check(row["protein_status"] == "reviewed" and row["taxonomy_id"] == taxon
              and row["protein_length"] == len(sequence), f"{accession}: frozen protein differs")
        start, end = row["location_start"], row["location_end"]
        check(1 <= start <= end <= len(sequence) and row["location_fragments"] == f"{start}-{end}-S",
              f"{accession}: expected a single continuous interval")
        if pilot == "psbx":
            check((start, end) == (1, 39), "PsbX native control interval mismatch")
        row["sequence_version"] = sequence_version
        row["sequence_sha256"] = digest(sequence.encode("ascii"))
        row["interval_sha256"] = digest(sequence[start - 1:end].encode("ascii"))
    return {
        "interpro_release": "110.0", "swiss_prot_release": "2026_03",
        "shard": SHARD, "row_group": group_no, "inclusive_byte_range": [first, last - 1],
        "row_group_sha256": group_sha256, "footer_sha256": FOOTER_SHA256,
        "manifest_sha256": MANIFEST_SHA256, "fasta_sha256": HASHES["fasta"],
        "observations": sorted(selected, key=lambda row: row["protein_accession"]),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pilot", choices=sorted(PILOTS), required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--fasta", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(observations(args.source, args.pilot, args.fasta), indent=2, sort_keys=True))
