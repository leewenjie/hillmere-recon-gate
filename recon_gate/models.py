from dataclasses import dataclass
from decimal import Decimal
from typing import Optional


@dataclass(frozen=True)
class SourceRecord:
    source: str
    source_ref: str
    raw_id: str
    canonical_id: str
    record_type: str  # POSITION | CASH | ACCRUAL
    quantity: Decimal
    price: Decimal
    currency: str
    fx_to_usd: Decimal
    market_value_usd: Decimal
    alias_mapped: bool = False
    note: str = ""


@dataclass(frozen=True)
class InputArtifact:
    source: str
    filename: str
    format: str
    records_parsed: int
    sha256: str


@dataclass(frozen=True)
class BreakItem:
    break_id: str
    cycle_date: str
    severity: str       # HIGH | LOW
    status: str         # ESCALATED_HUMAN | AUTO_RESOLVED
    rule_id: str
    instrument_id: str
    break_type: str
    source_a: str
    source_a_ref: str
    source_b: str
    source_b_ref: str
    source_a_val: Decimal
    source_b_val: Decimal
    diff_val: Decimal
    nav_impact_usd: Decimal
    disposition: str


@dataclass(frozen=True)
class ReconciledLine:
    canonical_id: str
    record_type: str
    reconciled_qty: Decimal
    reconciled_price: Decimal
    currency: str
    fx_to_usd: Decimal
    nav_usd: Decimal
    authoritative_source: str
    source_ref: str
    secondary_ref: Optional[str] = None
