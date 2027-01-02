"""File layout shared by the Pages builder and local detail readers."""

import gzip
import json
from collections.abc import Iterator
from pathlib import Path

# Committed semantic neighbors use this fixed layout, independent of detail size.
NEIGHBOR_BUCKETS = 256


def detail_files(folder: Path) -> Iterator[Path]:
    """Include both archived plain releases and current gzip releases."""
    yield from folder.glob("*.json")
    yield from folder.glob("*.json.gz")


def read_detail(path: Path) -> dict:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as stream:
        return json.load(stream)
