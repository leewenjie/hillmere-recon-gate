# hillmere-recon-gate

Deterministic multi-custodian position, break, and NAV reconciliation engine with hard-fail arithmetic verification gates. Designed to run air-gapped inside a client environment (`docker run --rm --network=none`) with zero external dependencies and zero network egress.

Maintained by [Hillmere Private Limited](https://hillmerehouse.com) (Singapore, est. 2018, UEN `201806463W`).

> **Notice:** All files under `sample_data/` are synthetic anonymised examples for demonstrating deterministic parsing, break triage, and verification gates.

## Why deterministic gates

LLM wrappers and ad-hoc spreadsheet macros fail silently when a custodian changes a column order, carries a prior-close price, or reports gross vs net dividend accruals. This reference engine enforces three invariants on every run:

1. **Exact Decimal arithmetic:** Every quantity, price, FX rate, and NAV bridge line uses `decimal.Decimal`, never binary floating point.
2. **Hard-fail verification gates:** If `sum(positions) + cash + accruals != reported_nav` by even `0.01`, or if any output row lacks a verbatim `file:line` source pointer, the run exits non-zero (`exit 2`) and refuses to emit a clean sign-off.
3. **Zero-ODD air-gapped execution:** Runs on Python standard library only inside a non-root container with `--network=none` and read-only input mounts.

## Quick start (air-gapped Docker)

```bash
docker build -t hillmere/recon-gate:latest .

docker run --rm --network=none \
  -v "$(pwd)/sample_data:/data/in:ro" \
  -v "$(pwd)/out:/data/out" \
  hillmere/recon-gate:latest \
  reconcile --cycle 2026-11-30 --gate strict
```

Or locally with Python 3.10+ (zero `pip install` required):

```bash
python3 -m recon_gate reconcile \
  --input-dir sample_data \
  --output-dir out \
  --cycle 2026-11-30 \
  --gate strict
```

### Triggering the hard-fail drift gate

To inspect how the strict gate catches silent arithmetic drift instead of passing a corrupted NAV pack:

```bash
python3 -m recon_gate reconcile \
  --input-dir sample_data \
  --output-dir out \
  --cycle 2026-11-30 \
  --gate strict \
  --inject-drift 0.01
```

## Outputs written to `--output-dir`

| File | Contents |
|---|---|
| `break_log.csv` | Classified breaks (`HIGH` escalated for human ops sign-off, `LOW` auto-resolved under explicit tolerances) with verbatim `source:line` provenance |
| `nav_bridge_audit.json` | SHA-256 input hashes, reconciled constituent NAV bridge, gate verdicts, and `unverified_cells: 0` attestation |
| `reconciled_positions.csv` | Canonical ISIN-keyed position table reconciled across Prime Broker CSV, IBKR Flex XML, and Custodian CSV |

## Repository layout

```text
hillmere-recon-gate/
|-- Dockerfile
|-- RUNBOOK.md
|-- config/
|   `-- security_master.csv
|-- recon_gate/
|   |-- __init__.py
|   |-- __main__.py
|   |-- cli.py
|   |-- models.py
|   |-- parsers/
|   |   |-- prime_broker_csv.py
|   |   |-- ibkr_flex_xml.py
|   |   `-- custodian_csv.py
|   |-- engine/
|   |   `-- reconcile.py
|   `-- validators/
|       `-- strict_gate.py
|-- sample_data/
|   |-- pb_positions_20261130.csv
|   |-- ibkr_flex_20261130.xml
|   |-- custodian_statement_20261130.csv
|   `-- admin_accruals_20261130.csv
`-- tests/
    `-- test_regression.py
```

## Regression test suite

```bash
python3 -m unittest discover -s tests -v
```

## Commercial builds & zero-egress Snowflake Native Apps

Hillmere Private Limited builds custom fixed-scope deterministic reconciliation and filing extraction pipelines handed over as an air-gapped container and full Git repository owned outright by the client, alongside zero-egress enterprise software running natively inside Snowflake:

- **Clearline for Snowflake (Deterministic Financial & FX Reconciliation Native App):** https://hillmerehouse.com/snowflake/clearline/
- **OXAIDE_DATA (5-Source Singapore Corporate & KYB Dataset):** https://hillmerehouse.com/data/oxaide-sg-kyb/
- **Site & walkthroughs:** https://hillmerehouse.com/demo/
- **Direct enquiry:** enquiries@hillmerehouse.com
