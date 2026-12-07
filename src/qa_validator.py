from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import json
from pathlib import Path
import statistics
from typing import Any


@dataclass
class ValidationIssue:
    severity: str  # "FAIL" or "WARNING"
    code: str
    message: str
    penalty: int = 0


@dataclass
class CandidateValidationResult:
    candidate_id: str
    status: str  # "PASS", "WARNING", or "FAIL"
    score: int
    total_price: float | int | None
    currency: str
    route_summary: str
    longhaul_stay_days: int | None
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def reason_codes(self) -> list[str]:
        return [issue.code for issue in self.issues]


def load_json(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as f:
        return json.load(f)


def _parse_iso_dt(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _format_route(legs: list[dict[str, Any]]) -> str:
    if not legs:
        return "(no legs)"
    parts = []
    for idx, leg in enumerate(legs):
        orig = str(leg.get("origin") or "?")
        dest = str(leg.get("destination") or "?")
        if idx == 0:
            parts.append(orig)
        parts.append(dest)
    return " -> ".join(parts)


def _calc_longhaul_stay_days(legs: list[dict[str, Any]]) -> int | None:
    """Calculates stay duration between Leg 2 arrival and Leg 3 departure."""
    if len(legs) < 3:
        return None
    arr_leg2 = _parse_iso_dt(legs[1].get("arrival_time"))
    dep_leg3 = _parse_iso_dt(legs[2].get("departure_time"))
    if not arr_leg2 or not dep_leg3:
        return None
    delta_seconds = (dep_leg3 - arr_leg2).total_seconds()
    return max(0, round(delta_seconds / 86400))


def _calc_price_median(candidates: list[dict[str, Any]]) -> float | None:
    prices: list[float] = []
    for c in candidates:
        price = c.get("total_price")
        if isinstance(price, (int, float)) and not isinstance(price, bool) and price > 0:
            prices.append(float(price))
    if not prices:
        return None
    return float(statistics.median(prices))


def validate_candidate(
    candidate: dict[str, Any],
    config: dict[str, Any],
    median_price: float | None = None,
) -> CandidateValidationResult:
    candidate_id = str(candidate.get("candidate_id") or "UNKNOWN")
    legs = candidate.get("legs")
    if not isinstance(legs, list):
        legs = []

    raw_price = candidate.get("total_price")
    price: float | None = None
    if isinstance(raw_price, (int, float)) and not isinstance(raw_price, bool):
        price = float(raw_price)

    currency = str(candidate.get("currency") or config.get("project_meta", {}).get("currency") or "TWD")
    route_summary = _format_route(legs)
    stay_days = _calc_longhaul_stay_days(legs)

    hard_gates = config.get("qa_hard_gates", {})
    soft_warnings = config.get("qa_soft_warnings", {})
    soft_prefs = config.get("search_criteria", {}).get("soft_preferences", {})
    expected_legs_cfg = config.get("search_criteria", {}).get("legs", [])

    issues: list[ValidationIssue] = []
    score = 100

    # --- 1. HARD GATES (Data integrity & physical/chronological validity) ---
    if hard_gates.get("require_all_four_legs", True) and len(legs) != 4:
        issues.append(
            ValidationIssue(
                severity="FAIL",
                code="ERR_INVALID_LEG_COUNT",
                message=f"Expected 4 legs, but found {len(legs)}.",
                penalty=100,
            )
        )

    min_valid_price = float(hard_gates.get("min_valid_price", 5000))
    if price is None or price < min_valid_price:
        issues.append(
            ValidationIssue(
                severity="FAIL",
                code="ERR_INVALID_PRICE",
                message=f"Price ({raw_price}) is missing or below minimum valid threshold ({min_valid_price}).",
                penalty=100,
            )
        )

    parsed_times: list[tuple[datetime | None, datetime | None]] = []
    for idx, leg in enumerate(legs):
        dep = _parse_iso_dt(leg.get("departure_time"))
        arr = _parse_iso_dt(leg.get("arrival_time"))
        parsed_times.append((dep, arr))

        if hard_gates.get("enforce_chronological_order", True):
            if dep is None or arr is None:
                if hard_gates.get("fail_on_missing_required_fields", True):
                    issues.append(
                        ValidationIssue(
                            severity="FAIL",
                            code="ERR_MISSING_TIMESTAMP",
                            message=f"Leg {idx + 1} has missing or invalid timestamp.",
                            penalty=100,
                        )
                    )
            elif arr <= dep:
                issues.append(
                    ValidationIssue(
                        severity="FAIL",
                        code="ERR_INVERTED_TIMESTAMP",
                        message=f"Leg {idx + 1} arrival ({arr.isoformat()}) is not after departure ({dep.isoformat()}).",
                        penalty=100,
                    )
                )

    if hard_gates.get("enforce_airport_continuity", True) and len(legs) >= 2:
        for idx in range(len(legs) - 1):
            prev_dest = legs[idx].get("destination")
            next_orig = legs[idx + 1].get("origin")
            if prev_dest and next_orig and prev_dest != next_orig:
                issues.append(
                    ValidationIssue(
                        severity="FAIL",
                        code="ERR_BROKEN_LEG_CHAIN",
                        message=f"Leg {idx + 1} arrives at {prev_dest}, but Leg {idx + 2} departs from {next_orig}.",
                        penalty=100,
                    )
                )

    hard_min_conn = int(hard_gates.get("hard_min_connection_minutes", 60))
    if len(parsed_times) >= 2:
        for idx in range(len(parsed_times) - 1):
            _, prev_arr = parsed_times[idx]
            next_dep, _ = parsed_times[idx + 1]
            if prev_arr and next_dep:
                gap_minutes = (next_dep - prev_arr).total_seconds() / 60.0
                if gap_minutes < 0:
                    issues.append(
                        ValidationIssue(
                            severity="FAIL",
                            code="ERR_OVERLAPPING_LEGS",
                            message=f"Leg {idx + 2} departs before Leg {idx + 1} arrives.",
                            penalty=100,
                        )
                    )
                elif gap_minutes < hard_min_conn:
                    issues.append(
                        ValidationIssue(
                            severity="FAIL",
                            code="ERR_IMPOSSIBLE_CONNECTION",
                            message=f"Gap between Leg {idx + 1} and Leg {idx + 2} is {gap_minutes:.0f}m (< {hard_min_conn}m).",
                            penalty=100,
                        )
                    )

    # Check outer-origin & home stopover roles against configured legs
    if len(legs) == 4 and len(expected_legs_cfg) == 4:
        leg1_orig = legs[0].get("origin")
        leg1_dest = legs[0].get("destination")
        leg2_orig = legs[1].get("origin")
        leg3_dest = legs[2].get("destination")
        leg4_orig = legs[3].get("origin")
        leg4_dest = legs[3].get("destination")

        allowed_outer_leg1 = expected_legs_cfg[0].get("origin", [])
        allowed_home = expected_legs_cfg[0].get("destination", ["TPE"])
        allowed_outer_leg4 = expected_legs_cfg[3].get("destination", [])

        if allowed_outer_leg1 and leg1_orig not in allowed_outer_leg1:
            issues.append(
                ValidationIssue(
                    severity="FAIL",
                    code="ERR_INVALID_OUTER_ORIGIN",
                    message=f"Leg 1 origin {leg1_orig} not in allowed outer origins {allowed_outer_leg1}.",
                    penalty=100,
                )
            )
        if leg1_dest not in allowed_home or leg2_orig not in allowed_home or leg3_dest not in allowed_home or leg4_orig not in allowed_home:
            issues.append(
                ValidationIssue(
                    severity="FAIL",
                    code="ERR_INVALID_HOME_STOPOVER",
                    message="Expected home stopover (TPE) between outer and long-haul legs.",
                    penalty=100,
                )
            )
        if allowed_outer_leg4 and leg4_dest not in allowed_outer_leg4:
            issues.append(
                ValidationIssue(
                    severity="FAIL",
                    code="ERR_INVALID_OUTER_RETURN",
                    message=f"Leg 4 destination {leg4_dest} not in allowed outer destinations {allowed_outer_leg4}.",
                    penalty=100,
                )
            )

    # --- 2. SOFT PREFERENCES & WARNINGS (Retained with score penalty) ---
    ideal_price = soft_prefs.get("ideal_price")
    target_max_price = soft_prefs.get("target_max_price")
    if price is not None and price > 0:
        if isinstance(target_max_price, (int, float)) and price > float(target_max_price):
            issues.append(
                ValidationIssue(
                    severity="WARNING",
                    code="WARN_ABOVE_TARGET_BUDGET",
                    message=f"Price {price:.0f} {currency} exceeds target_max_price ({target_max_price}).",
                    penalty=20,
                )
            )
        elif isinstance(ideal_price, (int, float)) and price > float(ideal_price):
            issues.append(
                ValidationIssue(
                    severity="WARNING",
                    code="WARN_ABOVE_IDEAL_PRICE",
                    message=f"Price {price:.0f} {currency} exceeds ideal_price ({ideal_price}).",
                    penalty=10,
                )
            )

    spike_ratio = float(soft_warnings.get("max_price_spike_ratio", 2.5))
    if price is not None and price > 0 and median_price and median_price > 0:
        if price > median_price * spike_ratio:
            issues.append(
                ValidationIssue(
                    severity="WARNING",
                    code="WARN_PRICE_OUTLIER_HIGH",
                    message=f"Price {price:.0f} is > {spike_ratio}x batch median ({median_price:.0f}).",
                    penalty=15,
                )
            )

    min_stay = soft_prefs.get("longhaul_stay_min_days")
    max_stay = soft_prefs.get("longhaul_stay_max_days")
    if stay_days is not None:
        if isinstance(min_stay, (int, float)) and stay_days < int(min_stay):
            issues.append(
                ValidationIssue(
                    severity="WARNING",
                    code="WARN_SHORT_LONGHAUL_STAY",
                    message=f"Long-haul stay is {stay_days} days (< minimum {min_stay} days).",
                    penalty=15,
                )
            )
        elif isinstance(max_stay, (int, float)) and stay_days > int(max_stay):
            issues.append(
                ValidationIssue(
                    severity="WARNING",
                    code="WARN_LONG_LONGHAUL_STAY",
                    message=f"Long-haul stay is {stay_days} days (> maximum {max_stay} days).",
                    penalty=15,
                )
            )

    allow_open_jaw = bool(soft_prefs.get("allow_outer_open_jaw", True))
    if len(legs) == 4 and not allow_open_jaw:
        if legs[0].get("origin") != legs[3].get("destination"):
            issues.append(
                ValidationIssue(
                    severity="WARNING",
                    code="WARN_OUTER_OPEN_JAW",
                    message=f"Outer airports differ ({legs[0].get('origin')} vs {legs[3].get('destination')}) while open-jaw is discouraged.",
                    penalty=10,
                )
            )

    warn_conn_min = int(soft_warnings.get("warn_connection_minutes", 150))
    max_layover_hr = float(soft_warnings.get("max_layover_hours", 36))
    if len(parsed_times) >= 2:
        for idx in range(len(parsed_times) - 1):
            _, prev_arr = parsed_times[idx]
            next_dep, _ = parsed_times[idx + 1]
            if prev_arr and next_dep:
                gap_minutes = (next_dep - prev_arr).total_seconds() / 60.0
                if 0 <= gap_minutes < warn_conn_min:
                    issues.append(
                        ValidationIssue(
                            severity="WARNING",
                            code="WARN_TIGHT_CONNECTION",
                            message=f"Connection between Leg {idx + 1} and Leg {idx + 2} is {gap_minutes:.0f}m (< {warn_conn_min}m).",
                            penalty=10,
                        )
                    )
                elif gap_minutes > max_layover_hr * 60.0:
                    issues.append(
                        ValidationIssue(
                            severity="WARNING",
                            code="WARN_LONG_LAYOVER",
                            message=f"Gap between Leg {idx + 1} and Leg {idx + 2} is {gap_minutes / 60.0:.1f}h (> {max_layover_hr}h).",
                            penalty=10,
                        )
                    )

    has_fail = any(i.severity == "FAIL" for i in issues)
    has_warn = any(i.severity == "WARNING" for i in issues)

    if has_fail:
        status = "FAIL"
        score = 0
    elif has_warn:
        status = "WARNING"
        total_penalty = sum(i.penalty for i in issues if i.severity == "WARNING")
        score = max(1, 100 - total_penalty)
    else:
        status = "PASS"
        score = 100

    return CandidateValidationResult(
        candidate_id=candidate_id,
        status=status,
        score=score,
        total_price=price,
        currency=currency,
        route_summary=route_summary,
        longhaul_stay_days=stay_days,
        issues=issues,
    )


def validate_batch(candidates: list[dict[str, Any]], config: dict[str, Any]) -> list[CandidateValidationResult]:
    median_price = _calc_price_median(candidates)
    return [validate_candidate(c, config, median_price=median_price) for c in candidates]


def format_report(results: list[CandidateValidationResult], config: dict[str, Any]) -> str:
    pass_items = [r for r in results if r.status == "PASS"]
    warn_items = [r for r in results if r.status == "WARNING"]
    fail_items = [r for r in results if r.status == "FAIL"]

    fallback_n = int(
        config.get("qa_soft_warnings", {}).get("fallback_top_n_if_zero_pass", 5)
    )

    lines: list[str] = [
        "# 4-Leg Flight QA Validation Report",
        "",
        f"- Total Candidates: {len(results)}",
        f"- PASS: {len(pass_items)} | WARNING: {len(warn_items)} | FAIL: {len(fail_items)}",
        "",
        "| Candidate ID | Status | Score | Price | Stay (d) | Route | Reason Codes |",
        "| :--- | :---: | :---: | :---: | :---: | :--- | :--- |",
    ]

    for r in results:
        price_str = f"{r.total_price:,.0f} {r.currency}" if isinstance(r.total_price, (int, float)) else "N/A"
        stay_str = str(r.longhaul_stay_days) if r.longhaul_stay_days is not None else "-"
        codes_str = ", ".join(r.reason_codes) if r.reason_codes else "NONE"
        lines.append(
            f"| {r.candidate_id} | {r.status} | {r.score} | {price_str} | {stay_str} | {r.route_summary} | {codes_str} |"
        )

    if not pass_items and warn_items:
        ranked_warns = sorted(warn_items, key=lambda x: x.score, reverse=True)[:fallback_n]
        lines.extend(
            [
                "",
                f"## Zero-PASS Fallback (Top {len(ranked_warns)} WARNING Candidates)",
                "No candidate achieved PASS; showing closest viable options with soft preference warnings:",
            ]
        )
        for item in ranked_warns:
            lines.append(f"- **{item.candidate_id}** (Score: {item.score}): {', '.join(item.reason_codes)}")

    if any(r.issues for r in results):
        lines.extend(["", "## Detailed Findings"])
        for r in results:
            if not r.issues:
                continue
            lines.append(f"### {r.candidate_id} [{r.status}]")
            for issue in r.issues:
                lines.append(f"- **[{issue.severity}] `{issue.code}`**: {issue.message}")

    return "\n".join(lines)


def main() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    config_path = repo_root / "config" / "trip_config.example.json"
    data_path = repo_root / "data" / "mock_candidates.json"

    config = load_json(config_path)
    dataset = load_json(data_path)
    candidates = dataset.get("candidates", [])

    results = validate_batch(candidates, config)
    print(format_report(results, config))


if __name__ == "__main__":
    main()
