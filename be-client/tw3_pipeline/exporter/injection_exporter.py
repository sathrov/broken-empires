"""
Exporter for game injection JSON files.

Exports turn database tables to JSON format readable by Lua mod.
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path


class InjectionExporterError(Exception):
    """Error during injection export."""
    pass


class InjectionExporter:
    """Exports turn data to JSON for game injection."""

    def __init__(self, db_path: Path):
        """
        Initialize exporter with path to turn database.

        Args:
            db_path: Path to the turn database file

        Raises:
            InjectionExporterError: If database file does not exist
        """
        self.db_path = db_path
        if not self.db_path.exists():
            raise InjectionExporterError(f"Database not found: {db_path}")

    def export_map_ownership(self, output_dir: Path) -> Path:
        """
        Export region_ownership table as map_ownership.json for injection.

        This is the injection format consumed by the Lua mod to modify
        region ownership at campaign start.

        Args:
            output_dir: Directory to write the JSON file

        Returns:
            Path to the created JSON file

        Raises:
            InjectionExporterError: If table missing or export fails
        """
        source_table = "region_ownership"
        output_name = "map_ownership"

        # Check table exists
        if not self._table_exists(source_table):
            raise InjectionExporterError(
                f"Table '{source_table}' not found in database"
            )

        # Read data
        data = self._read_table(source_table)

        # Build export structure
        export_data = {
            "_export": {
                "source_db": self.db_path.name,
                "table": source_table,
                "type": output_name,
                "row_count": len(data),
                "exported_at": datetime.now().isoformat()
            },
            "data": data
        }

        # Ensure output directory exists
        output_dir.mkdir(parents=True, exist_ok=True)

        # Write JSON file
        output_path = output_dir / f"{output_name}.json"
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2, ensure_ascii=False)
        except OSError as e:
            raise InjectionExporterError(f"Failed to write JSON: {e}")

        return output_path

    def export_table(self, table_name: str, output_dir: Path,
                     output_name: str | None = None) -> Path:
        """
        Export any table as a JSON file in _export format.

        Args:
            table_name: Source table name in the database
            output_dir: Directory to write the JSON file
            output_name: Output file name (without .json). Defaults to table_name.

        Returns:
            Path to the created JSON file

        Raises:
            InjectionExporterError: If table missing or export fails
        """
        if output_name is None:
            output_name = table_name

        if not self._table_exists(table_name):
            raise InjectionExporterError(
                f"Table '{table_name}' not found in database"
            )

        data = self._read_table(table_name)

        export_data = {
            "_export": {
                "source_db": self.db_path.name,
                "table": table_name,
                "type": output_name,
                "row_count": len(data),
                "exported_at": datetime.now().isoformat()
            },
            "data": data
        }

        output_dir.mkdir(parents=True, exist_ok=True)

        output_path = output_dir / f"{output_name}.json"
        try:
            with open(output_path, "w", encoding="utf-8") as f:
                json.dump(export_data, f, indent=2, ensure_ascii=False)
        except OSError as e:
            raise InjectionExporterError(f"Failed to write JSON: {e}")

        return output_path

    def export_factions(self, output_dir: Path) -> Path:
        """
        Export factions table as factions.json for injection.

        Args:
            output_dir: Directory to write the JSON file

        Returns:
            Path to the created JSON file
        """
        return self.export_table("factions", output_dir)

    def _table_exists(self, table_name: str) -> bool:
        """Check if a table exists in the database."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table_name,)
            )
            return cursor.fetchone() is not None

    def _read_table(self, table_name: str) -> list[dict]:
        """
        Read all rows from a table.

        Args:
            table_name: Name of the table to read

        Returns:
            List of dictionaries (one per row)
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(f"SELECT * FROM {table_name}")
            return [dict(row) for row in cursor.fetchall()]
