"""
Gestionnaire de base de données pour les batailles.

Architecture : 1 base SQLite par campagne pour l'historique des batailles.
Convention de nommage : <campaign_id>_battles.db

Supporte le format _meta.nested pour tables parent-enfant.
"""

import sqlite3
from pathlib import Path
from datetime import datetime
from contextlib import contextmanager
import re

from tw3_pipeline.config import DYNAMIC_DB_DIR, PIPELINE_VERSION
from tw3_pipeline.json_parser.autodesc_parser import ParsedJSON, ParsedMeta, ParsedNestedMeta


class BattlesDatabaseError(Exception):
    """Erreur de gestion de base de données battles."""
    pass


class BattlesDatabase:
    """Gestionnaire de base de données pour les batailles d'une campagne."""

    def __init__(self, campaign_id: str):
        """
        Initialise ou ouvre une base de données battles pour une campagne.

        Args:
            campaign_id: Identifiant unique de la campagne (ex: camp_20260119_143000)
        """
        self.campaign_id = campaign_id
        self.db_path = self._get_db_path(campaign_id)
        self._ensure_directory()
        self._init_database()

    def _get_db_path(self, campaign_id: str) -> Path:
        """Retourne le chemin de la DB battles pour une campagne."""
        return DYNAMIC_DB_DIR / f"{campaign_id}_battles.db"

    def _ensure_directory(self) -> None:
        """Cree le repertoire parent si necessaire."""
        DYNAMIC_DB_DIR.mkdir(parents=True, exist_ok=True)

    def _init_database(self) -> None:
        """Initialise les tables systeme."""
        with self.connection() as conn:
            # Table de metadonnees (cle-valeur)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS _metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)

            # Table des imports (log)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS _imports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_file TEXT NOT NULL,
                    table_name TEXT NOT NULL,
                    row_count INTEGER,
                    imported_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    generated_at TEXT
                )
            """)

            # Metadonnees de base
            self._set_metadata(conn, "campaign_id", self.campaign_id)
            self._set_metadata(conn, "db_type", "battles")
            self._set_metadata(conn, "pipeline_version", PIPELINE_VERSION)
            self._set_metadata(conn, "created_at", datetime.now().isoformat())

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

    def _set_metadata(self, conn: sqlite3.Connection, key: str, value: str) -> None:
        """Definit une metadonnee (INSERT OR IGNORE)."""
        conn.execute(
            "INSERT OR IGNORE INTO _metadata (key, value) VALUES (?, ?)",
            (key, value)
        )

    def import_nested(self, parsed: ParsedJSON) -> dict[str, int]:
        """
        Importe un fichier JSON avec tables imbriquees (nested).

        Args:
            parsed: Resultat du parsing du fichier JSON avec _meta.nested

        Returns:
            Dict avec le nombre de lignes importees par table

        Raises:
            BattlesDatabaseError: Si le fichier est invalide ou pas nested
        """
        if not parsed.has_nested:
            raise BattlesDatabaseError(
                "import_nested() requiert un fichier avec _meta.nested"
            )

        if not isinstance(parsed.data, dict):
            raise BattlesDatabaseError("data doit etre un objet pour nested")

        result = {}

        with self.connection() as conn:
            # Creer la table parent
            self._create_table(conn, parsed.meta)

            # Creer les tables enfants
            for nested_key, nested_meta in parsed.meta.nested.items():
                self._create_nested_table(conn, nested_meta)

            # Extraire et inserer les donnees parent
            parent_data = self._extract_parent_data(parsed.data, parsed.meta.nested.keys())

            # Verifier si bataille deja importee (skip doublon)
            if self._battle_exists(conn, parsed.meta, parent_data):
                return {}  # Skip - deja importee

            parent_count = self._insert_row(conn, parsed.meta.table, parent_data)
            result[parsed.meta.table] = parent_count

            # Extraire le FK pour les enfants
            fk_value = self._get_fk_value(parent_data, parsed.meta.primary_key)

            # Inserer les donnees enfants
            for nested_key, nested_meta in parsed.meta.nested.items():
                nested_rows = parsed.data.get(nested_key, [])
                if nested_rows:
                    child_count = self._insert_nested_rows(
                        conn, nested_meta, nested_rows, fk_value
                    )
                    result[nested_meta.table] = child_count

            # Logger l'import
            source = str(parsed.source_file) if parsed.source_file else parsed.meta.table
            for table_name, row_count in result.items():
                self._log_import(
                    conn,
                    source_file=source,
                    table_name=table_name,
                    row_count=row_count,
                    generated_at=parsed.context.generated_at
                )

            conn.commit()

        return result

    def _create_table(self, conn: sqlite3.Connection, meta: ParsedMeta) -> None:
        """Cree une table depuis les metadonnees."""
        table_name = self._sanitize_name(meta.table)

        # Construire les colonnes
        columns_sql = []
        for col_name, col_type in meta.columns.items():
            safe_name = self._sanitize_name(col_name)
            columns_sql.append(f"{safe_name} {col_type}")

        # Ajouter la cle primaire si definie
        if meta.primary_key:
            pk_cols = ", ".join(self._sanitize_name(c) for c in meta.primary_key)
            columns_sql.append(f"PRIMARY KEY ({pk_cols})")

        columns_str = ", ".join(columns_sql)
        sql = f"CREATE TABLE IF NOT EXISTS {table_name} ({columns_str})"

        try:
            conn.execute(sql)
        except sqlite3.Error as e:
            raise BattlesDatabaseError(f"Erreur creation table {table_name}: {e}")

    def _create_nested_table(
        self,
        conn: sqlite3.Connection,
        nested_meta: ParsedNestedMeta
    ) -> None:
        """Cree une table enfant avec FK."""
        table_name = self._sanitize_name(nested_meta.table)
        fk_col = self._sanitize_name(nested_meta.foreign_key)

        # Construire les colonnes
        columns_sql = []

        # Ajouter la FK en premier si pas dans columns
        if nested_meta.foreign_key not in nested_meta.columns:
            columns_sql.append(f"{fk_col} TEXT NOT NULL")

        for col_name, col_type in nested_meta.columns.items():
            safe_name = self._sanitize_name(col_name)
            columns_sql.append(f"{safe_name} {col_type}")

        columns_str = ", ".join(columns_sql)
        sql = f"CREATE TABLE IF NOT EXISTS {table_name} ({columns_str})"

        try:
            conn.execute(sql)
        except sqlite3.Error as e:
            raise BattlesDatabaseError(f"Erreur creation table {table_name}: {e}")

    def _extract_parent_data(self, data: dict, nested_keys: set) -> dict:
        """Extrait les donnees parent (sans les arrays nested)."""
        return {k: v for k, v in data.items() if k not in nested_keys}

    def _get_fk_value(self, parent_data: dict, primary_key: list[str]) -> str:
        """Extrait la valeur de la FK depuis les donnees parent."""
        if not primary_key:
            raise BattlesDatabaseError("primary_key requis pour nested")
        # Utiliser la premiere colonne de la PK comme FK
        pk_col = primary_key[0]
        fk_value = parent_data.get(pk_col)
        if fk_value is None:
            raise BattlesDatabaseError(f"Valeur FK manquante pour {pk_col}")
        return str(fk_value)

    def _battle_exists(
        self,
        conn: sqlite3.Connection,
        meta: ParsedMeta,
        parent_data: dict
    ) -> bool:
        """Verifie si une bataille existe deja (via PK)."""
        if not meta.primary_key:
            return False

        table_name = self._sanitize_name(meta.table)
        pk_col = self._sanitize_name(meta.primary_key[0])
        pk_value = parent_data.get(meta.primary_key[0])

        if pk_value is None:
            return False

        cursor = conn.execute(
            f"SELECT 1 FROM {table_name} WHERE {pk_col} = ?",
            (pk_value,)
        )
        return cursor.fetchone() is not None

    def _insert_row(
        self,
        conn: sqlite3.Connection,
        table_name: str,
        row: dict
    ) -> int:
        """Insere une ligne dans une table."""
        safe_table = self._sanitize_name(table_name)

        columns = list(row.keys())
        safe_columns = [self._sanitize_name(c) for c in columns]
        placeholders = ", ".join(["?" for _ in columns])
        columns_str = ", ".join(safe_columns)

        sql = f"INSERT OR REPLACE INTO {safe_table} ({columns_str}) VALUES ({placeholders})"
        values = [row.get(col) for col in columns]

        try:
            conn.execute(sql, values)
            return 1
        except sqlite3.Error as e:
            raise BattlesDatabaseError(f"Erreur insertion ligne: {e}")

    def _insert_nested_rows(
        self,
        conn: sqlite3.Connection,
        nested_meta: ParsedNestedMeta,
        rows: list[dict],
        fk_value: str
    ) -> int:
        """Insere des lignes enfants avec FK."""
        if not rows:
            return 0

        safe_table = self._sanitize_name(nested_meta.table)
        fk_col = self._sanitize_name(nested_meta.foreign_key)

        # Colonnes = FK + colonnes du premier row
        all_columns = [nested_meta.foreign_key] + list(rows[0].keys())
        safe_columns = [self._sanitize_name(c) for c in all_columns]
        placeholders = ", ".join(["?" for _ in all_columns])
        columns_str = ", ".join(safe_columns)

        sql = f"INSERT INTO {safe_table} ({columns_str}) VALUES ({placeholders})"

        count = 0
        for row in rows:
            # FK + valeurs du row
            values = [fk_value] + [row.get(col) for col in rows[0].keys()]
            try:
                conn.execute(sql, values)
                count += 1
            except sqlite3.Error as e:
                raise BattlesDatabaseError(f"Erreur insertion ligne nested: {e}")

        return count

    def _log_import(
        self,
        conn: sqlite3.Connection,
        source_file: str,
        table_name: str,
        row_count: int,
        generated_at: str | None
    ) -> None:
        """Enregistre un import dans _imports."""
        conn.execute(
            """
            INSERT INTO _imports (source_file, table_name, row_count, generated_at)
            VALUES (?, ?, ?, ?)
            """,
            (source_file, table_name, row_count, generated_at)
        )

    def _sanitize_name(self, name: str) -> str:
        """Nettoie un nom pour SQL (table ou colonne)."""
        # Remplacer les caracteres non alphanumeriques par _
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", name)
        # Prefixer si commence par un chiffre
        if clean and clean[0].isdigit():
            clean = "c_" + clean
        return clean.lower()

    def get_tables(self) -> list[str]:
        """Liste les tables de donnees (hors tables systeme)."""
        with self.connection() as conn:
            cursor = conn.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type='table' AND name NOT LIKE '\\_%' ESCAPE '\\'
                ORDER BY name
                """
            )
            return [row["name"] for row in cursor.fetchall()]

    def get_row_count(self, table_name: str) -> int:
        """Retourne le nombre de lignes d'une table."""
        safe_name = self._sanitize_name(table_name)
        with self.connection() as conn:
            cursor = conn.execute(f"SELECT COUNT(*) as count FROM {safe_name}")
            return cursor.fetchone()["count"]

    def get_battle_count(self) -> int:
        """Retourne le nombre de batailles."""
        if not self.table_exists("battles"):
            return 0
        return self.get_row_count("battles")

    def table_exists(self, table_name: str) -> bool:
        """Verifie si une table existe."""
        safe_name = self._sanitize_name(table_name)
        with self.connection() as conn:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (safe_name,)
            )
            return cursor.fetchone() is not None


def get_battles_db_path(campaign_id: str) -> Path:
    """Retourne le chemin de la DB battles pour une campagne."""
    return DYNAMIC_DB_DIR / f"{campaign_id}_battles.db"


def open_battles_db(campaign_id: str) -> BattlesDatabase:
    """
    Fonction utilitaire pour ouvrir une base de donnees battles.

    Args:
        campaign_id: Identifiant unique de la campagne

    Returns:
        Instance de BattlesDatabase
    """
    return BattlesDatabase(campaign_id)
