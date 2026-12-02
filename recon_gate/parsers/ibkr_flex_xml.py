import xml.etree.ElementTree as ET
from decimal import Decimal
from pathlib import Path
from typing import Dict, List, Tuple

from recon_gate.models import InputArtifact, SourceRecord
from recon_gate.parsers import resolve_canonical, sha256_file, to_decimal


def _find_line_numbers(raw_text: str, tag: str) -> List[int]:
    lines: List[int] = []
    marker = f"<{tag} "
    for idx, line in enumerate(raw_text.splitlines(), start=1):
        if marker in line:
            lines.append(idx)
    return lines


def parse_ibkr_flex_xml(
    path: Path, sec_master: Dict[str, str]
) -> Tuple[List[SourceRecord], InputArtifact]:
    raw_text = path.read_text(encoding="utf-8")
    root = ET.fromstring(raw_text)
    pos_lines = _find_line_numbers(raw_text, "OpenPosition")
    cash_lines = _find_line_numbers(raw_text, "CashReportCurrency")

    records: List[SourceRecord] = []
    for idx, elem in enumerate(root.findall(".//OpenPosition")):
        raw_id = elem.attrib["isin"].strip()
        canonical_id, mapped = resolve_canonical(raw_id, sec_master)
        line_no = pos_lines[idx] if idx < len(pos_lines) else idx + 1
        records.append(
            SourceRecord(
                source="IBKR_FLEX_XML",
                source_ref=f"{path.name}:L{line_no}",
                raw_id=raw_id,
                canonical_id=canonical_id,
                record_type="POSITION",
                quantity=to_decimal(elem.attrib["position"]),
                price=to_decimal(elem.attrib["markPrice"]),
                currency=elem.attrib["currency"].strip().upper(),
                fx_to_usd=to_decimal(elem.attrib["fxRateToBase"]),
                market_value_usd=to_decimal(elem.attrib["positionValue"]),
                alias_mapped=mapped,
                note=f"symbol={elem.attrib.get('symbol', '')}",
            )
        )

    for idx, elem in enumerate(root.findall(".//CashReportCurrency")):
        ccy = elem.attrib["currency"].strip().upper()
        ending_cash = to_decimal(elem.attrib["endingCash"])
        fx_rate = to_decimal(elem.attrib["fxRateToBase"])
        line_no = cash_lines[idx] if idx < len(cash_lines) else idx + 1
        records.append(
            SourceRecord(
                source="IBKR_FLEX_XML",
                source_ref=f"{path.name}:L{line_no}",
                raw_id=f"CASH_{ccy}_IBKR",
                canonical_id=f"CASH_{ccy}_IBKR",
                record_type="CASH",
                quantity=ending_cash,
                price=Decimal("1.00"),
                currency=ccy,
                fx_to_usd=fx_rate,
                market_value_usd=(ending_cash * fx_rate).quantize(Decimal("0.01")),
                alias_mapped=False,
                note="IBKR Flex cash balance",
            )
        )

    artifact = InputArtifact(
        source="IBKR_FLEX_XML",
        filename=path.name,
        format="XML",
        records_parsed=len(records),
        sha256=sha256_file(path),
    )
    return records, artifact
