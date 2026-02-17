"""Read-only SQLite database access for all TW3 databases."""

import hashlib
import re
import sqlite3
from pathlib import Path
from typing import Optional


class DatabaseReader:
    """Read-only SQLite access for static, dynamic, and localisation databases.

    Database patterns:
    - Static: timod_tw3_static_v<version>.db
    - Localisation: timod_tw3_loc_v<version>_<language>.db
    - Dynamic: timod_<campaign_id>_turn_<N>.db
    """

    # File patterns
    # Version format: v7_0_3 (digits with underscores)
    STATIC_PATTERN = re.compile(r"timod_tw3_static_v([\d_]+)\.db")
    # Localisation: timod_tw3_loc_v7_0_3_french.db (version_language)
    LOC_PATTERN = re.compile(r"timod_tw3_loc_v([\d_]+)_([a-z]+)\.db")
    DYNAMIC_PATTERN = re.compile(r"timod_(camp_\d{8}_\d{6})_turn_(\d+)\.db")

    def __init__(self, static_dir: Path, dynamic_dir: Path, loc_dir: Path = None):
        """Initialize database reader.

        Args:
            static_dir: Directory containing static database.
            dynamic_dir: Directory containing dynamic (turn) databases.
            loc_dir: Directory containing localisation database (defaults to static_dir).
        """
        self.static_dir = static_dir
        self.dynamic_dir = dynamic_dir
        self.loc_dir = loc_dir or static_dir

    # -------------------------------------------------------------------------
    # Database Discovery
    # -------------------------------------------------------------------------

    def _parse_version(self, version_str: str) -> tuple:
        """Parse version string like '7_0_3' into tuple (7, 0, 3) for comparison."""
        try:
            return tuple(int(x) for x in version_str.split("_"))
        except ValueError:
            return (0,)

    def find_static_db(self) -> Optional[Path]:
        """Find the static database file (latest version).

        Returns:
            Path to static database or None if not found.
        """
        if not self.static_dir or not self.static_dir.exists():
            return None

        matches = []
        for f in self.static_dir.glob("timod_tw3_static_v*.db"):
            match = self.STATIC_PATTERN.match(f.name)
            if match:
                version = self._parse_version(match.group(1))
                matches.append((version, f))

        if not matches:
            return None

        # Return highest version
        matches.sort(key=lambda x: x[0], reverse=True)
        return matches[0][1]

    def find_localisation_db(self, language: str) -> Optional[Path]:
        """Find the localisation database for a specific language.

        Args:
            language: Language code (e.g., 'french', 'english').

        Returns:
            Path to localisation database or None if not found.
        """
        if not self.loc_dir or not self.loc_dir.exists():
            return None

        matches = []
        for f in self.loc_dir.glob(f"timod_tw3_loc_v*_{language}.db"):
            match = self.LOC_PATTERN.match(f.name)
            if match and match.group(2) == language:
                version = self._parse_version(match.group(1))
                matches.append((version, f))

        if not matches:
            return None

        # Return highest version
        matches.sort(key=lambda x: x[0], reverse=True)
        return matches[0][1]

    def find_latest_turn_db(self, campaign_id: str = None) -> Optional[Path]:
        """Find the latest turn database for a campaign.

        Args:
            campaign_id: Campaign ID. If None, finds latest across all campaigns.

        Returns:
            Path to turn database or None if not found.
        """
        if not self.dynamic_dir or not self.dynamic_dir.exists():
            return None

        pattern = f"timod_{campaign_id}_turn_*.db" if campaign_id else "timod_*_turn_*.db"
        matches = []

        for f in self.dynamic_dir.glob(pattern):
            match = self.DYNAMIC_PATTERN.match(f.name)
            if match:
                camp_id = match.group(1)
                turn = int(match.group(2))
                mtime = f.stat().st_mtime
                matches.append((mtime, turn, camp_id, f))

        if not matches:
            return None

        # Sort by modification time (newest first), then by turn number
        matches.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return matches[0][3]

    def list_campaigns(self) -> list[dict]:
        """List all available campaigns.

        Returns:
            List of campaign dicts with id, turns, last_turn, last_modified.
        """
        if not self.dynamic_dir or not self.dynamic_dir.exists():
            return []

        campaigns = {}

        for f in self.dynamic_dir.glob("timod_*_turn_*.db"):
            match = self.DYNAMIC_PATTERN.match(f.name)
            if match:
                camp_id = match.group(1)
                turn = int(match.group(2))
                mtime = f.stat().st_mtime

                if camp_id not in campaigns:
                    campaigns[camp_id] = {
                        "id": camp_id,
                        "turns": [],
                        "last_turn": 0,
                        "last_modified": 0,
                    }

                campaigns[camp_id]["turns"].append(turn)
                if turn > campaigns[camp_id]["last_turn"]:
                    campaigns[camp_id]["last_turn"] = turn
                    campaigns[camp_id]["last_modified"] = mtime

        # Sort turns and convert to list
        result = []
        for camp in campaigns.values():
            camp["turns"].sort()
            result.append(camp)

        # Sort by last_modified descending
        result.sort(key=lambda x: x["last_modified"], reverse=True)
        return result

    # -------------------------------------------------------------------------
    # Query Execution
    # -------------------------------------------------------------------------

    def query(self, db_path: Path, sql: str, params: tuple = ()) -> list[dict]:
        """Execute a read-only query and return results as list of dicts.

        Args:
            db_path: Path to database file.
            sql: SQL query string.
            params: Query parameters.

        Returns:
            List of row dicts.

        Raises:
            sqlite3.Error: On database errors.
        """
        if not db_path or not db_path.exists():
            return []

        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        try:
            cursor = conn.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]
        finally:
            conn.close()

    def query_one(self, db_path: Path, sql: str, params: tuple = ()) -> Optional[dict]:
        """Execute a query and return first result.

        Args:
            db_path: Path to database file.
            sql: SQL query string.
            params: Query parameters.

        Returns:
            First row as dict or None.
        """
        results = self.query(db_path, sql, params)
        return results[0] if results else None

    # -------------------------------------------------------------------------
    # Proof of Concept: Player Faction Info
    # -------------------------------------------------------------------------

    def get_player_faction(self, turn_db: Path) -> Optional[dict]:
        """Get player faction data from a turn database.

        Args:
            turn_db: Path to turn database.

        Returns:
            Dict with faction data or None.
        """
        return self.query_one(
            turn_db,
            "SELECT * FROM factions WHERE is_human = 1 LIMIT 1"
        )

    def get_army_count_excluding_garrisons(
        self, turn_db: Path, faction_key: str
    ) -> int:
        """Count armies for a faction, excluding garrisons.

        Args:
            turn_db: Path to turn database.
            faction_key: Faction key to filter.

        Returns:
            Number of non-garrison armies.
        """
        result = self.query_one(
            turn_db,
            "SELECT COUNT(*) as count FROM armies WHERE faction_key = ? AND is_garrison = 0",
            (faction_key,)
        )
        return result["count"] if result else 0

    def get_province_for_region(
        self, static_db: Path, region_key: str
    ) -> Optional[str]:
        """Get province key for a region from static database.

        Args:
            static_db: Path to static database.
            region_key: Region key to lookup.

        Returns:
            Province key or None.
        """
        result = self.query_one(
            static_db,
            "SELECT province FROM region_to_province_junctions_tables WHERE region = ?",
            (region_key,)
        )
        return result["province"] if result else None

    # -------------------------------------------------------------------------
    # Metadata & Sync Support
    # -------------------------------------------------------------------------

    def get_campaign_metadata(self, db_path: Path) -> dict:
        """Read metadata from a campaign database.

        Args:
            db_path: Path to .db file.

        Returns:
            Dict with metadata keys as per _metadata_spec.md
            (campaign_id, campaign_turn, server_campaign_id, etc.)
        """
        if not db_path or not db_path.exists():
            return {}

        rows = self.query(db_path, "SELECT key, value FROM _metadata")
        return {row["key"]: row["value"] for row in rows}

    def get_db_path(self, campaign_id: str, turn: int) -> Optional[Path]:
        """Get path to .db file for a specific campaign and turn.

        Args:
            campaign_id: Campaign ID (e.g., camp_20260119_130628).
            turn: Turn number.

        Returns:
            Path to .db file or None if not found.
        """
        if not self.dynamic_dir or not self.dynamic_dir.exists():
            return None

        filename = f"timod_{campaign_id}_turn_{turn}.db"
        db_path = self.dynamic_dir / filename

        if db_path.exists():
            return db_path
        return None

    def get_latest_db_path(self, campaign_id: str) -> Optional[Path]:
        """Get path to latest turn .db file for a campaign.

        Args:
            campaign_id: Campaign ID.

        Returns:
            Path to latest .db file or None if not found.
        """
        campaigns = self.list_campaigns()
        for camp in campaigns:
            if camp["id"] == campaign_id:
                return self.get_db_path(campaign_id, camp["last_turn"])
        return None

    @staticmethod
    def compute_content_hash(db_path: Path) -> Optional[str]:
        """Compute SHA256 hash of a file.

        Args:
            db_path: Path to file.

        Returns:
            Hex-encoded SHA256 hash or None on error.
        """
        if not db_path or not db_path.exists():
            return None

        try:
            sha256 = hashlib.sha256()
            with open(db_path, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    sha256.update(chunk)
            return sha256.hexdigest()
        except IOError:
            return None
