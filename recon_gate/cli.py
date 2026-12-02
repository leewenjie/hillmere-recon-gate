import argparse
import csv
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path
from typing import List

from recon_gate import __version__
from recon_gate.engine.reconcile import reconcile_records
from recon_gate.models import BreakItem, InputArtifact, ReconciledLine, SourceRecord
from recon_gate.parsers import load_security_master
from recon_gate.parsers.admin_accruals_csv import parse_admin_accruals_csv
from recon_gate.parsers.custodian_csv import parse_custodian_csv
from recon_gate.parsers.ibkr_flex_xml import parse_ibkr_flex_xml
from recon_gate.parsers.prime_broker_csv import parse_prime_broker_csv
from recon_gate.validators.strict_gate import run_strict_gates


def _write_break_log(path: Path, breaks: List[BreakItem]) -> None:
    fields = [
        "break_id",
        "cycle_date",
        "severity",
        "status",
        "rule_id",
        "instrument_id",
        "break_type",
        "source_a",
        "source_a_ref",
        "source_b",
        "source_b_ref",
        "source_a_val",
        "source_b_val",
        "diff_val",
        "nav_impact_usd",
        "disposition",
    ]
    ordered = sorted(breaks, key=lambda b: (0 if b.severity == "HIGH" else 1, b.break_id))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for b in ordered:
            w.writerow(
                {
                    "break_id": b.break_id,
                    "cycle_date": b.cycle_date,
                    "severity": b.severity,
                    "status": b.status,
                    "rule_id": b.rule_id,
                    "instrument_id": b.instrument_id,
                    "break_type": b.break_type,
                    "source_a": b.source_a,
                    "source_a_ref": b.source_a_ref,
                    "source_b": b.source_b,
                    "source_b_ref": b.source_b_ref,
                    "source_a_val": f"{b.source_a_val}",
                    "source_b_val": f"{b.source_b_val}",
                    "diff_val": f"{b.diff_val}",
                    "nav_impact_usd": f"{b.nav_impact_usd:.2f}",
                    "disposition": b.disposition,
                }
            )


def _write_positions_csv(path: Path, lines: List[ReconciledLine]) -> None:
    fields = [
        "canonical_id",
        "record_type",
        "reconciled_qty",
        "reconciled_price",
        "currency",
        "fx_to_usd",
        "nav_usd",
        "authoritative_source",
        "source_ref",
        "secondary_ref",
    ]
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in lines:
            w.writerow(
                {
                    "canonical_id": r.canonical_id,
                    "record_type": r.record_type,
                    "reconciled_qty": f"{r.reconciled_qty:.2f}",
                    "reconciled_price": f"{r.reconciled_price:.2f}",
                    "currency": r.currency,
                    "fx_to_usd": f"{r.fx_to_usd:.4f}",
                    "nav_usd": f"{r.nav_usd:.2f}",
                    "authoritative_source": r.authoritative_source,
                    "source_ref": r.source_ref,
                    "secondary_ref": r.secondary_ref or "",
                }
            )


def _find_input(input_dir: Path, prefix: str, suffix: str) -> Path:
    matches = sorted(input_dir.glob(f"{prefix}*{suffix}"))
    if not matches:
        raise FileNotFoundError(f"Missing input matching {prefix}*{suffix} in {input_dir}")
    return matches[0]


def run_reconcile(args: argparse.Namespace) -> int:
    t0 = time.monotonic()
    input_dir = Path(args.input_dir)
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    sec_master_path = Path(args.security_master)
    sec_master = load_security_master(sec_master_path)

    net_mode = "none" if os.environ.get("HILLMERE_AIRGAPPED") == "1" else "local"
    print(
        f"[hillmere-recon v{__version__}] network_mode={net_mode} "
        f"cycle={args.cycle} gate={args.gate}"
    )

    records: List[SourceRecord] = []
    artifacts: List[InputArtifact] = []

    pb_recs, pb_art = parse_prime_broker_csv(
        _find_input(input_dir, "pb_positions", ".csv"), sec_master
    )
    records.extend(pb_recs)
    artifacts.append(pb_art)

    ibkr_recs, ibkr_art = parse_ibkr_flex_xml(
        _find_input(input_dir, "ibkr_flex", ".xml"), sec_master
    )
    records.extend(ibkr_recs)
    artifacts.append(ibkr_art)

    cust_recs, cust_art = parse_custodian_csv(
        _find_input(input_dir, "custodian_statement", ".csv"), sec_master
    )
    records.extend(cust_recs)
    artifacts.append(cust_art)

    admin_recs, admin_art = parse_admin_accruals_csv(
        _find_input(input_dir, "admin_accruals", ".csv")
    )
    records.extend(admin_recs)
    artifacts.append(admin_art)

    for art in artifacts:
        print(
            f"INPUT  {art.filename:<32s} sha256={art.sha256[:8]}..{art.sha256[-4:]} "
            f"rows={art.records_parsed}"
        )

    reconciled, breaks, nav_bridge = reconcile_records(records, args.cycle)
    high_breaks = [b for b in breaks if b.severity == "HIGH"]
    low_breaks = [b for b in breaks if b.severity == "LOW"]
    print(
        f"TRIAGE breaks_total={len(breaks)} | auto_resolved={len(low_breaks)} "
        f"| human_exceptions={len(high_breaks)}"
    )
    for b in high_breaks:
        print(
            f"  ESCALATE {b.break_id}  {b.instrument_id:<17s} "
            f"{b.break_type:<22s} ref={b.source_a_ref}"
        )

    drift = Decimal(args.inject_drift)
    reported_nav = nav_bridge["total_nav_usd"] + drift
    all_passed, checks, unverified_cells = run_strict_gates(
        reconciled, breaks, nav_bridge, artifacts, reported_nav
    )

    for c in checks:
        tag = "PASS" if c.passed else "FAIL"
        print(f"GATE   {c.name:<30s} {c.detail}  [{tag}]")

    elapsed = round(time.monotonic() - t0, 4)
    audit_payload = {
        "engine_version": f"hillmere-recon-v{__version__}",
        "cycle_date": args.cycle,
        "execution_boundary": {
            "network_mode": net_mode,
            "external_egress_calls": 0,
            "duration_seconds": elapsed,
        },
        "inputs": [
            {
                "source": a.source,
                "file": a.filename,
                "format": a.format,
                "records_parsed": a.records_parsed,
                "sha256": a.sha256,
            }
            for a in artifacts
        ],
        "nav_bridge_usd": {k: f"{v:.2f}" for k, v in nav_bridge.items()},
        "reported_nav_usd": f"{reported_nav:.2f}",
        "breaks_summary": {
            "total": len(breaks),
            "high_escalated": len(high_breaks),
            "low_auto_resolved": len(low_breaks),
        },
        "gates_passed": all_passed,
        "unverified_cells": unverified_cells,
        "gates": [
            {"name": c.name, "passed": c.passed, "detail": c.detail} for c in checks
        ],
    }

    audit_path = output_dir / "nav_bridge_audit.json"
    audit_path.write_text(json.dumps(audit_payload, indent=2) + "\n", encoding="utf-8")

    if not all_passed and args.gate == "strict":
        print(
            f"ABORT  strict gate failed; audit written to {audit_path} (exit=2)",
            file=sys.stderr,
        )
        return 2

    break_path = output_dir / "break_log.csv"
    pos_path = output_dir / "reconciled_positions.csv"
    _write_break_log(break_path, breaks)
    _write_positions_csv(pos_path, reconciled)

    print(f"WRITE  {break_path}")
    print(f"WRITE  {pos_path}")
    print(f"WRITE  {audit_path}")
    print(f"DONE   exit=0 elapsed={elapsed}s")
    return 0


def build_parser() -> argparse.ArgumentParser:
    root_dir = Path(__file__).resolve().parent.parent
    default_sec_master = root_dir / "config" / "security_master.csv"

    p = argparse.ArgumentParser(
        prog="recon_gate",
        description="Deterministic multi-custodian reconciliation engine with hard-fail gates.",
    )
    sub = p.add_subparsers(dest="command", required=True)
    rec = sub.add_parser("reconcile", help="Run reconciliation and verification gates")
    rec.add_argument("--input-dir", default="/data/in", help="Directory containing custodian files")
    rec.add_argument("--output-dir", default="/data/out", help="Directory for reconciled outputs")
    rec.add_argument("--cycle", required=True, help="Cycle date YYYY-MM-DD")
    rec.add_argument(
        "--security-master",
        default=str(default_sec_master),
        help="Path to static security master CSV",
    )
    rec.add_argument(
        "--gate",
        choices=["strict", "audit"],
        default="strict",
        help="Strict mode exits non-zero on any gate failure",
    )
    rec.add_argument(
        "--inject-drift",
        default="0.00",
        help="Inject synthetic USD NAV drift to verify hard-fail gate behavior",
    )
    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "reconcile":
        try:
            return run_reconcile(args)
        except Exception as exc:
            print(f"ERROR  {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    return 1
