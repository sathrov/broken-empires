"""Custom campaign manager for downloading and initializing custom campaigns.

Handles the flow: validate share code → download snapshot → save config → initialize.
"""

import json
import logging
import threading
from dataclasses import dataclass, asdict
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

from .api_client import ApiClient, PublicCampaignInfo, DownloadResult
from .cli_wrapper import PipelineCLI

logger = logging.getLogger(__name__)


class CustomCampaignState(Enum):
    """State of the custom campaign manager."""
    IDLE = "idle"               # No campaign loaded
    VALIDATING = "validating"   # Validating share code
    DOWNLOADING = "downloading" # Downloading snapshot
    READY = "ready"             # Campaign downloaded, ready to configure/initialize
    INITIALIZING = "initializing"  # Running pipeline CLI
    DONE = "done"               # Successfully initialized
    ERROR = "error"             # Error occurred


@dataclass
class CustomCampaignConfig:
    """Configuration parameters for custom campaign initialization."""
    starting_money_bonus: int = 10000
    player_position: str = "custom"  # "classic" | "custom"
    keep_building_levels: bool = True
    minor_city_level: int = 1  # 1-3, used if keep_building_levels=False
    major_city_level: int = 2  # 1-5
    capital_level: int = 3     # 1-5
    dead_factions: str = "stay_dead"  # "stay_dead" | "respawn"

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)

    def to_json(self) -> str:
        """Convert to JSON string."""
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "CustomCampaignConfig":
        """Create from dictionary."""
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class CustomCampaignStatus:
    """Current status of custom campaign flow."""
    state: CustomCampaignState
    campaign_info: Optional[PublicCampaignInfo] = None
    config: Optional[CustomCampaignConfig] = None
    error_message: Optional[str] = None
    db_path: Optional[Path] = None


# Callback signature: (status: CustomCampaignStatus) -> None
StatusCallback = Callable[[CustomCampaignStatus], None]


class CustomCampaignManager:
    """Manages custom campaign download and initialization flow.

    Flow:
    1. validate_code() - Validate share code and fetch campaign info
    2. download() - Download snapshot to next_custom_campaign.db
    3. initialize() - Save config and run pipeline CLI
    """

    DB_FILENAME = "next_custom_campaign.db"
    CONFIG_FILENAME = "next_custom_start_config.json"

    def __init__(
        self,
        api_client: ApiClient,
        cli: PipelineCLI,
        database_dir: Path,
    ):
        """Initialize custom campaign manager.

        Args:
            api_client: API client for server communication.
            cli: Pipeline CLI wrapper.
            database_dir: Directory to store downloaded .db file.
        """
        self.api_client = api_client
        self.cli = cli
        self.database_dir = database_dir

        self._state = CustomCampaignState.IDLE
        self._campaign_info: Optional[PublicCampaignInfo] = None
        self._config = CustomCampaignConfig()
        self._error_message: Optional[str] = None
        self._callbacks: list[StatusCallback] = []
        self._worker_thread: Optional[threading.Thread] = None

    @property
    def db_path(self) -> Path:
        """Get path to the custom campaign database file."""
        return self.database_dir / self.DB_FILENAME

    @property
    def config_path(self) -> Path:
        """Get path to the config JSON file."""
        return self.database_dir / self.CONFIG_FILENAME

    def add_callback(self, callback: StatusCallback) -> None:
        """Add callback to be notified of status changes."""
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback: StatusCallback) -> None:
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify_callbacks(self) -> None:
        """Notify all callbacks of current status."""
        status = self.get_status()
        for callback in self._callbacks:
            try:
                callback(status)
            except Exception:
                pass

    def get_status(self) -> CustomCampaignStatus:
        """Get current status."""
        return CustomCampaignStatus(
            state=self._state,
            campaign_info=self._campaign_info,
            config=self._config,
            error_message=self._error_message,
            db_path=self.db_path if self._state in (
                CustomCampaignState.READY,
                CustomCampaignState.DONE,
            ) else None,
        )

    def get_config(self) -> CustomCampaignConfig:
        """Get current configuration."""
        return self._config

    def set_config(self, config: CustomCampaignConfig) -> None:
        """Update configuration."""
        self._config = config
        self._notify_callbacks()

    def reset(self) -> None:
        """Reset to idle state."""
        self._state = CustomCampaignState.IDLE
        self._campaign_info = None
        self._config = CustomCampaignConfig()
        self._error_message = None
        self._notify_callbacks()

    def _set_state(self, state: CustomCampaignState) -> None:
        """Set state and notify callbacks."""
        self._state = state
        self._notify_callbacks()

    def _set_error(self, message: str) -> None:
        """Set error state with message."""
        self._error_message = message
        self._state = CustomCampaignState.ERROR
        self._notify_callbacks()

    def validate_code(self, share_code: str) -> bool:
        """Validate share code and fetch campaign info.

        Args:
            share_code: Campaign share code to validate.

        Returns:
            True if valid, False otherwise.
        """
        self._error_message = None
        self._set_state(CustomCampaignState.VALIDATING)

        # Clean up share code (remove spaces, lowercase)
        share_code = share_code.strip().lower()

        if not share_code:
            self._set_error("Please enter a share code")
            return False

        # Fetch campaign info
        campaign_info = self.api_client.get_public_campaign(share_code)

        if campaign_info is None:
            error = self.api_client.last_error or "Invalid share code"
            self._set_error(error)
            return False

        self._campaign_info = campaign_info
        self._set_state(CustomCampaignState.IDLE)  # Back to idle, ready for download
        self._notify_callbacks()
        return True

    def download(self) -> bool:
        """Download the campaign snapshot.

        Returns:
            True if download successful, False otherwise.
        """
        if self._campaign_info is None:
            self._set_error("No campaign selected")
            return False

        self._error_message = None
        self._set_state(CustomCampaignState.DOWNLOADING)

        # Get available turns
        turns_info = self.api_client.get_public_turns(self._campaign_info.share_code)

        if turns_info is None:
            error = self.api_client.last_error or "Failed to get campaign turns"
            self._set_error(error)
            return False

        latest_turn = turns_info.get("latest")
        if latest_turn is None:
            self._set_error("No turns available for this campaign")
            return False

        # Ensure database directory exists
        self.database_dir.mkdir(parents=True, exist_ok=True)

        # Download to next_custom_campaign.db (overwrites existing)
        result = self.api_client.download_public_snapshot(
            share_code=self._campaign_info.share_code,
            turn=latest_turn,
            dest_path=self.db_path,
        )

        if not result.success:
            self._set_error(result.error or "Download failed")
            return False

        self._set_state(CustomCampaignState.READY)
        return True

    def validate_and_download(self, share_code: str) -> None:
        """Validate code and download in a background thread.

        Transitions to VALIDATING immediately and runs the network I/O
        (validation + download) in a daemon thread. Status updates are
        delivered via callbacks (thread-safe when view uses after()).

        Args:
            share_code: Campaign share code.
        """
        self._error_message = None
        self._set_state(CustomCampaignState.VALIDATING)

        self._worker_thread = threading.Thread(
            target=self._run_validate_and_download,
            args=(share_code,),
            daemon=True,
        )
        self._worker_thread.start()

    def _run_validate_and_download(self, share_code: str) -> None:
        """Background worker: validate share code then download snapshot."""
        try:
            if not self.validate_code(share_code):
                return
            self.download()
        except Exception as e:
            logger.exception("validate_and_download worker error")
            self._set_error(f"Unexpected error: {e}")

    def initialize(self) -> None:
        """Initialize the custom campaign via pipeline CLI.

        Validates preconditions, transitions to INITIALIZING, then runs
        the config save + CLI call in a background daemon thread.
        Status updates are delivered via callbacks.
        """
        if self._state != CustomCampaignState.READY:
            self._set_error("Campaign not ready for initialization")
            return

        if not self.db_path.exists():
            self._set_error("Campaign database file not found")
            return

        self._error_message = None
        self._set_state(CustomCampaignState.INITIALIZING)

        self._worker_thread = threading.Thread(
            target=self._run_initialize,
            daemon=True,
        )
        self._worker_thread.start()

    def _run_initialize(self) -> None:
        """Background worker: save config JSON and run pipeline CLI."""
        try:
            # Save config JSON
            try:
                with open(self.config_path, "w", encoding="utf-8") as f:
                    f.write(self._config.to_json())
            except IOError as e:
                self._set_error(f"Failed to save config: {e}")
                return

            # Call pipeline CLI
            success = self.cli.prepare_custom_campaign(
                db_path=self.db_path,
                config_path=self.config_path,
            )

            if not success:
                error = self.cli.last_error or "Initialization failed"
                self._set_error(error)
                return

            self._set_state(CustomCampaignState.DONE)

        except Exception as e:
            logger.exception("Initialize worker error")
            self._set_error(f"Unexpected error: {e}")
