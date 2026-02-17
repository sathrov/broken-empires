"""Sync manager for writing server campaign ID to local databases.

This is the ONLY service authorized to write to .db files.
Limited to: INSERT/UPDATE server_campaign_id in _metadata table.
"""

import sqlite3
from pathlib import Path
from typing import Optional


class SyncManager:
    """Manages server campaign ID storage in local databases."""

    METADATA_KEY = "server_campaign_id"

    def __init__(self):
        """Initialize sync manager."""
        self._last_error: Optional[str] = None

    @property
    def last_error(self) -> Optional[str]:
        """Get last error message."""
        return self._last_error

    def write_server_id(self, db_path: Path, server_id: str) -> bool:
        """Write server campaign ID to database _metadata table.

        Args:
            db_path: Path to .db file.
            server_id: Server campaign UUID to store.

        Returns:
            True on success, False on failure.
        """
        self._last_error = None

        if not db_path or not db_path.exists():
            self._last_error = "Database file not found"
            return False

        try:
            conn = sqlite3.connect(str(db_path))
            try:
                cursor = conn.cursor()
                # Use INSERT OR REPLACE to handle both insert and update
                cursor.execute(
                    "INSERT OR REPLACE INTO _metadata (key, value) VALUES (?, ?)",
                    (self.METADATA_KEY, server_id),
                )
                conn.commit()
                return True
            finally:
                conn.close()

        except sqlite3.Error as e:
            self._last_error = f"Database error: {str(e)}"
            return False

    def read_server_id(self, db_path: Path) -> Optional[str]:
        """Read server campaign ID from database _metadata table.

        Args:
            db_path: Path to .db file.

        Returns:
            Server campaign UUID or None if not found.
        """
        if not db_path or not db_path.exists():
            return None

        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            conn.row_factory = sqlite3.Row
            try:
                cursor = conn.execute(
                    "SELECT value FROM _metadata WHERE key = ?",
                    (self.METADATA_KEY,),
                )
                row = cursor.fetchone()
                return row["value"] if row else None
            finally:
                conn.close()

        except sqlite3.Error:
            return None

    def has_server_id(self, db_path: Path) -> bool:
        """Check if database has a server campaign ID.

        Args:
            db_path: Path to .db file.

        Returns:
            True if server_campaign_id exists in _metadata.
        """
        return self.read_server_id(db_path) is not None
