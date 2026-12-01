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
        checks aliases and known defaults, handles broker suffixes (e.g. ``EURUSD.pro`` or
        ``EURUSDm``), and falls back to a pass-through ``custom`` SymbolInfo for unknown symbols.
        """
        raw = user_input.strip().upper()
        normalized = cls._normalize(raw)

        # Direct canonical or alias match
        canonical = cls._aliases.get(normalized, normalized)
        if canonical in cls._default_symbols:
            return cls._default_symbols[canonical]

        # Match any suffix after a known symbol or alias, including glued suffixes such as "m".
        known_names = sorted(
            (*cls._default_symbols.keys(), *cls._aliases.keys()),
            key=len,
            reverse=True,
        )
        for known_name in known_names:
            if normalized.startswith(known_name) and normalized != known_name:
                base_canonical = cls._aliases.get(known_name, known_name)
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

    @staticmethod
    def _normalize(symbol: str) -> str:
        return symbol.replace("/", "").replace("_", "").replace("-", "").replace(".", "")

    @classmethod
    def matches_broker_symbol(cls, requested_symbol: str, broker_symbol: str) -> bool:
        """Check whether an available MT5 name represents the requested symbol."""
        requested = requested_symbol.strip().upper()
        broker = broker_symbol.strip().upper()
        requested_info = cls.resolve(requested)
        broker_info = cls.resolve(broker)
        if requested_info.canonical_symbol == broker_info.canonical_symbol:
            return True

        # Unknown assets can still use broker suffixes; only match against actual MT5 names.
        if requested_info.asset_class == AssetClass.custom:
            requested_normalized = cls._normalize(requested)
            broker_normalized = cls._normalize(broker)
            return (
                len(requested_normalized) >= 3
                and len(broker_normalized) > len(requested_normalized)
                and broker_normalized.startswith(requested_normalized)
            )
        return False
