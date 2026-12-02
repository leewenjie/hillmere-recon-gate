import csv
from decimal import Decimal
from pathlib import Path
from typing import List, Tuple

from recon_gate.models import InputArtifact, SourceRecord
from recon_gate.parsers import sha256_file, to_decimal


def parse_admin_accruals_csv(path: Path) -> Tuple[List[SourceRecord], InputArtifact]:
    records: List[SourceRecord] = []
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for line_no, row in enumerate(reader, start=2):
            amt = to_decimal(row["amount_usd"])
            accrual_id = row["accrual_id"].strip()
            records.append(
                SourceRecord(
                    source="FUND_ADMIN_CSV",
                    source_ref=f"{path.name}:L{line_no}",
                    raw_id=accrual_id,
                    canonical_id=accrual_id,
                    record_type="ACCRUAL",
                    quantity=Decimal("1.00"),
                    price=amt,
                    currency="USD",
                    fx_to_usd=Decimal("1.0000"),
                    market_value_usd=amt,
                    alias_mapped=False,
                    note=row.get("note", "").strip(),
                )
            )
    artifact = InputArtifact(
        source="FUND_ADMIN_CSV",
        filename=path.name,
        format="CSV",
        records_parsed=len(records),
        sha256=sha256_file(path),
    )
    return records, artifact
