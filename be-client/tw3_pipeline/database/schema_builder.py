"""
Constructeur de schéma dynamique pour SQLite.

Permet de:
- Analyser la structure des données JSON
- Créer automatiquement les tables correspondantes
- Ajouter de nouvelles colonnes si le format évolue
"""

import sqlite3
from typing import Any
from dataclasses import dataclass


@dataclass
class ColumnDefinition:
    """Définition d'une colonne SQL."""
    name: str
    sql_type: str
    is_nullable: bool = True
    default_value: Any = None


class SchemaBuilder:
    """Constructeur de schéma dynamique."""

    # Mapping Python -> SQLite
    TYPE_MAPPING = {
        str: "TEXT",
        int: "INTEGER",
        float: "REAL",
        bool: "INTEGER",  # SQLite n'a pas de type booléen
        type(None): "TEXT",
        list: "TEXT",  # Sérialisé en JSON
        dict: "TEXT",  # Sérialisé en JSON
    }

    def __init__(self, connection: sqlite3.Connection):
        """
        Initialise le constructeur.

        Args:
            connection: Connexion SQLite active
        """
        self.conn = connection
        self._existing_tables: dict[str, list[str]] = {}
        self._refresh_schema_cache()

    def _refresh_schema_cache(self) -> None:
        """Rafraîchit le cache du schéma existant."""
        cursor = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        tables = [row[0] for row in cursor.fetchall()]

        self._existing_tables = {}
        for table in tables:
            cursor = self.conn.execute(f"PRAGMA table_info({table})")
            columns = [row[1] for row in cursor.fetchall()]
            self._existing_tables[table] = columns

    def table_exists(self, table_name: str) -> bool:
        """Vérifie si une table existe."""
        return table_name in self._existing_tables

    def get_columns(self, table_name: str) -> list[str]:
        """Retourne la liste des colonnes d'une table."""
        return self._existing_tables.get(table_name, [])

    def infer_columns_from_dict(
        self, data: dict[str, Any], prefix: str = ""
    ) -> list[ColumnDefinition]:
        """
        Infère les définitions de colonnes à partir d'un dictionnaire.

        Args:
            data: Dictionnaire de données
            prefix: Préfixe pour les colonnes imbriquées

        Returns:
            Liste des définitions de colonnes
        """
        columns = []

        for key, value in data.items():
            col_name = f"{prefix}{key}" if prefix else key
            col_name = self._sanitize_name(col_name)

            # Ignorer les objets imbriqués complexes (traités séparément)
            if isinstance(value, dict):
                # Aplatir les dictionnaires simples
                nested = self.infer_columns_from_dict(value, f"{col_name}_")
                columns.extend(nested)
            elif isinstance(value, list):
                # Les listes sont sérialisées en JSON
                columns.append(
                    ColumnDefinition(name=col_name, sql_type="TEXT", is_nullable=True)
                )
            else:
                sql_type = self.TYPE_MAPPING.get(type(value), "TEXT")
                columns.append(
                    ColumnDefinition(name=col_name, sql_type=sql_type, is_nullable=True)
                )

        return columns

    def create_table(
        self,
        table_name: str,
        columns: list[ColumnDefinition],
        primary_key: str | None = None,
    ) -> bool:
        """
        Crée une table avec les colonnes spécifiées.

        Args:
            table_name: Nom de la table
            columns: Liste des définitions de colonnes
            primary_key: Nom de la colonne clé primaire (optionnel)

        Returns:
            True si la table a été créée
        """
        if self.table_exists(table_name):
            return False

        col_defs = []
        for col in columns:
            null_str = "" if col.is_nullable else " NOT NULL"
            pk_str = " PRIMARY KEY" if col.name == primary_key else ""
            col_defs.append(f"{col.name} {col.sql_type}{null_str}{pk_str}")

        sql = f"CREATE TABLE {table_name} ({', '.join(col_defs)})"
        self.conn.execute(sql)
        self.conn.commit()
        self._refresh_schema_cache()
        return True

    def ensure_columns(self, table_name: str, columns: list[ColumnDefinition]) -> int:
        """
        S'assure que toutes les colonnes existent dans la table.
        Ajoute les colonnes manquantes.

        Args:
            table_name: Nom de la table
            columns: Liste des colonnes requises

        Returns:
            Nombre de colonnes ajoutées
        """
        if not self.table_exists(table_name):
            self.create_table(table_name, columns)
            return len(columns)

        existing = set(self.get_columns(table_name))
        added = 0

        for col in columns:
            if col.name not in existing:
                sql = f"ALTER TABLE {table_name} ADD COLUMN {col.name} {col.sql_type}"
                self.conn.execute(sql)
                added += 1

        if added > 0:
            self.conn.commit()
            self._refresh_schema_cache()

        return added

    def create_table_from_sample(
        self, table_name: str, sample_data: dict[str, Any], primary_key: str | None = None
    ) -> bool:
        """
        Crée une table à partir d'un échantillon de données.

        Args:
            table_name: Nom de la table
            sample_data: Exemple de données pour inférer le schéma
            primary_key: Clé primaire optionnelle

        Returns:
            True si la table a été créée ou mise à jour
        """
        columns = self.infer_columns_from_dict(sample_data)

        if self.table_exists(table_name):
            added = self.ensure_columns(table_name, columns)
            return added > 0
        else:
            return self.create_table(table_name, columns, primary_key)

    def _sanitize_name(self, name: str) -> str:
        """Nettoie un nom pour SQL."""
        import re
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", name)
        if clean and clean[0].isdigit():
            clean = "c_" + clean
        return clean.lower()

    def get_schema_info(self) -> dict[str, list[dict[str, str]]]:
        """
        Retourne les informations sur le schéma complet.

        Returns:
            Dict avec le nom de table comme clé et la liste des colonnes
        """
        result = {}
        for table_name in self._existing_tables:
            cursor = self.conn.execute(f"PRAGMA table_info({table_name})")
            columns = [
                {"name": row[1], "type": row[2], "nullable": not row[3]}
                for row in cursor.fetchall()
            ]
            result[table_name] = columns
        return result
