# RUNBOOK: Air-Gapped Daily Reconciliation Run

Operational runbook for internal IT and Investment Operations teams running `hillmere-recon-gate` inside a client environment.

## 1. Security and network boundary

- No inbound or outbound network access is required (`docker run --network=none`).
- Input directory is mounted read-only (`:ro`).
- Container runs as unprivileged user `recon` (UID 10001).
- No third-party runtime packages are installed; Python 3.12 standard library only.

## 2. Daily pre-open procedure

1. Drop daily custodian files into `./inputs/<YYYY-MM-DD>/`:
   - `pb_positions_<YYYYMMDD>.csv`
   - `ibkr_flex_<YYYYMMDD>.xml`
   - `custodian_statement_<YYYYMMDD>.csv`
   - `admin_accruals_<YYYYMMDD>.csv`
2. Run the air-gapped container:
   ```bash
   docker run --rm --network=none \
     -v "$(pwd)/inputs/2026-11-30:/data/in:ro" \
     -v "$(pwd)/outputs/2026-11-30:/data/out" \
     hillmere/recon-gate:latest \
     reconcile --cycle 2026-11-30 --gate strict
   ```
3. Inspect exit code:
   - `0`: All deterministic gates passed (`nav_bridge_delta == 0.00`, `unverified_cells == 0`). Review `HIGH` rows in `break_log.csv` before NAV sign-off.
   - `2`: Strict gate failure (arithmetic drift, missing source provenance, or schema mismatch). Do **not** publish NAV; inspect `nav_bridge_audit.json` under `gates`.
   - `1`: Missing input files or malformed syntax.

## 3. Verifying the regression suite after rule edits

Before promoting any edit to `config/security_master.csv` or tolerance thresholds:

```bash
docker run --rm --network=none --entrypoint python3 \
  hillmere/recon-gate:latest -m unittest discover -s /app/tests -v
```
