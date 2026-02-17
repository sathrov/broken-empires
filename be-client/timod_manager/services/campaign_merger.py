"""Campaign merger service.

Merges local and online campaigns into a unified list with source labels.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .api_client import CampaignInfo
from .db_reader import DatabaseReader
from .sync_manager import SyncManager


@dataclass
class MergedCampaign:
    """Unified campaign representation from local and/or online sources."""

    local_id: Optional[str]  # e.g., "camp_20260119_130628"
    server_id: Optional[str]  # UUID from server
    name: str  # Display name
    source: str  # "Local-only" | "Online-only" | "Both"
    local_turn: Optional[int]  # Latest local turn
    online_turn: Optional[int]  # Server active turn (turn_count)
    is_public: bool
    updated_at: Optional[str]
    db_path: Optional[Path]  # Path to latest local .db


class CampaignMerger:
    """Merges local and online campaigns."""

    SOURCE_LOCAL = "Local-only"
    SOURCE_ONLINE = "Online-only"
    SOURCE_BOTH = "Both"

    def __init__(self, db_reader: DatabaseReader):
        """Initialize campaign merger.

        Args:
            db_reader: DatabaseReader instance for local campaign access.
        """
        self.db_reader = db_reader
        self.sync_manager = SyncManager()

    def merge(
        self,
        online_campaigns: list[CampaignInfo],
    ) -> list[MergedCampaign]:
        """Merge local and online campaigns into unified list.

        Args:
            online_campaigns: List of CampaignInfo from server.

        Returns:
            List of MergedCampaign with source labels.
        """
        result = []
        matched_server_ids = set()

        # Get local campaigns
        local_campaigns = self.db_reader.list_campaigns()

        # Process local campaigns
        for local in local_campaigns:
            local_id = local["id"]
            db_path = self.db_reader.get_latest_db_path(local_id)
            server_id = None

            # Check if this local campaign has a server_id
            if db_path:
                server_id = self.sync_manager.read_server_id(db_path)

            # Find matching online campaign
            online_match = None
            if server_id:
                for online in online_campaigns:
                    if online.id == server_id:
                        online_match = online
                        matched_server_ids.add(server_id)
                        break

            if online_match:
                # Both local and online
                result.append(MergedCampaign(
                    local_id=local_id,
                    server_id=server_id,
                    name=online_match.name,
                    source=self.SOURCE_BOTH,
                    local_turn=local["last_turn"],
                    online_turn=online_match.turn_count,
                    is_public=online_match.is_public,
                    updated_at=online_match.updated_at,
                    db_path=db_path,
                ))
            else:
                # Local-only
                result.append(MergedCampaign(
                    local_id=local_id,
                    server_id=server_id,
                    name=local_id,
                    source=self.SOURCE_LOCAL,
                    local_turn=local["last_turn"],
                    online_turn=None,
                    is_public=False,
                    updated_at=None,
                    db_path=db_path,
                ))

        # Add online-only campaigns (not matched to any local)
        for online in online_campaigns:
            if online.id not in matched_server_ids:
                result.append(MergedCampaign(
                    local_id=None,
                    server_id=online.id,
                    name=online.name,
                    source=self.SOURCE_ONLINE,
                    local_turn=None,
                    online_turn=online.turn_count,
                    is_public=online.is_public,
                    updated_at=online.updated_at,
                    db_path=None,
                ))

        # Sort by updated_at (most recent first), then by name
        result.sort(
            key=lambda c: (c.updated_at or "", c.name),
            reverse=True,
        )

        return result

    def get_local_only(
        self, online_campaigns: list[CampaignInfo]
    ) -> list[MergedCampaign]:
        """Get only local-only campaigns.

        Args:
            online_campaigns: List of CampaignInfo from server.

        Returns:
            List of MergedCampaign with source="Local-only".
        """
        merged = self.merge(online_campaigns)
        return [c for c in merged if c.source == self.SOURCE_LOCAL]

    def get_publishable(
        self, online_campaigns: list[CampaignInfo]
    ) -> list[MergedCampaign]:
        """Get campaigns that can be published (local-only or both).

        Args:
            online_campaigns: List of CampaignInfo from server.

        Returns:
            List of MergedCampaign that have local data.
        """
        merged = self.merge(online_campaigns)
        return [c for c in merged if c.db_path is not None]
