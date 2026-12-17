from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError, as_completed
from datetime import datetime, timezone
from pathlib import Path

from ..config import BACKEND_DIR, settings
from .mutual_funds import CATEGORY_RISK, compute_nav_metrics, fetch_scheme

_LOCK = threading.Lock()
_BUILD_LOCK = threading.Lock()
_MEMORY: dict = {"result": None, "at": 0.0}
CACHE_PATH = settings.cache_root / "long_term_mutual_funds.json"
DISCLAIMER = (
    "This is an educational mutual-fund research screen based on MFAPI/AMFI NAV history, "
    "not personalised investment advice or a recommendation to buy or sell. Past performance "
    "does not guarantee future returns. Expense ratio, exit load, taxation and fund-manager "
    "history must be verified from the scheme information document and consulted with a "
    "SEBI-registered adviser before investing."
)
METHODOLOGY = (
    "Deterministic risk-adjusted ranking of direct-plan growth schemes: 3-year and 5-year NAV CAGR, "
    "Sharpe ratio, Sortino ratio, maximum drawdown and rolling 3-year consistency. Scores are "
    "normalised by available evidence; funds with insufficient NAV history are excluded. "
    "Expense ratio is not supplied by MFAPI and is not estimated."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _cagr(total_pct: float | None, years: float) -> float | None:
    if total_pct is None or years <= 0:
        return None
    try:
        if total_pct <= -100:
            return None
        return round(((1 + total_pct / 100) ** (1 / years) - 1) * 100, 2)
    except (ValueError, ZeroDivisionError):
        return None


def load_universe(path: Path | None = None) -> list[dict]:
    raw_path = path or settings.long_term_mutual_funds_path
    candidates = [
        Path(raw_path),
        BACKEND_DIR / "app" / "defaults" / "long_term_mutual_funds.json",
    ]
    path = next((candidate for candidate in candidates if candidate.exists()), None)
    if path is None:
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    output = []
    seen = set()
    for item in raw.get("funds", raw if isinstance(raw, list) else []):
        if not isinstance(item, dict):
            continue
        code = str(item.get("scheme_code") or "").strip()
        if not code or code in seen:
            continue
        seen.add(code)
        output.append({
            "scheme_code": code,
            "scheme_name": item.get("scheme_name") or code,
            "category": item.get("category") or "Other",
        })
    return output


def _tier(value: float | None, tiers: list[tuple[float, int]]) -> int | None:
    if value is None:
        return None
    for threshold, points in tiers:
        if value >= threshold:
            return points
    return 0


def score_fund(entry: dict, metrics: dict) -> dict:
    code = entry["scheme_code"]
    returns = metrics.get("returns") or {}
    cagr3 = _cagr(returns.get("3y"), 3)
    cagr5 = _cagr(returns.get("5y"), 5)
    sharpe = metrics.get("sharpe")
    sortino = metrics.get("sortino")
    drawdown = metrics.get("max_drawdown_pct")
    rolling_avg = metrics.get("rolling_3y_avg")
    rolling_min = metrics.get("rolling_3y_min")
    category = entry.get("category") or "Other"
    plan = "Direct"
    option = "Growth"

    components = []
    def add(key: str, label: str, maximum: int, points: int | None, detail: str) -> None:
        components.append({"key": key, "label": label, "max": maximum, "points": points, "detail": detail})

    add(
        "cagr_3y", "3-year NAV CAGR", 25,
        _tier(cagr3, [(18, 25), (14, 20), (10, 14), (6, 8), (-100, 2)]) if cagr3 is not None else None,
        f"{cagr3:.1f}% CAGR" if cagr3 is not None else "unavailable",
    )
    add(
        "cagr_5y", "5-year NAV CAGR", 20,
        _tier(cagr5, [(16, 20), (12, 16), (9, 11), (6, 6), (-100, 2)]) if cagr5 is not None else None,
        f"{cagr5:.1f}% CAGR" if cagr5 is not None else "unavailable",
    )
    add(
        "sharpe", "Sharpe ratio", 20,
        _tier(sharpe, [(1.2, 20), (0.8, 16), (0.5, 11), (0.2, 6), (-99, 0)]) if sharpe is not None else None,
        f"{sharpe:.2f}" if sharpe is not None else "unavailable",
    )
    add(
        "sortino", "Sortino ratio", 10,
        _tier(sortino, [(1.5, 10), (1.0, 8), (0.5, 5), (-99, 2)]) if sortino is not None else None,
        f"{sortino:.2f}" if sortino is not None else "unavailable",
    )
    add(
        "drawdown", "Maximum drawdown", 15,
        _tier(drawdown, [(-15, 15), (-25, 11), (-35, 6), (-100, 2)]) if drawdown is not None else None,
        f"{drawdown:.1f}%" if drawdown is not None else "unavailable",
    )
    consistency_points = None
    if rolling_avg is not None:
        if rolling_avg >= 10 and (rolling_min is None or rolling_min >= 0):
            consistency_points = 10
        elif rolling_avg >= 5 and (rolling_min is None or rolling_min >= -5):
            consistency_points = 7
        elif rolling_avg >= 0:
            consistency_points = 4
        else:
            consistency_points = 1
    add(
        "consistency", "Rolling 3-year consistency", 10, consistency_points,
        (
            f"avg {rolling_avg:.1f}% · min {rolling_min:.1f}%"
            if rolling_avg is not None and rolling_min is not None else
            f"avg {rolling_avg:.1f}%" if rolling_avg is not None else "unavailable"
        ),
    )
    available = [c for c in components if c["points"] is not None]
    possible = sum(c["max"] for c in available)
    earned = sum(c["points"] for c in available)
    score = round(earned / possible * 100, 1) if possible else None
    coverage = round(possible / 100 * 100, 1)
    eligible = coverage >= 60 and len(available) >= 4
    if not eligible:
        label = "Insufficient data"
    elif score is not None and score >= 65:
        label = "Top pick"
    elif score is not None and score >= 55:
        label = "Consider"
    elif score is not None and score >= 45:
        label = "Review"
    else:
        label = "Watch"
    positive = sorted([c for c in available if c["points"] > 0], key=lambda c: c["points"], reverse=True)[:3]
    rationale = [f"{c['label']}: {c['detail']}" for c in positive] or ["No positive factor identified."]
    issues = []
    if not metrics.get("data_available"):
        issues.append("NAV history unavailable from MFAPI; metrics could not be calculated.")
    if coverage < 100:
        issues.append(f"Metric coverage is {coverage:.0f}%; missing factors are left unavailable, not estimated.")
    issues.append("Expense ratio, exit load and fund-manager history are not available from MFAPI; verify the scheme information document.")
    risk_level = CATEGORY_RISK.get(category, "Moderate")
    return {
        "rank": None,
        "scheme_code": code,
        "scheme_name": metrics.get("_scheme_name") or entry["scheme_name"],
        "category": category,
        "plan_type": plan,
        "option_type": option,
        "risk_level": risk_level,
        "latest_nav": metrics.get("latest_nav"),
        "latest_nav_date": metrics.get("latest_nav_date"),
        "returns": {"1y": returns.get("1y"), "3y": returns.get("3y"), "5y": returns.get("5y"), "10y": returns.get("10y")},
        "cagr_3y": cagr3,
        "cagr_5y": cagr5,
        "volatility_pct": metrics.get("volatility_pct"),
        "sharpe": sharpe,
        "sortino": sortino,
        "max_drawdown_pct": drawdown,
        "rolling_3y_avg": rolling_avg,
        "rolling_3y_min": rolling_min,
        "history_years": metrics.get("history_years"),
        "score": score,
        "data_coverage_pct": coverage,
        "eligible": eligible,
        "research_label": label,
        "rationale": rationale,
        "issues": issues,
        "score_components": components,
        "source": "MFAPI / AMFI NAV data (https://api.mfapi.in/mf)",
    }


def _fetch_candidate(entry: dict, force: bool = False) -> dict | None:
    payload = fetch_scheme(entry["scheme_code"], force=force)
    if not payload:
        return None
    metrics = compute_nav_metrics(payload)
    metrics["_scheme_name"] = (payload.get("meta") or {}).get("scheme_name") or entry["scheme_name"]
    return score_fund(entry, metrics)


def _load_cache(force: bool) -> dict | None:
    if force:
        return None
    with _LOCK:
        if _MEMORY["result"] and time.time() - _MEMORY["at"] <= settings.long_term_mf_cache_seconds:
            return _MEMORY["result"]
    path = CACHE_PATH
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        generated = datetime.fromisoformat(data.get("generated_at", ""))
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        if (datetime.now(timezone.utc) - generated).total_seconds() <= settings.long_term_mf_cache_seconds:
            with _LOCK:
                _MEMORY.update({"result": data, "at": time.time()})
            return data
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return None


def _save_cache(result: dict) -> None:
    with _LOCK:
        _MEMORY.update({"result": result, "at": time.time()})
    try:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    except OSError:
        pass


def build_mutual_fund_screen(force: bool = False, universe: list[dict] | None = None) -> dict:
    cache_allowed = universe is None
    cached = _load_cache(force) if cache_allowed else None
    if cached is not None:
        return cached
    entries = universe if universe is not None else load_universe()
    if not entries:
        return {
            "generated_at": _now(),
            "universe_size": 0,
            "selected_total": 0,
            "funds": [],
            "methodology": METHODOLOGY,
            "data_status": {
                "verified_count": 0,
                "unavailable_count": 0,
                "notes": ["The long-term mutual-fund universe file is missing or empty."],
            },
            "disclaimer": DISCLAIMER,
        }
    candidates = []
    with _BUILD_LOCK:
        cached = _load_cache(force=False) if cache_allowed and not force else None
        if cached is not None:
            return cached
        workers = max(1, min(settings.long_term_mf_max_workers, len(entries)))
        timeout_seconds = max(10, int(settings.long_term_build_timeout_seconds))
        pool = ThreadPoolExecutor(max_workers=workers)
        futures = [pool.submit(_fetch_candidate, entry, force) for entry in entries]
        try:
            for future in as_completed(futures, timeout=timeout_seconds):
                try:
                    result = future.result()
                    if result:
                        candidates.append(result)
                except Exception:
                    continue
        except FuturesTimeoutError:
            pass
        finally:
            for future in futures:
                if not future.done():
                    future.cancel()
            pool.shutdown(wait=False, cancel_futures=True)
    eligible = [c for c in candidates if c.get("eligible") and c.get("score") is not None]
    eligible.sort(key=lambda item: (item.get("score") or 0, item.get("sharpe") or 0, item.get("cagr_5y") or 0), reverse=True)
    selected = eligible[: settings.long_term_mf_count]
    for index, fund in enumerate(selected, start=1):
        fund["rank"] = index
    unavailable = sum(1 for c in candidates if not c.get("eligible"))
    result = {
        "generated_at": _now(),
        "as_of": _now(),
        "universe_size": len(entries),
        "scored_count": len(candidates),
        "selected_total": len(selected),
        "funds": selected,
        "methodology": METHODOLOGY,
        "data_status": {
            "verified_count": len(eligible),
            "unavailable_count": unavailable + max(0, len(entries) - len(candidates)),
            "notes": [
                "Ranked by risk-adjusted long-term performance: 3Y/5Y NAV CAGR, Sharpe, Sortino, maximum drawdown and rolling 3-year consistency.",
                "Only direct-plan growth schemes with sufficient MFAPI NAV history are eligible; missing metrics are never estimated.",
                "Expense ratio, exit load, taxation and fund-manager history are not supplied by MFAPI and must be verified from the scheme information document.",
                "Past NAV performance does not guarantee future returns; this is research, not personalised investment advice.",
            ],
        },
        "disclaimer": DISCLAIMER,
    }
    if cache_allowed:
        _save_cache(result)
    return result