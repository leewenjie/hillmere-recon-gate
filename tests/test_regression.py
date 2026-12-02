import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from recon_gate.cli import main
from recon_gate.engine.reconcile import reconcile_records
from recon_gate.models import ReconciledLine
from recon_gate.parsers import load_security_master
from recon_gate.parsers.admin_accruals_csv import parse_admin_accruals_csv
from recon_gate.parsers.custodian_csv import parse_custodian_csv
from recon_gate.parsers.ibkr_flex_xml import parse_ibkr_flex_xml
from recon_gate.parsers.prime_broker_csv import parse_prime_broker_csv
from recon_gate.validators.strict_gate import run_strict_gates

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DIR = ROOT / "sample_data"
SEC_MASTER = ROOT / "config" / "security_master.csv"


class TestDeterministicReconGate(unittest.TestCase):
    def _load_all(self):
        sm = load_security_master(SEC_MASTER)
        recs = []
        arts = []
        for fn, path in [
            (parse_prime_broker_csv, SAMPLE_DIR / "pb_positions_20261130.csv"),
            (parse_ibkr_flex_xml, SAMPLE_DIR / "ibkr_flex_20261130.xml"),
            (parse_custodian_csv, SAMPLE_DIR / "custodian_statement_20261130.csv"),
        ]:
            r, a = fn(path, sm)
            recs.extend(r)
            arts.append(a)
        r, a = parse_admin_accruals_csv(SAMPLE_DIR / "admin_accruals_20261130.csv")
        recs.extend(r)
        arts.append(a)
        return recs, arts

    def test_exact_decimal_nav_bridge_passes_strict_gate(self):
        recs, arts = self._load_all()
        reconciled, breaks, bridge = reconcile_records(recs, "2026-11-30")
        ok, checks, unverified = run_strict_gates(
            reconciled, breaks, bridge, arts, bridge["total_nav_usd"]
        )
        self.assertTrue(ok)
        self.assertEqual(unverified, 0)
        self.assertEqual(bridge["positions_usd"], Decimal("3032251.50"))
        self.assertEqual(bridge["cash_usd"], Decimal("1867790.40"))
        self.assertEqual(bridge["accruals_usd"], Decimal("-8997.57"))
        self.assertEqual(bridge["total_nav_usd"], Decimal("4891044.33"))
        self.assertTrue(all(c.passed for c in checks))

    def test_high_severity_breaks_escalated_with_line_provenance(self):
        recs, _ = self._load_all()
        _, breaks, _ = reconcile_records(recs, "2026-11-30")
        high = {b.instrument_id: b for b in breaks if b.severity == "HIGH"}
        self.assertEqual(
            set(high.keys()),
            {"ISIN_SG1L01001701", "ISIN_US0378331005", "ISIN_CH0012032048"},
        )
        self.assertEqual(high["ISIN_SG1L01001701"].break_type, "QUANTITY_MISMATCH")
        self.assertEqual(high["ISIN_SG1L01001701"].diff_val, Decimal("-500.00"))
        self.assertIn(":L", high["ISIN_SG1L01001701"].source_a_ref)
        self.assertIn("PRICE_VARIANCE", high["ISIN_US0378331005"].break_type)
        self.assertEqual(high["ISIN_CH0012032048"].break_type, "SINGLE_SOURCE_POSITION")

    def test_low_severity_alias_fx_and_accruals_auto_resolved(self):
        recs, _ = self._load_all()
        _, breaks, _ = reconcile_records(recs, "2026-11-30")
        low_types = {b.break_type for b in breaks if b.severity == "LOW"}
        self.assertIn("TICKER_ALIAS_MAP", low_types)
        self.assertIn("FX_CUTOFF_ROUNDING", low_types)
        self.assertIn("ACCRUED_ADMIN_ENTRY", low_types)

    def test_strict_gate_fails_on_one_cent_arithmetic_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc = main(
                [
                    "reconcile",
                    "--input-dir",
                    str(SAMPLE_DIR),
                    "--output-dir",
                    tmp,
                    "--cycle",
                    "2026-11-30",
                    "--gate",
                    "strict",
                    "--inject-drift",
                    "0.01",
                ]
            )
            self.assertEqual(rc, 2)
            audit = json.loads((Path(tmp) / "nav_bridge_audit.json").read_text())
            self.assertFalse(audit["gates_passed"])
            self.assertFalse((Path(tmp) / "break_log.csv").exists())

    def test_strict_gate_fails_on_missing_source_line_citation(self):
        recs, arts = self._load_all()
        reconciled, breaks, bridge = reconcile_records(recs, "2026-11-30")
        corrupted = list(reconciled)
        corrupted[0] = ReconciledLine(
            canonical_id=corrupted[0].canonical_id,
            record_type=corrupted[0].record_type,
            reconciled_qty=corrupted[0].reconciled_qty,
            reconciled_price=corrupted[0].reconciled_price,
            currency=corrupted[0].currency,
            fx_to_usd=corrupted[0].fx_to_usd,
            nav_usd=corrupted[0].nav_usd,
            authoritative_source=corrupted[0].authoritative_source,
            source_ref="",  # missing citation must trip strict gate
        )
        ok, _, unverified = run_strict_gates(
            corrupted, breaks, bridge, arts, bridge["total_nav_usd"]
        )
        self.assertFalse(ok)
        self.assertEqual(unverified, 1)

    def test_cli_end_to_end_deterministic_outputs(self):
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            for out in (tmp1, tmp2):
                rc = main(
                    [
                        "reconcile",
                        "--input-dir",
                        str(SAMPLE_DIR),
                        "--output-dir",
                        out,
                        "--cycle",
                        "2026-11-30",
                        "--gate",
                        "strict",
                    ]
                )
                self.assertEqual(rc, 0)
            self.assertEqual(
                (Path(tmp1) / "break_log.csv").read_text(),
                (Path(tmp2) / "break_log.csv").read_text(),
            )
            self.assertEqual(
                (Path(tmp1) / "reconciled_positions.csv").read_text(),
                (Path(tmp2) / "reconciled_positions.csv").read_text(),
            )


if __name__ == "__main__":
    unittest.main()
