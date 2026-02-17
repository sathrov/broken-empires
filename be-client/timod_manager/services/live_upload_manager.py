"""Live upload manager for automatic campaign sharing.

Orchestrates watcher, snapshot monitoring, and automatic uploads to Live World.
"""

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

from .api_client import ApiClient, CampaignInfo, SyncResult
from .cli_wrapper import DatabaseScanner, PipelineCLI
from .session_manager import SessionManager
from .sync_manager import SyncManager


class LiveUploadState(Enum):
    """State of the live upload manager."""
    IDLE = "idle"           # Not started
    STARTING = "starting"   # Initializing (watcher, campaign resolution)
    ACTIVE = "active"       # Running and monitoring for snapshots
    UPLOADING = "uploading" # Currently uploading a snapshot
    PAUSED = "paused"       # Paused (user action or error)
    ERROR = "error"         # Stopped due to error


@dataclass
class LiveUploadStatus:
    """Current status of live upload."""
    state: LiveUploadState
    last_upload_time: Optional[datetime] = None
    last_upload_turn: Optional[int] = None
    campaign_id: Optional[str] = None
    campaign_name: Optional[str] = None
    share_code: Optional[str] = None
    error_message: Optional[str] = None
    watcher_running: bool = False


# Callback signature: (status: LiveUploadStatus) -> None
StatusCallback = Callable[[LiveUploadStatus], None]


class LiveUploadManager:
    """Manages automatic upload of snapshots to Live World.

    Lifecycle:
    1. start() - starts watcher, resolves/creates live campaign, begins monitoring
    2. Monitoring loop detects new snapshots and uploads them
    3. stop() - stops monitoring and optionally the watcher
    """

    POLL_INTERVAL_MS = 3000  # Check for new snapshots every 3 seconds
    UPLOAD_DELAY_MS = 1500   # Delay before upload after detecting new snapshot
    LIVE_CAMPAIGN_NAME = "Live-World"
    GAME_VERSION = "TW3"  # Default game version for live campaigns

    def __init__(
        self,
        api_client: ApiClient,
        session_manager: SessionManager,
        cli: PipelineCLI,
        scanner: DatabaseScanner,
        sync_manager: SyncManager,
        tk_root=None,
    ):
        """Initialize live upload manager.

        Args:
            api_client: API client for server communication.
            session_manager: Session manager for auth tokens.
            cli: Pipeline CLI wrapper for watcher control.
            scanner: Database scanner for snapshot detection.
            sync_manager: Sync manager for writing server IDs.
            tk_root: Tkinter root for scheduling (required for polling).
        """
        self.api_client = api_client
        self.session_manager = session_manager
        self.cli = cli
        self.scanner = scanner
        self.sync_manager = sync_manager
        self.tk_root = tk_root

        self._state = LiveUploadState.IDLE
        self._live_campaign: Optional[CampaignInfo] = None
        self._last_upload_time: Optional[datetime] = None
        self._last_upload_turn: Optional[int] = None
        self._last_known_turns: dict[str, int] = {}  # {campaign_id: last_turn}
        self._error_message: Optional[str] = None
        self._poll_job: Optional[str] = None
        self._callbacks: list[StatusCallback] = []

    def add_callback(self, callback: StatusCallback) -> None:
        """Add callback to be notified of status changes.

        Args:
            callback: Function called with LiveUploadStatus on state change.
        """
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback: StatusCallback) -> None:
        """Remove a callback.

        Args:
            callback: Callback to remove.
        """
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self) -> None:
        """Notify all callbacks of current status."""
        status = self.get_status()
        for callback in self._callbacks:
            try:
                callback(status)
            except Exception:
                pass  # Don't let callback errors break the manager

    def get_status(self) -> LiveUploadStatus:
        """Get current status.

        Returns:
            LiveUploadStatus with current state and metadata.
        """
        return LiveUploadStatus(
            state=self._state,
            last_upload_time=self._last_upload_time,
            last_upload_turn=self._last_upload_turn,
            campaign_id=self._live_campaign.id if self._live_campaign else None,
            campaign_name=self._live_campaign.name if self._live_campaign else None,
            share_code=self._live_campaign.share_code if self._live_campaign else None,
            error_message=self._error_message,
            watcher_running=self.cli.is_running(),
        )

    def is_active(self) -> bool:
        """Check if live upload is active (running or uploading).

        Returns:
            True if actively monitoring/uploading.
        """
        return self._state in (
            LiveUploadState.STARTING,
            LiveUploadState.ACTIVE,
            LiveUploadState.UPLOADING,
        )

    def start(self) -> bool:
        """Start the live upload flow.

        Starts watcher, resolves/creates live campaign, begins monitoring.

        Returns:
            True if started successfully, False on error.
        """
        if self.is_active():
            return True  # Already running

        if self.tk_root is None:
            self._set_error("Internal error: tk_root not set")
            return False

        # Check auth
        if not self.session_manager.is_logged_in():
            self._set_error("Not logged in")
            return False

        self._set_state(LiveUploadState.STARTING)
        self._error_message = None

        # Capture baseline BEFORE starting watcher so any snapshot produced
        # after the watcher starts will be detected as new by the polling loop.
        # Without this, a snapshot arriving during _resolve_live_campaign()
        # could be silently absorbed into the baseline and never uploaded.
        latest = self.scanner.get_latest_campaign()
        if latest:
            campaign_id = latest["id"]
            self._last_known_turns[campaign_id] = latest["last_turn"]

        # Start watcher if not running
        if not self.cli.is_running():
            if not self.cli.start_watcher(mode="custom_campaign"):
                self._set_error(f"Failed to start watcher: {self.cli.last_error}")
                return False

        # Resolve or create live campaign
        if not self._resolve_live_campaign():
            return False

        # Start polling loop
        self._set_state(LiveUploadState.ACTIVE)
        self._schedule_poll()

        return True

    def stop(self, stop_watcher: bool = False) -> None:
        """Stop the live upload flow.

        Args:
            stop_watcher: If True, also stop the pipeline watcher.
        """
        # Cancel polling
        if self._poll_job is not None:
            self.tk_root.after_cancel(self._poll_job)
            self._poll_job = None

        # Optionally stop watcher
        if stop_watcher and self.cli.is_running():
            self.cli.stop_watcher()

        self._set_state(LiveUploadState.PAUSED)

    def _set_state(self, state: LiveUploadState) -> None:
        """Set state and notify callbacks."""
        self._state = state
        self._notify_callbacks()

    def _set_error(self, message: str) -> None:
        """Set error state with message."""
        self._error_message = message
        self._state = LiveUploadState.ERROR
        self._notify_callbacks()

    def _handle_upload_error(self, error: str) -> None:
        """Handle an upload error resiliently.

        Logs the error, stores the message for UI display, and transitions
        back to ACTIVE state so the next snapshot can still be uploaded.
        The failed snapshot's turn is assumed to be already marked in
        _last_known_turns by the caller to prevent retry.

        Args:
            error: Human-readable error description.
        """
        logger.warning("Upload error (will continue watching): %s", error)
        self._error_message = error
        self._recover_to_active()

    def _recover_to_active(self) -> None:
        """Transition back to ACTIVE state and resume polling.

        Used after a non-fatal error during upload to keep the manager alive.
        Preserves any error_message already set so the UI can display it.
        """
        self._set_state(LiveUploadState.ACTIVE)
        self._schedule_poll()

    def _resolve_live_campaign(self) -> bool:
        """Resolve or create the live campaign.

        Returns:
            True if live campaign is ready, False on error.
        """
        token = self.session_manager.get_access_token()
        if not token:
            self._set_error("Authentication expired")
            return False

        # Try to find existing live campaign
        self._live_campaign = self.api_client.get_live_campaign(token)

        if self._live_campaign:
            return True

        # Create new live campaign
        self._live_campaign = self.api_client.create_campaign(
            access_token=token,
            name=self.LIVE_CAMPAIGN_NAME,
            game_version=self.GAME_VERSION,
            is_live=True,
        )

        if self._live_campaign is None:
            self._set_error(
                f"Failed to create live world: {self.api_client.last_error}"
            )
            return False

        return True

    def _schedule_poll(self) -> None:
        """Schedule next poll iteration."""
        if self.tk_root and self._state == LiveUploadState.ACTIVE:
            self._poll_job = self.tk_root.after(
                self.POLL_INTERVAL_MS,
                self._poll_for_snapshots,
            )

    def _poll_for_snapshots(self) -> None:
        """Poll for new snapshots and upload if found."""
        if self._state != LiveUploadState.ACTIVE:
            return

        # Check if watcher still running
        if not self.cli.is_running():
            self._set_error("Watcher stopped unexpectedly")
            return

        # Check for new snapshot
        latest = self.scanner.get_latest_campaign()

        if latest is None:
            # No snapshots yet
            self._schedule_poll()
            return

        campaign_id = latest["id"]
        current_turn = latest["last_turn"]
        last_known = self._last_known_turns.get(campaign_id, 0)

        # Check if this is a new turn for THIS campaign
        if current_turn > last_known:
            # New snapshot detected - delay before upload to let pipeline finalize
            self.tk_root.after(
                self.UPLOAD_DELAY_MS,
                lambda: self._upload_snapshot(latest),
            )
        else:
            # No new snapshot, continue polling
            self._schedule_poll()

    def _is_valid_sqlite(self, db_path: Path) -> bool:
        """Check if file is a valid SQLite database.

        Args:
            db_path: Path to database file.

        Returns:
            True if valid SQLite with expected tables, False otherwise.
        """
        try:
            conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            try:
                # Check for required table
                cursor = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='_metadata'"
                )
                return cursor.fetchone() is not None
            finally:
                conn.close()
        except sqlite3.Error:
            return False

    def _upload_snapshot(self, campaign_data: dict) -> None:
        """Upload the latest snapshot.

        Args:
            campaign_data: Campaign data from scanner with 'id', 'last_turn', etc.
        """
        self._set_state(LiveUploadState.UPLOADING)

        # Build path to latest snapshot
        campaign_id = campaign_data["id"]
        turn = campaign_data["last_turn"]
        db_filename = f"timod_{campaign_id}_turn_{turn}.db"
        db_path = self.scanner.database_dir / db_filename

        if not db_path.exists():
            # File missing — skip this turn and keep watching
            self._last_known_turns[campaign_id] = turn
            self._handle_upload_error(f"Snapshot file not found: {db_filename}")
            return

        # Validate SQLite file before upload (defense against race condition)
        if not self._is_valid_sqlite(db_path):
            # File not ready yet, retry on next poll
            self._set_state(LiveUploadState.ACTIVE)
            self._schedule_poll()
            return

        # Get token
        token = self.session_manager.get_access_token()
        if not token:
            # Auth expired — skip this turn, user may re-login before next
            self._last_known_turns[campaign_id] = turn
            self._handle_upload_error("Authentication expired")
            return

        # Ensure we have a live campaign
        if self._live_campaign is None:
            if not self._resolve_live_campaign():
                # Campaign resolution failed — skip this turn and keep watching.
                # _resolve_live_campaign already set the error message via _set_error,
                # but we need to recover to ACTIVE state.
                self._last_known_turns[campaign_id] = turn
                self._recover_to_active()
                return

        # Upload
        result = self.api_client.sync_campaign(
            access_token=token,
            campaign_id=self._live_campaign.id,
            db_path=db_path,
        )

        if result.success:
            self._last_upload_time = datetime.now()
            self._last_upload_turn = turn
            self._last_known_turns[campaign_id] = turn
            self._error_message = None  # Clear any previous error on success

            # Write server campaign ID to local db for future reference
            self.sync_manager.write_server_id(db_path, self._live_campaign.id)

            # Refresh campaign info to get share_code if not yet available
            if not self._live_campaign.share_code:
                self.refresh_campaign_info()

            self._set_state(LiveUploadState.ACTIVE)
            self._schedule_poll()
        else:
            # Upload failed — log and notify UI but stay active for next snapshot.
            # Mark this turn as "seen" so we don't retry the same failed snapshot.
            error = result.error or "Upload failed"
            self._last_known_turns[campaign_id] = turn
            self._handle_upload_error(error)

    def refresh_campaign_info(self) -> bool:
        """Refresh live campaign info from server.

        Useful to get updated share_code after first upload.

        Returns:
            True if refreshed successfully.
        """
        if self._live_campaign is None:
            return False

        token = self.session_manager.get_access_token()
        if not token:
            return False

        # Fetch campaign details to get share_code
        updated = self.api_client.get_campaign(token, self._live_campaign.id)
        if updated:
            self._live_campaign = updated
            self._notify_callbacks()
            return True

        return False
