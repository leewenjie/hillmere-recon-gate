from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Tuple

from recon_gate.models import BreakItem, ReconciledLine, SourceRecord

PRICE_TOLERANCE_BPS = Decimal("50")
FX_TOLERANCE_BPS = Decimal("5")

SOURCE_PRIORITY = {
    "PRIME_BROKER_CSV": 1,
    "IBKR_FLEX_XML": 2,
    "CUSTODIAN_CSV": 3,
    "FUND_ADMIN_CSV": 4,
}


def _q2(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _bps_diff(a: Decimal, b: Decimal) -> Decimal:
    if a == 0:
        return Decimal("0")
    return ((abs(a - b) / abs(a)) * Decimal("10000")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )


def reconcile_records(
    records: List[SourceRecord], cycle_date: str
) -> Tuple[List[ReconciledLine], List[BreakItem], Dict[str, Decimal]]:
    """Deterministically reconcile multi-custodian positions, cash, and accruals."""
    by_id: Dict[str, List[SourceRecord]] = defaultdict(list)
    for rec in records:
        by_id[rec.canonical_id].append(rec)

    reconciled: List[ReconciledLine] = []
    breaks: List[BreakItem] = []
    break_seq = 1

    def next_break_id() -> str:
        nonlocal break_seq
        bid = f"BRK-{break_seq:03d}"
        break_seq += 1
        return bid

    for canonical_id in sorted(by_id.keys()):
        group = sorted(
            by_id[canonical_id], key=lambda r: SOURCE_PRIORITY.get(r.source, 99)
        )
        primary = group[0]
        secondary = group[1] if len(group) > 1 else None

        if primary.record_type == "ACCRUAL":
            reconciled.append(
                ReconciledLine(
                    canonical_id=canonical_id,
                    record_type="ACCRUAL",
                    reconciled_qty=primary.quantity,
                    reconciled_price=primary.price,
                    currency=primary.currency,
                    fx_to_usd=primary.fx_to_usd,
                    nav_usd=_q2(primary.market_value_usd),
                    authoritative_source=primary.source,
                    source_ref=primary.source_ref,
                )
            )
            breaks.append(
                BreakItem(
                    break_id=next_break_id(),
                    cycle_date=cycle_date,
                    severity="LOW",
                    status="AUTO_RESOLVED",
                    rule_id="RULE_ADMIN_ACCRUAL",
                    instrument_id=canonical_id,
                    break_type="ACCRUED_ADMIN_ENTRY",
                    source_a=primary.source,
                    source_a_ref=primary.source_ref,
                    source_b="PRIME_BROKER_CSV",
                    source_b_ref="NOT_PRESENT",
                    source_a_val=primary.market_value_usd,
                    source_b_val=Decimal("0.00"),
                    diff_val=primary.market_value_usd,
                    nav_impact_usd=_q2(primary.market_value_usd),
                    disposition=primary.note or "Verified fund admin accrual included in NAV bridge",
                )
            )
            continue

        if secondary is None:
            # Single-source position outside cash is escalated as an orphan position
            if primary.record_type == "POSITION":
                breaks.append(
                    BreakItem(
                        break_id=next_break_id(),
                        cycle_date=cycle_date,
                        severity="HIGH",
                        status="ESCALATED_HUMAN",
                        rule_id="RULE_ORPHAN_POSITION",
                        instrument_id=canonical_id,
                        break_type="SINGLE_SOURCE_POSITION",
                        source_a=primary.source,
                        source_a_ref=primary.source_ref,
                        source_b="PRIME_BROKER_CSV",
                        source_b_ref="NOT_PRESENT",
                        source_a_val=primary.quantity,
                        source_b_val=Decimal("0.00"),
                        diff_val=primary.quantity,
                        nav_impact_usd=_q2(primary.market_value_usd),
                        disposition="Present in single custodian feed only; escalated for ops confirmation before NAV sign-off",
                    )
                )
            reconciled.append(
                ReconciledLine(
                    canonical_id=canonical_id,
                    record_type=primary.record_type,
                    reconciled_qty=primary.quantity,
                    reconciled_price=primary.price,
                    currency=primary.currency,
                    fx_to_usd=primary.fx_to_usd,
                    nav_usd=_q2(primary.market_value_usd),
                    authoritative_source=primary.source,
                    source_ref=primary.source_ref,
                )
            )
            continue

        # Two or more sources present for the same canonical instrument or cash balance
        if primary.record_type == "CASH":
            fx_bps = _bps_diff(primary.fx_to_usd, secondary.fx_to_usd)
            if primary.fx_to_usd != secondary.fx_to_usd:
                severity = "LOW" if fx_bps <= FX_TOLERANCE_BPS else "HIGH"
                status = "AUTO_RESOLVED" if severity == "LOW" else "ESCALATED_HUMAN"
                nav_diff = _q2(primary.market_value_usd - secondary.market_value_usd)
                breaks.append(
                    BreakItem(
                        break_id=next_break_id(),
                        cycle_date=cycle_date,
                        severity=severity,
                        status=status,
                        rule_id="RULE_FX_TOLERANCE_5BPS",
                        instrument_id=canonical_id,
                        break_type="FX_CUTOFF_ROUNDING",
                        source_a=primary.source,
                        source_a_ref=primary.source_ref,
                        source_b=secondary.source,
                        source_b_ref=secondary.source_ref,
                        source_a_val=primary.fx_to_usd,
                        source_b_val=secondary.fx_to_usd,
                        diff_val=primary.fx_to_usd - secondary.fx_to_usd,
                        nav_impact_usd=nav_diff,
                        disposition=f"FX diff {fx_bps} bps vs {FX_TOLERANCE_BPS} bps tolerance; {primary.source} cutoff applied",
                    )
                )
            reconciled.append(
                ReconciledLine(
                    canonical_id=canonical_id,
                    record_type="CASH",
                    reconciled_qty=primary.quantity,
                    reconciled_price=Decimal("1.00"),
                    currency=primary.currency,
                    fx_to_usd=primary.fx_to_usd,
                    nav_usd=_q2(primary.market_value_usd),
                    authoritative_source=primary.source,
                    source_ref=primary.source_ref,
                    secondary_ref=secondary.source_ref,
                )
            )
            continue

        # POSITION reconciliation across primary and secondary
        if primary.quantity != secondary.quantity:
            qty_diff = primary.quantity - secondary.quantity
            nav_impact = _q2(primary.market_value_usd - secondary.market_value_usd)
            breaks.append(
                BreakItem(
                    break_id=next_break_id(),
                    cycle_date=cycle_date,
                    severity="HIGH",
                    status="ESCALATED_HUMAN",
                    rule_id="RULE_QTY_EXACT_MATCH",
                    instrument_id=canonical_id,
                    break_type="QUANTITY_MISMATCH",
                    source_a=primary.source,
                    source_a_ref=primary.source_ref,
                    source_b=secondary.source,
                    source_b_ref=secondary.source_ref,
                    source_a_val=primary.quantity,
                    source_b_val=secondary.quantity,
                    diff_val=qty_diff,
                    nav_impact_usd=nav_impact,
                    disposition=primary.note or "Quantity mismatch between custodians; escalated for ops sign-off",
                )
            )
        elif primary.price != secondary.price:
            px_bps = _bps_diff(primary.price, secondary.price)
            severity = "HIGH" if px_bps > PRICE_TOLERANCE_BPS else "LOW"
            status = "ESCALATED_HUMAN" if severity == "HIGH" else "AUTO_RESOLVED"
            nav_impact = _q2(secondary.market_value_usd - primary.market_value_usd)
            breaks.append(
                BreakItem(
                    break_id=next_break_id(),
                    cycle_date=cycle_date,
                    severity=severity,
                    status=status,
                    rule_id="RULE_PX_TOLERANCE_50BPS",
                    instrument_id=canonical_id,
                    break_type=f"PRICE_VARIANCE_{int(px_bps)}BPS",
                    source_a=secondary.source,
                    source_a_ref=secondary.source_ref,
                    source_b=primary.source,
                    source_b_ref=primary.source_ref,
                    source_a_val=secondary.price,
                    source_b_val=primary.price,
                    diff_val=secondary.price - primary.price,
                    nav_impact_usd=nav_impact,
                    disposition=f"Price variance {px_bps} bps (limit {PRICE_TOLERANCE_BPS} bps); {primary.source} composite close applied in draft NAV",
                )
            )
        elif primary.alias_mapped or secondary.alias_mapped:
            mapped_rec = secondary if secondary.alias_mapped else primary
            breaks.append(
                BreakItem(
                    break_id=next_break_id(),
                    cycle_date=cycle_date,
                    severity="LOW",
                    status="AUTO_RESOLVED",
                    rule_id="RULE_SECURITY_MASTER_ALIAS",
                    instrument_id=canonical_id,
                    break_type="TICKER_ALIAS_MAP",
                    source_a=mapped_rec.source,
                    source_a_ref=mapped_rec.source_ref,
                    source_b=primary.source if mapped_rec is secondary else secondary.source,
                    source_b_ref=primary.source_ref if mapped_rec is secondary else secondary.source_ref,
                    source_a_val=mapped_rec.quantity,
                    source_b_val=primary.quantity,
                    diff_val=Decimal("0.00"),
                    nav_impact_usd=Decimal("0.00"),
                    disposition=f"Mapped alias {mapped_rec.raw_id} to {canonical_id} via static security master; exact quantity match",
                )
            )

        reconciled.append(
            ReconciledLine(
                canonical_id=canonical_id,
                record_type="POSITION",
                reconciled_qty=primary.quantity,
                reconciled_price=primary.price,
                currency=primary.currency,
                fx_to_usd=primary.fx_to_usd,
                nav_usd=_q2(primary.market_value_usd),
                authoritative_source=primary.source,
                source_ref=primary.source_ref,
                secondary_ref=secondary.source_ref,
            )
        )

    positions_nav = _q2(
        sum((r.nav_usd for r in reconciled if r.record_type == "POSITION"), Decimal("0.00"))
    )
    cash_nav = _q2(
        sum((r.nav_usd for r in reconciled if r.record_type == "CASH"), Decimal("0.00"))
    )
    accruals_nav = _q2(
        sum((r.nav_usd for r in reconciled if r.record_type == "ACCRUAL"), Decimal("0.00"))
    )
    total_nav = _q2(positions_nav + cash_nav + accruals_nav)

    nav_bridge = {
        "positions_usd": positions_nav,
        "cash_usd": cash_nav,
        "accruals_usd": accruals_nav,
        "total_nav_usd": total_nav,
    }
    return reconciled, breaks, nav_bridge
