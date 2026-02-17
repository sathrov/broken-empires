"""
Parser pour les fichiers JSON auto-descriptifs du mod Lua.

Format attendu :
{
  "_meta": {
    "table": "nom_table",
    "primary_key": ["col1", ...],
    "columns": {"col1": "TYPE SQL", ...},
    "row_count": 42,
    "type": "metadata",  // optionnel, pour campaign_info
    "nested": {          // optionnel, pour tables avec enfants
      "children_key": {
        "table": "child_table",
        "foreign_key": "parent_pk",
        "columns": {"col1": "TYPE SQL", ...}
      }
    }
  },
  "_context": {
    "turn": 15,
    "campaign_type": "main_warhammer",
    "generated_at": "2026-01-15T10:30:00Z"
  },
  "data": [...]  // array pour tables, objet pour nested/metadata
}
"""

import json
from pathlib import Path
from dataclasses import dataclass, field
from typing import Any


@dataclass
class ParsedNestedMeta:
    """Métadonnées pour une table enfant (nested)."""
    table: str
    foreign_key: str
    columns: dict[str, str]  # {nom: "TYPE SQL"}


@dataclass
class ParsedMeta:
    """Métadonnées du schéma SQL."""
    table: str
    columns: dict[str, str]  # {nom: "TYPE SQL"}
    primary_key: list[str] = field(default_factory=list)
    row_count: int | None = None
    is_metadata: bool = False  # True si type="metadata"
    nested: dict[str, ParsedNestedMeta] | None = None  # Tables enfants


@dataclass
class ParsedContext:
    """Contexte du snapshot."""
    turn: int
    campaign_type: str
    generated_at: str | None = None


@dataclass
class ParsedJSON:
    """Résultat du parsing d'un fichier JSON auto-descriptif."""
    meta: ParsedMeta
    context: ParsedContext
    data: list[dict] | dict  # array pour tables, dict pour nested/metadata
    source_file: Path | None = None

    @property
    def is_metadata_file(self) -> bool:
        """True si c'est un fichier de métadonnées (campaign_info)."""
        return self.meta.is_metadata

    @property
    def has_nested(self) -> bool:
        """True si le fichier contient des tables imbriquées."""
        return self.meta.nested is not None

    @property
    def row_count(self) -> int:
        """Nombre de lignes dans data (0 si metadata/nested)."""
        if isinstance(self.data, list):
            return len(self.data)
        return 0


class AutoDescParserError(Exception):
    """Erreur de parsing JSON auto-descriptif."""
    pass


class AutoDescParser:
    """Parser pour fichiers JSON auto-descriptifs."""

    def parse_file(self, file_path: Path) -> ParsedJSON:
        """
        Parse un fichier JSON auto-descriptif.

        Args:
            file_path: Chemin vers le fichier JSON

        Returns:
            ParsedJSON avec meta, context et data validés

        Raises:
            AutoDescParserError: Si le fichier est invalide
        """
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                raw_data = json.load(f)
        except json.JSONDecodeError as e:
            raise AutoDescParserError(f"JSON invalide: {e}")
        except IOError as e:
            raise AutoDescParserError(f"Erreur lecture fichier: {e}")

        result = self.parse_dict(raw_data)
        result.source_file = file_path
        return result

    def parse_dict(self, raw_data: dict) -> ParsedJSON:
        """
        Parse un dictionnaire JSON auto-descriptif.

        Args:
            raw_data: Dictionnaire déjà chargé depuis JSON

        Returns:
            ParsedJSON validé

        Raises:
            AutoDescParserError: Si la structure est invalide
        """
        # Valider structure de base
        if not isinstance(raw_data, dict):
            raise AutoDescParserError("Le JSON doit être un objet")

        if "_meta" not in raw_data:
            raise AutoDescParserError("Section _meta manquante")
        if "_context" not in raw_data:
            raise AutoDescParserError("Section _context manquante")
        if "data" not in raw_data:
            raise AutoDescParserError("Section data manquante")

        # Parser chaque section
        meta = self._parse_meta(raw_data["_meta"])
        context = self._parse_context(raw_data["_context"])
        data = raw_data["data"]

        # Valider data selon le type
        if meta.is_metadata:
            if not isinstance(data, dict):
                raise AutoDescParserError(
                    "data doit être un objet pour les fichiers metadata"
                )
        elif meta.nested:
            # Format nested: data est un objet unique avec arrays imbriqués
            if not isinstance(data, dict):
                raise AutoDescParserError(
                    "data doit être un objet pour les fichiers avec nested"
                )
            # Valider que les clés nested existent dans data
            for nested_key in meta.nested:
                if nested_key not in data:
                    raise AutoDescParserError(
                        f"data.{nested_key} manquant (déclaré dans _meta.nested)"
                    )
                if not isinstance(data[nested_key], list):
                    raise AutoDescParserError(
                        f"data.{nested_key} doit être un array"
                    )
        else:
            if not isinstance(data, list):
                raise AutoDescParserError(
                    "data doit être un array pour les fichiers standards"
                )
            # Valider row_count si présent
            if meta.row_count is not None:
                actual_count = len(data)
                if actual_count != meta.row_count:
                    raise AutoDescParserError(
                        f"row_count ({meta.row_count}) != len(data) ({actual_count})"
                    )

        return ParsedJSON(meta=meta, context=context, data=data)

    def _parse_meta(self, raw_meta: dict) -> ParsedMeta:
        """Parse la section _meta."""
        if not isinstance(raw_meta, dict):
            raise AutoDescParserError("_meta doit être un objet")

        # table est obligatoire
        table = raw_meta.get("table")
        if not table or not isinstance(table, str):
            raise AutoDescParserError("_meta.table manquant ou invalide")

        # Détecter si c'est un fichier metadata
        is_metadata = raw_meta.get("type") == "metadata"

        # columns : obligatoire pour les tables, optionnel pour metadata
        columns = raw_meta.get("columns", {})
        if not is_metadata and not columns:
            raise AutoDescParserError("_meta.columns manquant pour une table")
        if not isinstance(columns, dict):
            raise AutoDescParserError("_meta.columns doit être un objet")

        # primary_key : optionnel, doit être une liste
        primary_key = raw_meta.get("primary_key", [])
        if not isinstance(primary_key, list):
            raise AutoDescParserError("_meta.primary_key doit être un array")

        # row_count : optionnel
        row_count = raw_meta.get("row_count")
        if row_count is not None and not isinstance(row_count, int):
            raise AutoDescParserError("_meta.row_count doit être un entier")

        # nested : optionnel, pour tables avec enfants
        nested = self._parse_nested(raw_meta.get("nested"))

        return ParsedMeta(
            table=table,
            columns=columns,
            primary_key=primary_key,
            row_count=row_count,
            is_metadata=is_metadata,
            nested=nested,
        )

    def _parse_nested(self, raw_nested: dict | None) -> dict[str, ParsedNestedMeta] | None:
        """Parse la section _meta.nested."""
        if raw_nested is None:
            return None

        if not isinstance(raw_nested, dict):
            raise AutoDescParserError("_meta.nested doit être un objet")

        result = {}
        for key, nested_def in raw_nested.items():
            if not isinstance(nested_def, dict):
                raise AutoDescParserError(f"_meta.nested.{key} doit être un objet")

            # table est obligatoire
            nested_table = nested_def.get("table")
            if not nested_table or not isinstance(nested_table, str):
                raise AutoDescParserError(f"_meta.nested.{key}.table manquant ou invalide")

            # foreign_key est obligatoire
            foreign_key = nested_def.get("foreign_key")
            if not foreign_key or not isinstance(foreign_key, str):
                raise AutoDescParserError(f"_meta.nested.{key}.foreign_key manquant ou invalide")

            # columns est obligatoire
            nested_columns = nested_def.get("columns")
            if not nested_columns or not isinstance(nested_columns, dict):
                raise AutoDescParserError(f"_meta.nested.{key}.columns manquant ou invalide")

            result[key] = ParsedNestedMeta(
                table=nested_table,
                foreign_key=foreign_key,
                columns=nested_columns,
            )

        return result if result else None

    def _parse_context(self, raw_context: dict) -> ParsedContext:
        """Parse la section _context."""
        if not isinstance(raw_context, dict):
            raise AutoDescParserError("_context doit être un objet")

        # turn est obligatoire
        turn = raw_context.get("turn")
        if turn is None:
            raise AutoDescParserError("_context.turn manquant")
        if not isinstance(turn, int):
            raise AutoDescParserError("_context.turn doit être un entier")

        # campaign_type (ou campaign_key pour rétrocompatibilité JSON)
        campaign_type = raw_context.get("campaign_type") or raw_context.get("campaign_key")
        if not campaign_type:
            raise AutoDescParserError("_context.campaign_type manquant")
        if not isinstance(campaign_type, str):
            raise AutoDescParserError(
                f"_context.campaign_type doit être une chaîne (reçu: {type(campaign_type).__name__})"
            )

        # generated_at est optionnel
        generated_at = raw_context.get("generated_at")

        return ParsedContext(
            turn=turn,
            campaign_type=campaign_type,
            generated_at=generated_at,
        )


def parse_json_file(file_path: Path) -> ParsedJSON:
    """
    Fonction utilitaire pour parser un fichier JSON auto-descriptif.

    Args:
        file_path: Chemin vers le fichier JSON

    Returns:
        ParsedJSON validé
    """
    parser = AutoDescParser()
    return parser.parse_file(file_path)


def is_autodesc_json(file_path: Path) -> bool:
    """
    Vérifie si un fichier est un JSON auto-descriptif valide.

    Args:
        file_path: Chemin vers le fichier JSON

    Returns:
        True si le fichier contient _meta et _context
    """
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return (
            isinstance(data, dict)
            and "_meta" in data
            and "_context" in data
            and "data" in data
        )
    except (json.JSONDecodeError, IOError):
        return False
