from dataclasses import dataclass
from decimal import Decimal
from typing import Dict, List, Tuple

from recon_gate.models import BreakItem, InputArtifact, ReconciledLine


@dataclass(frozen=True)
class GateCheck:
    name: str
    passed: bool
    detail: str


def run_strict_gates(
    reconciled: List[ReconciledLine],
    breaks: List[BreakItem],
    nav_bridge: Dict[str, Decimal],
    artifacts: List[InputArtifact],
    reported_nav_usd: Decimal,
) -> Tuple[bool, List[GateCheck], int]:
    """Run hard-fail deterministic verification gates.

    Any failed check causes a strict run to exit non-zero instead of emitting
    an unverified or silently drifted NAV package.
    """
    checks: List[GateCheck] = []

    # Gate 1: Exact arithmetic NAV bridge tie-out (zero drift allowed)
    recomputed_sum = sum((r.nav_usd for r in reconciled), Decimal("0.00"))
    bridge_sum = (
        nav_bridge["positions_usd"]
        + nav_bridge["cash_usd"]
        + nav_bridge["accruals_usd"]
    )
    delta_reported = recomputed_sum - reported_nav_usd
    delta_bridge = recomputed_sum - bridge_sum
    arith_ok = (delta_reported == Decimal("0.00")) and (delta_bridge == Decimal("0.00"))
    checks.append(
        GateCheck(
            name="nav_bridge_arithmetic",
            passed=arith_ok,
            detail=(
                f"constituent_sum={recomputed_sum:.2f} "
                f"reported_nav={reported_nav_usd:.2f} "
                f"delta={delta_reported:.2f}"
            ),
        )
    )

    # Gate 2: Every reconciled line and every break must cite a verbatim file:line pointer
    unverified_cells = 0
    for line in reconciled:
        if not line.source_ref or ":L" not in line.source_ref:
            unverified_cells += 1
    for brk in breaks:
        if not brk.source_a_ref or ":L" not in brk.source_a_ref:
            unverified_cells += 1
    citation_ok = unverified_cells == 0 and len(reconciled) > 0
    total_checked = len(reconciled) + len(breaks)
    coverage_pct = (
        Decimal("100.0")
        if total_checked > 0 and unverified_cells == 0
        else Decimal("0.0")
    )
    checks.append(
        GateCheck(
            name="source_line_citation_coverage",
            passed=citation_ok,
            detail=f"coverage={coverage_pct}% unverified_cells={unverified_cells}",
        )
    )

    # Gate 3: Every input artifact carries a 64-char SHA-256 hash
    hashes_ok = len(artifacts) > 0 and all(len(a.sha256) == 64 for a in artifacts)
    checks.append(
        GateCheck(
            name="input_sha256_lineage",
            passed=hashes_ok,
            detail=f"artifacts_hashed={len(artifacts)}",
        )
    )

    all_passed = all(c.passed for c in checks)
    return all_passed, checks, unverified_cells
