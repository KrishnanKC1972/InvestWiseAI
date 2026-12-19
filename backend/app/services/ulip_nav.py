"""ULIP NAV retrieval with strict fund-code matching.

An optional JSON feed is configured through ``ULIP_NAV_DATA_URL``. The feed may
be a list of fund records, a wrapper object containing a list under a common key,
or a mapping of fund code to NAV/date. Matching requires an exact fund code,
SFIN/scheme identifier, or (only when no identifier is recorded) an exact
normalised fund name. A similarly named mutual-fund scheme is never used.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from urllib.parse import urlparse

import httpx

from ..config import settings
from .finance_math import parse_date

# Published ICICI Prudential Life pension SFINs for the sample funds. These are
# identifiers only; NAVs are never inferred from this mapping.
KNOWN_ICICI_PENSION_FUNDS = {
    "091": {
        "fund_name": "Pension Multi Cap Growth Fund",
        "sfins": ["ULIF 091 11/01/10 PMCapGro 105"],
        "aliases": ["091/PMCapGro", "PMCapGro"],
    },
    "092": {
        "fund_name": "Pension Opportunities Fund",
        "sfins": ["ULIF 092 11/01/10 POpport 105"],
        "aliases": ["092/POpport", "POpport"],
    },
    "093": {
        "fund_name": "Pension Bluechip Fund",
        "sfins": ["ULIF 093 11/01/10 PBluChip 105"],
        "aliases": ["093/PBluChip", "PBluChip"],
    },
    "094": {
        "fund_name": "Pension Multi Cap Balanced Fund",
        "sfins": ["ULIF 094 11/01/10 PMCapBal 105"],
        "aliases": ["094/PMCapBal", "PMCapBal"],
    },
    "095": {
        "fund_name": "Pension Income Fund",
        "sfins": ["ULIF 095 11/01/10 PIncome 105"],
        "aliases": ["095/PIncome", "PIncome"],
    },
    "096": {
        "fund_name": "Pension Money Market Fund",
        "sfins": ["ULIF 096 11/01/10 PMoneyMkt 105"],
        "aliases": ["096/PMoneyMkt", "PMoneyMkt"],
    },
}

_RECORD_LIST_KEYS = ("funds", "data", "records", "results", "schemes", "items", "navs")
_CODE_KEYS = ("fund_code", "fundCode", "scheme_code", "schemeCode", "sfin", "sfn", "isin", "code", "id")
_NAME_KEYS = ("fund_name", "fundName", "scheme_name", "schemeName", "name", "scheme")
_NAV_KEYS = ("nav", "NAV", "nav_value", "navValue", "value", "current_nav", "currentNav")
_DATE_KEYS = ("nav_date", "navDate", "date", "as_of", "asOf", "last_updated", "lastUpdated")
_SOURCE_KEYS = ("source", "provider", "data_source", "dataSource")


def _now_iso() -> str:
    return datetime.utcnow().isoformat()


def _normalise_identifier(value) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def _normalise_name(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _to_float(value) -> float | None:
    if value in (None, ""):
        return None
    try:
        parsed = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _normalise_date(value) -> str | None:
    if value in (None, ""):
        return None
    parsed = parse_date(value)
    if parsed:
        return parsed.isoformat()
    text = str(value).strip()
    return text[:10] if re.match(r"^\d{4}-\d{2}-\d{2}", text) else None


def _first(record: dict, keys: tuple[str, ...]):
    for key in keys:
        if key in record and record.get(key) not in (None, ""):
            return record.get(key)
    return None


def _record_from_dict(record: dict, default_source: str) -> dict | None:
    nav = _to_float(_first(record, _NAV_KEYS))
    if nav is None:
        return None
    identifiers = set()
    raw_code = _first(record, ("fund_code", "fundCode", "scheme_code", "schemeCode", "code", "id"))
    raw_sfin = _first(record, ("sfin", "sfn", "scheme_identifier", "schemeIdentifier", "isin"))
    for raw in (raw_code, raw_sfin):
        normalized = _normalise_identifier(raw)
        if normalized:
            identifiers.add(normalized)
    if isinstance(record.get("identifiers"), list):
        for raw in record.get("identifiers"):
            normalized = _normalise_identifier(raw)
            if normalized:
                identifiers.add(normalized)
    name = str(_first(record, _NAME_KEYS) or "").strip()
    nav_date = _normalise_date(_first(record, _DATE_KEYS))
    source = str(_first(record, _SOURCE_KEYS) or default_source).strip()
    if not identifiers and not name:
        return None
    return {
        "identifiers": identifiers,
        "name": name,
        "normalised_name": _normalise_name(name),
        "nav": round(nav, 6),
        "nav_date": nav_date,
        "source": source,
    }


def _parse_feed(payload, default_source: str) -> list[dict]:
    records: list[dict] = []
    if isinstance(payload, list):
        for item in payload:
            if isinstance(item, dict):
                parsed = _record_from_dict(item, default_source)
                if parsed:
                    records.append(parsed)
        return records
    if not isinstance(payload, dict):
        return records
    for key in _RECORD_LIST_KEYS:
        if isinstance(payload.get(key), list):
            return _parse_feed(payload[key], default_source)
    # Mapping form: {"091": {"nav": 55.10, "date": "..."}} or {"091": 55.10}.
    for key, value in payload.items():
        if isinstance(value, dict):
            expanded = dict(value)
            expanded.setdefault("fund_code", key)
            parsed = _record_from_dict(expanded, default_source)
        elif isinstance(value, (int, float, str)):
            parsed = {
                "identifiers": {_normalise_identifier(key)} if _normalise_identifier(key) else set(),
                "name": "",
                "normalised_name": "",
                "nav": round(_to_float(value) or 0.0, 6),
                "nav_date": None,
                "source": default_source,
            } if _to_float(value) else None
        else:
            parsed = None
        if parsed:
            records.append(parsed)
    return records


def _candidate_identifiers(fund_code: str | None, scheme_identifier: str | None) -> set[str]:
    candidates: set[str] = set()
    for raw in (fund_code, scheme_identifier):
        normalized = _normalise_identifier(raw)
        if not normalized:
            continue
        candidates.add(normalized)
        # If a user stores only the numeric code (e.g. 091), allow matching the
        # published SFIN alias for that exact code.
        if normalized in KNOWN_ICICI_PENSION_FUNDS:
            known = KNOWN_ICICI_PENSION_FUNDS[normalized]
            for alias in [*known.get("sfins", []), *known.get("aliases", [])]:
                alias_norm = _normalise_identifier(alias)
                if alias_norm:
                    candidates.add(alias_norm)
    # A combined display identifier such as "091 / PMCapGro" contributes its parts.
    for raw in (fund_code, scheme_identifier):
        text = str(raw or "")
        if "/" in text:
            for part in text.split("/"):
                normalized = _normalise_identifier(part)
                if normalized:
                    candidates.add(normalized)
    return candidates


def _match_record(
    records: list[dict],
    fund_code: str | None,
    scheme_identifier: str | None,
    fund_name: str | None,
) -> tuple[dict | None, str | None]:
    candidates = _candidate_identifiers(fund_code, scheme_identifier)
    if candidates:
        for record in records:
            matched = candidates.intersection(record.get("identifiers") or set())
            if matched:
                return record, f"exact_identifier:{sorted(matched)[0]}"
        return None, None
    # Name matching is only used when no identifier was supplied at all; even then
    # it requires an exact normalised full-name match.
    normalised_name = _normalise_name(fund_name)
    if not normalised_name:
        return None, None
    matches = [record for record in records if record.get("normalised_name") == normalised_name]
    if len(matches) == 1:
        return matches[0], "exact_name"
    return None, None


def provider_info() -> dict:
    url = settings.ulip_nav_data_url
    configured = bool(url)
    host = urlparse(url).netloc if configured else None
    return {
        "configured": configured,
        "source": host,
        "note": (
            f"Automatic NAV feed configured ({host}). Matching uses exact fund code/SFIN only."
            if configured else
            "Automatic ULIP NAV feed is not configured (set ULIP_NAV_DATA_URL). Enter NAVs manually "
            "or refresh after configuring an exact-match feed; unverified NAVs remain flagged."
        ),
    }


def fetch_latest_nav(
    fund_code: str | None,
    scheme_identifier: str | None,
    fund_name: str | None,
) -> dict:
    """Return the latest exact-match NAV for one ULIP fund.

    The return value always includes ``status`` and ``verification_required``.
    On any failure or ambiguity the caller must leave the stored NAV unchanged.
    """
    provider = provider_info()
    if not provider["configured"]:
        return {
            "status": "not_configured",
            "nav": None,
            "nav_date": None,
            "data_source": "manual_provider_not_configured",
            "matched_by": None,
            "verification_required": True,
            "message": provider["note"],
        }
    headers = {"Accept": "application/json"}
    if settings.ulip_nav_data_token:
        headers["Authorization"] = f"Bearer {settings.ulip_nav_data_token}"
    host = provider["source"] or "configured feed"
    try:
        response = httpx.get(
            settings.ulip_nav_data_url,
            headers=headers,
            timeout=settings.ulip_nav_timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:  # network, JSON or HTTP failure
        return {
            "status": "provider_unavailable",
            "nav": None,
            "nav_date": None,
            "data_source": host,
            "matched_by": None,
            "verification_required": True,
            "message": f"Could not read NAV feed: {type(exc).__name__}. NAV left unchanged; verify manually.",
        }
    records = _parse_feed(payload, host)
    if not records:
        return {
            "status": "not_found",
            "nav": None,
            "nav_date": None,
            "data_source": host,
            "matched_by": None,
            "verification_required": True,
            "message": "NAV feed contained no valid records. NAV left unchanged; verify manually.",
        }
    match, basis = _match_record(records, fund_code, scheme_identifier, fund_name)
    if not match:
        has_identifier = bool(_candidate_identifiers(fund_code, scheme_identifier))
        detail = "fund code/SFIN" if has_identifier else "exact fund name"
        return {
            "status": "not_found",
            "nav": None,
            "nav_date": None,
            "data_source": host,
            "matched_by": None,
            "verification_required": True,
            "message": (
                f"No exact {detail} match in the NAV feed. Similar mutual-fund NAVs are never "
                "substituted; NAV left unchanged and flagged for manual verification."
            ),
        }
    return {
        "status": "verified",
        "nav": match["nav"],
        "nav_date": match["nav_date"] or date.today().isoformat(),
        "data_source": match["source"] or host,
        "matched_by": basis,
        "verification_required": False,
        "message": f"Exact NAV match applied ({basis}) from {match['source'] or host}.",
    }
