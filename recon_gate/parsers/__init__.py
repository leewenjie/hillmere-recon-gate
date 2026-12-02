import csv
import hashlib
from decimal import Decimal
from pathlib import Path
from typing import Dict, Tuple


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def load_security_master(path: Path) -> Dict[str, str]:
    """Return mapping of alias (canonical ISIN, SEDOL, ticker) -> canonical ISIN."""
    mapping: Dict[str, str] = {}
    with path.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            canonical = row["canonical_isin"].strip()
            mapping[canonical] = canonical
            if row.get("sedol_alias"):
                mapping[row["sedol_alias"].strip()] = canonical
            if row.get("ticker"):
                mapping[row["ticker"].strip()] = canonical
    return mapping


def resolve_canonical(raw_id: str, sec_master: Dict[str, str]) -> Tuple[str, bool]:
    raw = raw_id.strip()
    canonical = sec_master.get(raw, raw)
    return canonical, (canonical != raw)


def to_decimal(val: str) -> Decimal:
    return Decimal(val.strip())
