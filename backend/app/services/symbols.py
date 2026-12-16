"""Indian-market symbol resolution and corporate-action aliases.

A portfolio can contain an old ticker after a rename or demerger. Rather than
silently substituting synthetic data (which previously produced a misleading
"Hold" for the delisted TATAMOTORS symbol), we return an explicit resolution
status. A single replacement is auto-resolved; multiple successors (a demerger)
require the investor to update the holding.
"""

from __future__ import annotations

ZERODHA_SEGMENT_SUFFIXES = ("-T", "-BE", "-BZ")

SYMBOL_ALIASES: dict[str, dict] = {
    "TATAMOTORS": {
        "status": "demerged",
        "successors": ["TMPV", "TMCV"],
        "note": (
            "Tata Motors demerged into Tata Motors Passenger Vehicles (TMPV) and Tata Motors "
            "Commercial Vehicles (TMCV). The old TATAMOTORS symbol no longer trades. Update the "
            "holding to the successor symbols and the quantities you received; the system will "
            "not invent a price or a recommendation for the old symbol."
        ),
    },
    "TATAMOTORS-T": {
        "status": "demerged",
        "successors": ["TMPV", "TMCV"],
        "note": "TATAMOTORS-T is the transitional ticker for the demerged Tata Motors entities.",
    },
}


def normalise_symbol(symbol: str) -> str:
    """Strip Yahoo and Zerodha segment suffixes from a user-entered symbol."""
    cleaned = (symbol or "").strip().upper()
    if cleaned.endswith(".NS") or cleaned.endswith(".BO"):
        cleaned = cleaned[:-3]
    for suffix in ZERODHA_SEGMENT_SUFFIXES:
        if cleaned.endswith(suffix) and len(cleaned) > len(suffix):
            cleaned = cleaned[: -len(suffix)]
            break
    return cleaned


def resolve_symbol(symbol: str, exchange: str = "NSE") -> dict:
    """Return the canonical symbol plus any corporate-action resolution status."""
    canonical = normalise_symbol(symbol)
    alias = SYMBOL_ALIASES.get(canonical)
    if alias:
        replacement = alias.get("replacement")
        return {
            "input": symbol,
            "symbol": replacement or canonical,
            "exchange": (exchange or "NSE").upper(),
            "status": alias.get("status", "renamed"),
            "successors": list(alias.get("successors") or []),
            "note": alias.get("note"),
            "is_resolved": bool(replacement),
        }
    return {
        "input": symbol,
        "symbol": canonical,
        "exchange": (exchange or "NSE").upper(),
        "status": "ok",
        "successors": [],
        "note": None,
        "is_resolved": True,
    }
