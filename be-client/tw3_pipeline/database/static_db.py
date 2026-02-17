"""
Gestion de la base de données statique (tw3_static.db).

Stocke les données fixes du jeu extraites via RPFM:
- Unités et statistiques
- Factions et cultures
- Régions et provinces
- Bâtiments et effets
- Compétences et talents
"""

import sqlite3
from pathlib import Path
from typing import Any
from contextlib import contextmanager


class StaticDatabase:
    """Gestionnaire de la base de données statique."""

    def __init__(self, db_path: Path):
        """
        Initialise la base de données.

        Args:
            db_path: Chemin vers le fichier SQLite
        """
        self.db_path = db_path
        self._ensure_directory()
        self._init_database()

    def _ensure_directory(self) -> None:
        """Crée le répertoire parent si nécessaire."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _init_database(self) -> None:
        """Initialise les tables de métadonnées."""
        with self.connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS _import_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    table_name TEXT NOT NULL,
                    source_file TEXT,
                    row_count INTEGER,
                    imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            conn.execute("""
                CREATE TABLE IF NOT EXISTS _table_info (
                    table_name TEXT PRIMARY KEY,
                    description TEXT,
                    source_file TEXT,
                    column_count INTEGER,
                    row_count INTEGER
                )
            """)
            conn.commit()

    @contextmanager
    def connection(self):
        """Context manager pour les connexions."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def get_tables(self) -> list[str]:
        """Retourne la liste des tables (hors métadonnées)."""
        with self.connection() as conn:
            cursor = conn.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type='table' AND name NOT LIKE '\\_%' ESCAPE '\\'
                ORDER BY name
                """
            )
            return [row[0] for row in cursor.fetchall()]

    def get_table_columns(self, table_name: str) -> list[dict[str, Any]]:
        """Retourne les informations sur les colonnes d'une table."""
        with self.connection() as conn:
            cursor = conn.execute(f"PRAGMA table_info({table_name})")
            return [
                {
                    "cid": row[0],
                    "name": row[1],
                    "type": row[2],
                    "notnull": bool(row[3]),
                    "default": row[4],
                    "pk": bool(row[5]),
                }
                for row in cursor.fetchall()
            ]

    def get_row_count(self, table_name: str) -> int:
        """Retourne le nombre de lignes dans une table."""
        with self.connection() as conn:
            cursor = conn.execute(f"SELECT COUNT(*) FROM {table_name}")
            return cursor.fetchone()[0]

    def query(self, sql: str, params: tuple = ()) -> list[dict]:
        """
        Exécute une requête SELECT.

        Args:
            sql: Requête SQL
            params: Paramètres de la requête

        Returns:
            Liste des résultats sous forme de dictionnaires
        """
        with self.connection() as conn:
            cursor = conn.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    def get_unit_stats(self, unit_key: str) -> dict[str, Any] | None:
        """
        Retourne les statistiques d'une unité.

        Args:
            unit_key: Clé de l'unité

        Returns:
            Dictionnaire des statistiques ou None
        """
        tables_to_check = ["main_units_tables", "land_units_tables"]

        for table in tables_to_check:
            if table in self.get_tables():
                results = self.query(
                    f"SELECT * FROM {table} WHERE key = ? OR unit = ?",
                    (unit_key, unit_key),
                )
                if results:
                    return results[0]

        return None

    def get_faction_info(self, faction_key: str) -> dict[str, Any] | None:
        """
        Retourne les informations d'une faction.

        Args:
            faction_key: Clé de la faction

        Returns:
            Dictionnaire des informations ou None
        """
        if "factions_tables" in self.get_tables():
            results = self.query(
                "SELECT * FROM factions_tables WHERE key = ?", (faction_key,)
            )
            if results:
                return results[0]
        return None

    def get_region_info(self, region_key: str) -> dict[str, Any] | None:
        """
        Retourne les informations d'une région.

        Args:
            region_key: Clé de la région

        Returns:
            Dictionnaire des informations ou None
        """
        if "regions" in self.get_tables():
            results = self.query(
                "SELECT * FROM regions WHERE key = ?", (region_key,)
            )
            if results:
                return results[0]
        return None

    def search_units(
        self, name_pattern: str = None, faction: str = None, limit: int = 100
    ) -> list[dict]:
        """
        Recherche des unités avec filtres.

        Args:
            name_pattern: Pattern de recherche (LIKE)
            faction: Filtre par faction
            limit: Nombre max de résultats

        Returns:
            Liste des unités correspondantes
        """
        if "main_units_tables" not in self.get_tables():
            return []

        conditions = []
        params = []

        if name_pattern:
            conditions.append("(key LIKE ? OR name LIKE ?)")
            params.extend([f"%{name_pattern}%", f"%{name_pattern}%"])

        if faction:
            conditions.append("faction = ?")
            params.append(faction)

        where_clause = " AND ".join(conditions) if conditions else "1=1"
        params.append(limit)

        return self.query(
            f"SELECT * FROM main_units_tables WHERE {where_clause} LIMIT ?",
            tuple(params),
        )

    def resolve_key(self, table_name: str, key_value: str) -> dict[str, Any] | None:
        """
        Résout une clé en données complètes.

        Utile pour enrichir les données dynamiques avec les données statiques.

        Args:
            table_name: Nom de la table
            key_value: Valeur de la clé à résoudre

        Returns:
            Données associées ou None
        """
        if table_name not in self.get_tables():
            return None

        # Essayer différentes colonnes clé courantes
        key_columns = ["key", "id", "name", "unit", "faction", "region"]

        for key_col in key_columns:
            try:
                results = self.query(
                    f"SELECT * FROM {table_name} WHERE {key_col} = ?", (key_value,)
                )
                if results:
                    return results[0]
            except sqlite3.OperationalError:
                continue

        return None

    def get_database_stats(self) -> dict[str, Any]:
        """Retourne les statistiques de la base."""
        tables = self.get_tables()
        total_rows = 0
        table_stats = {}

        for table in tables:
            count = self.get_row_count(table)
            total_rows += count
            table_stats[table] = count

        return {
            "table_count": len(tables),
            "total_rows": total_rows,
            "tables": table_stats,
        }

    def export_table_to_dict(self, table_name: str, key_column: str = "key") -> dict:
        """
        Exporte une table sous forme de dictionnaire indexé.

        Args:
            table_name: Nom de la table
            key_column: Colonne à utiliser comme clé

        Returns:
            Dictionnaire {clé: données}
        """
        rows = self.query(f"SELECT * FROM {table_name}")
        return {row.get(key_column, str(i)): row for i, row in enumerate(rows)}
