"""Symbol registry and alias resolver for MT5 Live Price Stream API.

Provides a mapping of user‑friendly symbols to MT5 broker symbols and resolves custom symbols.
"""

from __future__ import annotations

from typing import Dict, List

from .models import AssetClass, SymbolInfo


class SymbolRegistry:
    """Registry for known symbols and dynamic resolution.

    The registry contains a set of default symbols with their canonical forms and asset classes.
    Custom symbols are passed through with minimal validation – they are assumed to exist in MT5.
    """

    # Default static mapping; keys are canonical symbols.
    _default_symbols: Dict[str, SymbolInfo] = {
        "EURUSD": SymbolInfo(
            symbol="EURUSD",
            canonical_symbol="EURUSD",
            asset_class=AssetClass.forex,
            description="Euro / US Dollar",
            digits=5,
        ),
        "GBPUSD": SymbolInfo(
            symbol="GBPUSD",
            canonical_symbol="GBPUSD",
            asset_class=AssetClass.forex,
            description="British Pound / US Dollar",
            digits=5,
        ),
        "USDJPY": SymbolInfo(
            symbol="USDJPY",
            canonical_symbol="USDJPY",
            asset_class=AssetClass.forex,
            description="US Dollar / Japanese Yen",
            digits=3,
        ),
        "USDCHF": SymbolInfo(
            symbol="USDCHF",
            canonical_symbol="USDCHF",
            asset_class=AssetClass.forex,
            description="US Dollar / Swiss Franc",
            digits=5,
        ),
        "USDCAD": SymbolInfo(
            symbol="USDCAD",
            canonical_symbol="USDCAD",
            asset_class=AssetClass.forex,
            description="US Dollar / Canadian Dollar",
            digits=5,
        ),
        "AUDUSD": SymbolInfo(
            symbol="AUDUSD",
            canonical_symbol="AUDUSD",
            asset_class=AssetClass.forex,
            description="Australian Dollar / US Dollar",
            digits=5,
        ),
        "NZDUSD": SymbolInfo(
            symbol="NZDUSD",
            canonical_symbol="NZDUSD",
            asset_class=AssetClass.forex,
            description="New Zealand Dollar / US Dollar",
            digits=5,
        ),
        "XAUUSD": SymbolInfo(
            symbol="XAUUSD",
            canonical_symbol="XAUUSD",
            asset_class=AssetClass.metal,
            description="Gold",
            digits=3,
        ),
        "WTI": SymbolInfo(
            symbol="WTI",
            canonical_symbol="WTI",
            asset_class=AssetClass.energy,
            description="WTI Crude Oil",
            digits=2,
        ),
        "BRENT": SymbolInfo(
            symbol="BRENT",
            canonical_symbol="BRENT",
            asset_class=AssetClass.energy,
            description="Brent Crude Oil",
            digits=2,
        ),
    }

    # Alias table mapping normalized aliases to canonical symbols.
    _aliases: Dict[str, str] = {
        "GOLD": "XAUUSD",
        "USOIL": "WTI",
        "CL": "WTI",
        "XTIUSD": "WTI",
        "WTIUSD": "WTI",
        "USOUSD": "WTI",
        "UKOIL": "BRENT",
        "BRN": "BRENT",
        "XBRUSD": "BRENT",
        "BRENTUSD": "BRENT",
    }

    @classmethod
    def list_defaults(cls) -> List[SymbolInfo]:
        """Return a list of the built‑in SymbolInfo objects."""
        return list(cls._default_symbols.values())

    @classmethod
    def resolve(cls, user_input: str) -> SymbolInfo:
        """Resolve a user‑provided symbol string to a :class:`SymbolInfo`.

        Normalises case, strips whitespace, removes common separators (``/``, ``_``, ``-``),
        checks aliases and known defaults, handles broker suffixes (e.g. ``EURUSD.pro``),
        and falls back to a pass-through ``custom`` SymbolInfo for unknown symbols.
        """
        raw = user_input.strip().upper()
        normalized = raw.replace("/", "").replace("_", "").replace("-", "")

        # Direct canonical or alias match
        canonical = cls._aliases.get(normalized, normalized)
        if canonical in cls._default_symbols:
            return cls._default_symbols[canonical]

        # Broker suffix handling – MT5 often appends a suffix after a dot, e.g. "EURUSD.pro".
        if "." in raw:
            base = raw.split(".", 1)[0].replace("/", "").replace("_", "").replace("-", "")
            base_canonical = cls._aliases.get(base, base)
            if base_canonical in cls._default_symbols:
                default = cls._default_symbols[base_canonical]
                return SymbolInfo(
                    symbol=raw,
                    canonical_symbol=base_canonical,
                    asset_class=default.asset_class,
                    description=default.description,
                    digits=default.digits,
                )

        # Unknown – construct minimal custom SymbolInfo.
        return SymbolInfo(
            symbol=raw,
            canonical_symbol=raw,
            asset_class=AssetClass.custom,
            description="Custom symbol supplied by client.",
            digits=5,
        )
