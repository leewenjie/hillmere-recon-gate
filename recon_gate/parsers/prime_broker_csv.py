import csv
from pathlib import Path
from typing import Dict, List, Tuple

from recon_gate.models import InputArtifact, SourceRecord
from recon_gate.parsers import resolve_canonical, sha256_file, to_decimal


def parse_prime_broker_csv(
    path: Path, sec_master: Dict[str, str]
) -> Tuple[List[SourceRecord], InputArtifact]:
    records: List[SourceRecord] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for line_no, row in enumerate(reader, start=2):
            canonical_id, mapped = resolve_canonical(row["instrument_id"], sec_master)
            records.append(
                SourceRecord(
                    source="PRIME_BROKER_CSV",
                    source_ref=f"{path.name}:L{line_no}",
                    raw_id=row["instrument_id"].strip(),
                    canonical_id=canonical_id,
                    record_type=row["record_type"].strip().upper(),
                    quantity=to_decimal(row["quantity"]),
                    price=to_decimal(row["price"]),
                    currency=row["currency"].strip().upper(),
                    fx_to_usd=to_decimal(row["fx_to_usd"]),
                    market_value_usd=to_decimal(row["market_value_usd"]),
                    alias_mapped=mapped,
                    note=row.get("note", "").strip(),
                )
            )
    artifact = InputArtifact(
        source="PRIME_BROKER_CSV",
        filename=path.name,
        format="CSV",
        records_parsed=len(records),
        sha256=sha256_file(path),
    )
    return records, artifact
