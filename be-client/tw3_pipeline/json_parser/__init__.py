"""
Module de parsing des fichiers JSON exportés par le mod Lua.

Sous-modules:
- autodesc_parser: Parser pour le format JSON auto-descriptif
"""

from .autodesc_parser import (
    AutoDescParser,
    AutoDescParserError,
    ParsedJSON,
    ParsedMeta,
    ParsedContext,
    parse_json_file,
    is_autodesc_json,
)

__all__ = [
    "AutoDescParser",
    "AutoDescParserError",
    "ParsedJSON",
    "ParsedMeta",
    "ParsedContext",
    "parse_json_file",
    "is_autodesc_json",
]
