"""Localisation service for resolving display strings.

Key patterns (from DATABASE_LOCALISATION_SCHEMA.md):
- Faction name: factions_screen_name_<faction_key>
- Region name: regions_onscreen_<region_key>
- Province name: provinces_onscreen_<province_key>
- Unit name: land_units_onscreen_name_<unit_key>
"""

from pathlib import Path
from typing import Optional

from .db_reader import DatabaseReader


class LocalisationService:
    """Service for resolving localisation keys to display text.

    Handles:
    - Key construction per entity type
    - Database lookup with caching
    - Graceful fallback to raw key
    """

    def __init__(self, db_reader: DatabaseReader, language: str = "french"):
        """Initialize localisation service.

        Args:
            db_reader: DatabaseReader instance for DB access.
            language: Language code (e.g., 'french', 'english').
        """
        self.db_reader = db_reader
        self.language = language
        self._loc_db: Optional[Path] = None
        self._cache: dict[str, str] = {}

    @property
    def loc_db(self) -> Optional[Path]:
        """Get localisation database path (lazy load)."""
        if self._loc_db is None:
            self._loc_db = self.db_reader.find_localisation_db(self.language)
        return self._loc_db

    # -------------------------------------------------------------------------
    # Key Construction
    # -------------------------------------------------------------------------

    def build_faction_key(self, faction_key: str) -> str:
        """Build localisation key for faction name.

        Args:
            faction_key: Faction key from database (e.g., 'wh3_main_ksl_kislev').

        Returns:
            Localisation key.
        """
        return f"factions_screen_name_{faction_key}"

    def build_region_key(self, region_key: str) -> str:
        """Build localisation key for region name.

        Args:
            region_key: Region key from database.

        Returns:
            Localisation key.
        """
        return f"regions_onscreen_{region_key}"

    def build_province_key(self, province_key: str) -> str:
        """Build localisation key for province name.

        Args:
            province_key: Province key from database.

        Returns:
            Localisation key.
        """
        return f"provinces_onscreen_{province_key}"

    def build_unit_key(self, unit_key: str) -> str:
        """Build localisation key for unit name.

        Args:
            unit_key: Unit key from database.

        Returns:
            Localisation key.
        """
        return f"land_units_onscreen_name_{unit_key}"

    # -------------------------------------------------------------------------
    # Lookup
    # -------------------------------------------------------------------------

    def lookup(self, loc_key: str) -> Optional[str]:
        """Lookup a localisation key in the database.

        Args:
            loc_key: Full localisation key.

        Returns:
            Localized text or None if not found.
        """
        if not self.loc_db:
            return None

        # Check cache first
        if loc_key in self._cache:
            return self._cache[loc_key]

        # Query database
        result = self.db_reader.query_one(
            self.loc_db,
            "SELECT text FROM localisation WHERE key = ?",
            (loc_key,)
        )

        text = result["text"] if result else None

        # Cache result (even None to avoid repeated lookups)
        self._cache[loc_key] = text
        return text

    def get_text(self, loc_key: str) -> str:
        """Get localized text with fallback to raw key.

        Args:
            loc_key: Full localisation key.

        Returns:
            Localized text or raw key as fallback.
        """
        text = self.lookup(loc_key)
        return text if text else loc_key

    # -------------------------------------------------------------------------
    # High-Level Accessors
    # -------------------------------------------------------------------------

    def get_faction_name(self, faction_key: str) -> str:
        """Get localized faction name.

        Args:
            faction_key: Faction key from database.

        Returns:
            Localized name or faction_key as fallback.
        """
        loc_key = self.build_faction_key(faction_key)
        return self.get_text(loc_key)

    def get_region_name(self, region_key: str) -> str:
        """Get localized region name.

        Args:
            region_key: Region key from database.

        Returns:
            Localized name or region_key as fallback.
        """
        loc_key = self.build_region_key(region_key)
        return self.get_text(loc_key)

    def get_province_name(self, province_key: str) -> str:
        """Get localized province name.

        Args:
            province_key: Province key from database.

        Returns:
            Localized name or province_key as fallback.
        """
        loc_key = self.build_province_key(province_key)
        return self.get_text(loc_key)

    def get_unit_name(self, unit_key: str) -> str:
        """Get localized unit name.

        Args:
            unit_key: Unit key from database.

        Returns:
            Localized name or unit_key as fallback.
        """
        loc_key = self.build_unit_key(unit_key)
        return self.get_text(loc_key)

    # -------------------------------------------------------------------------
    # Cache Management
    # -------------------------------------------------------------------------

    def clear_cache(self) -> None:
        """Clear the localisation cache."""
        self._cache.clear()

    def preload_keys(self, keys: list[str]) -> None:
        """Preload multiple keys into cache.

        Args:
            keys: List of localisation keys to preload.
        """
        for key in keys:
            self.lookup(key)

    # -------------------------------------------------------------------------
    # Debug / Diagnostic
    # -------------------------------------------------------------------------

    def get_status(self) -> dict:
        """Get localisation service status for debugging.

        Returns:
            Dict with status info (db_path, language, cache_size, etc.).
        """
        return {
            "language": self.language,
            "loc_db_path": str(self.loc_db) if self.loc_db else None,
            "loc_db_exists": self.loc_db.exists() if self.loc_db else False,
            "cache_size": len(self._cache),
        }
