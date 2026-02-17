"""
Gestionnaire de base de données par tour.

Architecture : 1 base SQLite = 1 tour (snapshot complet de la campagne)
Convention de nommage : timod_<campaign_id>_turn_<n>.db

Tables système dans chaque base :
- _metadata : clé-valeur (infos campagne + pipeline)
- _imports : log des fichiers JSON importés
"""

import sqlite3
from pathlib import Path
from datetime import datetime
from contextlib import contextmanager
from typing import Any

from tw3_pipeline.config import get_turn_db_path, DYNAMIC_DB_DIR, PIPELINE_VERSION, GAME_COMPAT
from tw3_pipeline.mode import STANDARD, CUSTOM_CAMPAIGN, DB_SCHEMA_VERSION
from tw3_pipeline.json_parser.autodesc_parser import ParsedJSON, ParsedMeta


class TurnDatabaseError(Exception):
    """Erreur de gestion de base de données par tour."""
    pass


class TurnDatabase:
    """Gestionnaire de base de données pour un tour de campagne."""

    def __init__(self, campaign_id: str, turn: int, mode: str = STANDARD):
        """
        Initialise ou ouvre une base de données pour un tour.

        La base est créée dans un fichier .tmp pour éviter les lectures
        incohérentes. Appeler finalize() pour renommer en fichier final.

        Args:
            campaign_id: Identifiant unique de la campagne (ex: camp_20260119_143000)
            turn: Numéro du tour
            mode: Pipeline execution mode (standard or custom_campaign)
        """
        self.campaign_id = campaign_id
        self.turn = turn
        self.mode = mode
        self._final_path = get_turn_db_path(campaign_id, turn)
        self._is_new = not self._final_path.exists()

        # Si DB existe déjà, travailler dessus directement
        # Sinon, créer en .tmp pour écriture atomique
        if self._is_new:
            self._tmp_path = self._final_path.with_suffix(".tmp")
            self.db_path = self._tmp_path
        else:
            self._tmp_path = None
            self.db_path = self._final_path

        self._ensure_directory()
        self._init_database()

    @property
    def final_path(self) -> Path:
        """Chemin final de la base (après finalize)."""
        return self._final_path

    def _ensure_directory(self) -> None:
        """Crée le répertoire parent si nécessaire."""
        DYNAMIC_DB_DIR.mkdir(parents=True, exist_ok=True)

    def finalize(self) -> Path:
        """
        Finalise la base en renommant .tmp vers le chemin final.

        Le renommage est atomique sur le même filesystem.

        Returns:
            Chemin final de la base

        Raises:
            TurnDatabaseError: Si le renommage échoue
        """
        if self._tmp_path is None or not self._tmp_path.exists():
            # Pas de .tmp, déjà finalisé ou DB existante
            return self._final_path

        import os

        try:
            # Forcer SQLite à flush et libérer le fichier (Windows)
            conn = sqlite3.connect(self._tmp_path)
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            conn.close()

            # os.replace() est atomique même si la destination existe
            os.replace(self._tmp_path, self._final_path)
            self.db_path = self._final_path
            self._tmp_path = None
            return self._final_path

        except OSError as e:
            raise TurnDatabaseError(f"Échec finalisation base: {e}")

    def _init_database(self) -> None:
        """Initialise les tables système."""
        with self.connection() as conn:
            # Table de métadonnées (clé-valeur)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS _metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
            """)

            # Table des imports (log) - skipped in custom_campaign mode
            # to avoid creating sqlite_sequence (AUTOINCREMENT side-effect)
            if self.mode != CUSTOM_CAMPAIGN:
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

            # Métadonnées de base
            self._set_metadata(conn, "campaign_id", self.campaign_id)
            self._set_metadata(conn, "campaign_turn", str(self.turn))
            self._set_metadata(conn, "pipeline_version", PIPELINE_VERSION)
            self._set_metadata(conn, "game_compat", GAME_COMPAT)
            self._set_metadata(conn, "created_at", datetime.now().isoformat())

            # Custom campaign metadata
            if self.mode == CUSTOM_CAMPAIGN:
                self._set_metadata(conn, "db_format", CUSTOM_CAMPAIGN)
                self._set_metadata(conn, "db_schema_version", DB_SCHEMA_VERSION)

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
        """Définit une métadonnée (INSERT OR IGNORE)."""
        conn.execute(
            "INSERT OR IGNORE INTO _metadata (key, value) VALUES (?, ?)",
            (key, value)
        )

    def _update_metadata(self, conn: sqlite3.Connection, key: str, value: str) -> None:
        """Met à jour ou insère une métadonnée."""
        conn.execute(
            "INSERT OR REPLACE INTO _metadata (key, value) VALUES (?, ?)",
            (key, value)
        )

    # Mapping legacy → canonical pour _metadata (cf. _metadata_spec.md)
    _METADATA_KEY_MAP = {
        "turn": "campaign_turn",
        "difficulty_campaign": "campaign_difficulty",
        "campaign_key": "campaign_type",
    }

    # Champs deprecated à ignorer (cf. _metadata_spec.md)
    _METADATA_DEPRECATED = {
        "difficulty_battle",  # Toujours "unknown", non fiable
        "player_name",        # Contient le nom du lord, pas du joueur
    }

    def import_metadata(self, parsed: ParsedJSON) -> int:
        """
        Importe les métadonnées depuis un fichier campaign_info.

        Applique le mapping legacy → canonical et ignore les champs deprecated
        selon _metadata_spec.md.

        Args:
            parsed: Résultat du parsing de campaign_info.json

        Returns:
            Nombre de métadonnées importées

        Raises:
            TurnDatabaseError: Si ce n'est pas un fichier metadata
        """
        if not parsed.is_metadata_file:
            raise TurnDatabaseError(
                "import_metadata() requiert un fichier metadata (campaign_info)"
            )

        if not isinstance(parsed.data, dict):
            raise TurnDatabaseError("data doit être un dictionnaire pour metadata")

        count = 0
        with self.connection() as conn:
            for key, value in parsed.data.items():
                # Ignorer les champs deprecated
                if key in self._METADATA_DEPRECATED:
                    continue

                # Appliquer le mapping legacy → canonical
                canonical_key = self._METADATA_KEY_MAP.get(key, key)

                # Convertir en string pour stockage
                str_value = str(value) if value is not None else ""
                self._update_metadata(conn, canonical_key, str_value)
                count += 1

            # Logger l'import
            self._log_import(
                conn,
                source_file=str(parsed.source_file) if parsed.source_file else "campaign_info",
                table_name="_metadata",
                row_count=count,
                generated_at=parsed.context.generated_at
            )
            conn.commit()

        return count

    def import_table(self, parsed: ParsedJSON) -> int:
        """
        Importe une table depuis un fichier JSON auto-descriptif.

        Args:
            parsed: Résultat du parsing du fichier JSON

        Returns:
            Nombre de lignes importées

        Raises:
            TurnDatabaseError: Si le fichier est invalide
        """
        if parsed.is_metadata_file:
            raise TurnDatabaseError(
                "import_table() ne supporte pas les fichiers metadata. "
                "Utilisez import_metadata() pour campaign_info."
            )

        if not isinstance(parsed.data, list):
            raise TurnDatabaseError("data doit être un array pour les tables")

        if not parsed.data:
            return 0  # Rien à importer

        with self.connection() as conn:
            # Créer la table
            self._create_table(conn, parsed.meta)

            # Insérer les données
            row_count = self._insert_rows(conn, parsed.meta.table, parsed.data)

            # Logger l'import
            self._log_import(
                conn,
                source_file=str(parsed.source_file) if parsed.source_file else parsed.meta.table,
                table_name=parsed.meta.table,
                row_count=row_count,
                generated_at=parsed.context.generated_at
            )
            conn.commit()

        return row_count

    def _create_table(self, conn: sqlite3.Connection, meta: ParsedMeta) -> None:
        """Crée une table depuis les métadonnées."""
        table_name = self._sanitize_name(meta.table)

        # Construire les colonnes
        columns_sql = []
        for col_name, col_type in meta.columns.items():
            safe_name = self._sanitize_name(col_name)
            columns_sql.append(f"{safe_name} {col_type}")

        # Ajouter la clé primaire si définie
        if meta.primary_key:
            pk_cols = ", ".join(self._sanitize_name(c) for c in meta.primary_key)
            columns_sql.append(f"PRIMARY KEY ({pk_cols})")

        columns_str = ", ".join(columns_sql)
        sql = f"CREATE TABLE IF NOT EXISTS {table_name} ({columns_str})"

        try:
            conn.execute(sql)
        except sqlite3.Error as e:
            raise TurnDatabaseError(f"Erreur création table {table_name}: {e}")

    def _insert_rows(
        self,
        conn: sqlite3.Connection,
        table_name: str,
        rows: list[dict]
    ) -> int:
        """Insère des lignes dans une table."""
        if not rows:
            return 0

        safe_table = self._sanitize_name(table_name)

        # Utiliser les colonnes de la première ligne
        columns = list(rows[0].keys())
        safe_columns = [self._sanitize_name(c) for c in columns]
        placeholders = ", ".join(["?" for _ in columns])
        columns_str = ", ".join(safe_columns)

        sql = f"INSERT OR REPLACE INTO {safe_table} ({columns_str}) VALUES ({placeholders})"

        count = 0
        for row in rows:
            values = [row.get(col) for col in columns]
            try:
                conn.execute(sql, values)
                count += 1
            except sqlite3.Error as e:
                raise TurnDatabaseError(f"Erreur insertion ligne: {e}")

        return count

    def _log_import(
        self,
        conn: sqlite3.Connection,
        source_file: str,
        table_name: str,
        row_count: int,
        generated_at: str | None
    ) -> None:
        """Enregistre un import dans _imports. Skipped in custom_campaign mode."""
        if self.mode == CUSTOM_CAMPAIGN:
            return
        conn.execute(
            """
            INSERT INTO _imports (source_file, table_name, row_count, generated_at)
            VALUES (?, ?, ?, ?)
            """,
            (source_file, table_name, row_count, generated_at)
        )

    def _sanitize_name(self, name: str) -> str:
        """Nettoie un nom pour SQL (table ou colonne)."""
        import re
        # Remplacer les caractères non alphanumériques par _
        clean = re.sub(r"[^a-zA-Z0-9_]", "_", name)
        # Préfixer si commence par un chiffre
        if clean and clean[0].isdigit():
            clean = "c_" + clean
        return clean.lower()

    def get_metadata(self, key: str) -> str | None:
        """Récupère une métadonnée."""
        with self.connection() as conn:
            cursor = conn.execute(
                "SELECT value FROM _metadata WHERE key = ?", (key,)
            )
            row = cursor.fetchone()
            return row["value"] if row else None

    def get_all_metadata(self) -> dict[str, str]:
        """Récupère toutes les métadonnées."""
        with self.connection() as conn:
            cursor = conn.execute("SELECT key, value FROM _metadata")
            return {row["key"]: row["value"] for row in cursor.fetchall()}

    def get_imports(self) -> list[dict]:
        """Récupère l'historique des imports."""
        with self.connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM _imports ORDER BY imported_at"
            )
            return [dict(row) for row in cursor.fetchall()]

    def get_tables(self) -> list[str]:
        """Liste les tables de données (hors tables système)."""
        with self.connection() as conn:
            cursor = conn.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type='table' AND name NOT LIKE '\\_%' ESCAPE '\\'
                ORDER BY name
                """
            )
            return [row["name"] for row in cursor.fetchall()]

    def table_exists(self, table_name: str) -> bool:
        """Vérifie si une table existe."""
        safe_name = self._sanitize_name(table_name)
        with self.connection() as conn:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (safe_name,)
            )
            return cursor.fetchone() is not None

    def get_row_count(self, table_name: str) -> int:
        """Retourne le nombre de lignes d'une table."""
        safe_name = self._sanitize_name(table_name)
        with self.connection() as conn:
            cursor = conn.execute(f"SELECT COUNT(*) as count FROM {safe_name}")
            return cursor.fetchone()["count"]


def open_turn_db(campaign_id: str, turn: int, mode: str = STANDARD) -> TurnDatabase:
    """
    Fonction utilitaire pour ouvrir une base de données par tour.

    Args:
        campaign_id: Identifiant unique de la campagne (ex: camp_20260119_143000)
        turn: Numéro du tour
        mode: Pipeline execution mode

    Returns:
        Instance de TurnDatabase
    """
    return TurnDatabase(campaign_id, turn, mode=mode)
