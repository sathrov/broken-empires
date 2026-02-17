"""Auto-update manager for TiMod Manager.

Handles version checking, downloading, extracting, applying updates,
and restarting the application.
"""

import logging
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

from .api_client import ApiClient, DownloadResult, VersionInfo

logger = logging.getLogger(__name__)


class UpdateState(Enum):
    """State of the update manager."""
    IDLE = "idle"
    CHECKING = "checking"
    UP_TO_DATE = "up_to_date"
    UPDATE_AVAILABLE = "update_available"
    DOWNLOADING = "downloading"
    EXTRACTING = "extracting"
    READY_TO_APPLY = "ready_to_apply"
    APPLYING = "applying"
    DONE = "done"
    ERROR = "error"


@dataclass
class UpdateStatus:
    """Current status of the update process."""
    state: UpdateState
    current_version: Optional[int] = None
    server_info: Optional[VersionInfo] = None
    progress_pct: float = 0.0
    error_message: Optional[str] = None


# Callback signature: (status: UpdateStatus) -> None
StatusCallback = Callable[[UpdateStatus], None]


class UpdateManager:
    """Manages auto-update lifecycle: check, download, extract, apply, restart.

    Uses the same callback/state pattern as LiveUploadManager.
    """

    STAGING_DIR_NAME = "timod_update"
    CONFIG_EXCLUSIONS = [
        "config.master.ini",
        "config.ini",
        ".timod_session",
    ]

    # Extensions that may be locked by the OS while the process runs.
    # These files are renamed to .old instead of being overwritten directly.
    LOCKED_EXTENSIONS = {".exe", ".dll", ".pyd"}

    # Common Steam install locations for TW:WH3
    _COMMON_GAME_PATHS = [
        r"C:\Program Files (x86)\Steam\steamapps\common\Total War WARHAMMER III",
        r"C:\Program Files\Steam\steamapps\common\Total War WARHAMMER III",
        r"D:\SteamLibrary\steamapps\common\Total War WARHAMMER III",
        r"D:\Steam\steamapps\common\Total War WARHAMMER III",
    ]

    def __init__(
        self,
        api_client: ApiClient,
        config,
        tk_root=None,
    ):
        """Initialize update manager.

        Args:
            api_client: API client for server communication.
            config: Application configuration (has project_root, game_root,
                    installed_timod_version properties).
            tk_root: Tkinter root for scheduling UI updates.
        """
        self.api_client = api_client
        self.config = config
        self.tk_root = tk_root

        self._state = UpdateState.IDLE
        self._server_info: Optional[VersionInfo] = None
        self._error_message: Optional[str] = None
        self._progress_pct: float = 0.0
        self._download_thread: Optional[threading.Thread] = None
        self._callbacks: list[StatusCallback] = []
        self._last_progress_notify: float = 0.0
        self._last_progress_pct: float = 0.0

    # -------------------------------------------------------------------------
    # Callback management (same pattern as LiveUploadManager)
    # -------------------------------------------------------------------------

    def add_callback(self, callback: StatusCallback) -> None:
        """Add callback to be notified of status changes.

        Args:
            callback: Function called with UpdateStatus on state change.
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

    def get_status(self) -> UpdateStatus:
        """Get current status.

        Returns:
            UpdateStatus with current state and metadata.
        """
        return UpdateStatus(
            state=self._state,
            current_version=self.config.installed_timod_version,
            server_info=self._server_info,
            progress_pct=self._progress_pct,
            error_message=self._error_message,
        )

    # -------------------------------------------------------------------------
    # Properties
    # -------------------------------------------------------------------------

    @property
    def staging_dir(self) -> Path:
        """Staging directory in system temp."""
        return Path(tempfile.gettempdir()) / self.STAGING_DIR_NAME

    @property
    def extracted_dir(self) -> Path:
        """Directory for extracted zip contents."""
        return self.staging_dir / "extracted"

    @property
    def backup_dir(self) -> Path:
        """Directory for backup of current files."""
        return self.staging_dir / "backup"

    @property
    def zip_path(self) -> Path:
        """Path to downloaded zip file."""
        return self.staging_dir / "timod_update.zip"

    # -------------------------------------------------------------------------
    # State management
    # -------------------------------------------------------------------------

    def _set_state(self, state: UpdateState) -> None:
        """Set state and notify callbacks."""
        self._state = state
        self._notify_callbacks()

    def _set_error(self, message: str) -> None:
        """Set error state with message."""
        self._error_message = message
        self._state = UpdateState.ERROR
        self._notify_callbacks()

    # -------------------------------------------------------------------------
    # Version check
    # -------------------------------------------------------------------------

    def check_for_update(self) -> None:
        """Check for update (designed to be called from tk.after).

        Non-blocking via root.after pattern for the API call itself.
        On result, transitions to UPDATE_AVAILABLE or UP_TO_DATE.
        Silent on failure (stays IDLE).
        """
        self._set_state(UpdateState.CHECKING)

        version_info = self.api_client.get_client_version()

        if version_info is None:
            # Network error or server unavailable -- silent failure
            self._state = UpdateState.IDLE
            return

        installed = self.config.installed_timod_version
        if installed is None:
            installed = 0

        if version_info.latest_version > installed:
            self._server_info = version_info
            self._set_state(UpdateState.UPDATE_AVAILABLE)
        else:
            self._set_state(UpdateState.UP_TO_DATE)

    # -------------------------------------------------------------------------
    # Download
    # -------------------------------------------------------------------------

    def start_download(self) -> bool:
        """Start downloading the update package in a background thread.

        Returns:
            True if download started, False if wrong state.
        """
        if self._state != UpdateState.UPDATE_AVAILABLE:
            return False

        # Clean staging dir
        shutil.rmtree(self.staging_dir, ignore_errors=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)

        # Reset progress
        self._progress_pct = 0.0
        self._last_progress_notify = 0.0
        self._last_progress_pct = 0.0
        self._error_message = None
        self._set_state(UpdateState.DOWNLOADING)

        # Start background download thread
        self._download_thread = threading.Thread(
            target=self._download_worker, daemon=True
        )
        self._download_thread.start()

        return True

    def _download_worker(self) -> None:
        """Background thread: download zip, validate, extract."""
        try:
            result = self.api_client.download_client_package(
                version=str(self._server_info.latest_version),
                dest_path=self.zip_path,
                progress_callback=self._on_download_progress,
            )

            if not result.success:
                if self.tk_root:
                    self.tk_root.after(0, lambda: self._set_error(result.error))
                return

            # Transition to EXTRACTING
            if self.tk_root:
                self.tk_root.after(0, lambda: self._set_state(UpdateState.EXTRACTING))

            # Extract and validate
            if self._extract_and_validate():
                if self.tk_root:
                    self.tk_root.after(
                        0, lambda: self._set_state(UpdateState.READY_TO_APPLY)
                    )
            # Error already set by _extract_and_validate if failed

        except Exception as e:
            logger.exception("Download worker error")
            if self.tk_root:
                self.tk_root.after(
                    0, lambda: self._set_error(f"Download failed: {str(e)}")
                )

    def _on_download_progress(self, bytes_downloaded: int, total_bytes: int) -> None:
        """Handle download progress update from API client.

        Throttled to avoid flooding the UI: notifies every 100ms or every 2% change.

        Args:
            bytes_downloaded: Bytes downloaded so far.
            total_bytes: Total bytes (0 if unknown).
        """
        if total_bytes > 0:
            pct = min(100.0, (bytes_downloaded / total_bytes) * 100.0)
        else:
            # Unknown total: pulse between 0-90 based on downloaded bytes
            pct = min(90.0, bytes_downloaded / (1024 * 1024))  # 1% per MB, cap at 90

        now = time.monotonic()
        pct_change = abs(pct - self._last_progress_pct)
        time_elapsed = now - self._last_progress_notify

        # Throttle: only notify every 100ms or every 2% change
        if time_elapsed >= 0.1 or pct_change >= 2.0:
            self._last_progress_notify = now
            self._last_progress_pct = pct

            if self.tk_root:
                self.tk_root.after(0, lambda p=pct: self._update_progress(p))

    def _update_progress(self, pct: float) -> None:
        """Update progress and notify callbacks (called on main thread).

        Args:
            pct: Progress percentage (0-100).
        """
        self._progress_pct = pct
        self._notify_callbacks()

    # -------------------------------------------------------------------------
    # Extract and validate
    # -------------------------------------------------------------------------

    def _extract_and_validate(self) -> bool:
        """Extract zip and validate structure. Called from download thread.

        Returns:
            True if extraction and validation succeeded.
        """
        try:
            with zipfile.ZipFile(self.zip_path, "r") as zf:
                # Check zip integrity
                bad_file = zf.testzip()
                if bad_file is not None:
                    if self.tk_root:
                        self.tk_root.after(
                            0, lambda: self._set_error(
                                f"Corrupt download: bad file '{bad_file}'"
                            )
                        )
                    return False

                # Extract all to staging
                zf.extractall(self.extracted_dir)

        except zipfile.BadZipFile:
            if self.tk_root:
                self.tk_root.after(
                    0, lambda: self._set_error("Corrupt download: invalid zip file")
                )
            return False
        except Exception as e:
            if self.tk_root:
                self.tk_root.after(
                    0, lambda: self._set_error(f"Extraction failed: {str(e)}")
                )
            return False

        # Validate structure: project/ is required, game_data/ is optional
        project_dir = self.extracted_dir / "project"
        if not project_dir.exists() or not project_dir.is_dir():
            if self.tk_root:
                self.tk_root.after(
                    0, lambda: self._set_error(
                        "Invalid package structure: 'project/' directory missing"
                    )
                )
            return False

        return True

    # -------------------------------------------------------------------------
    # Apply update
    # -------------------------------------------------------------------------

    def apply_update(self) -> bool:
        """Apply the extracted update. Must be called from READY_TO_APPLY state.

        Returns:
            True if apply succeeded and restart is ready.
        """
        if self._state != UpdateState.READY_TO_APPLY:
            return False

        self._set_state(UpdateState.APPLYING)

        project_source = self.extracted_dir / "project"
        project_root = self.config.project_root
        game_data_warning = None

        try:
            # Step 1: Backup current files that will be overwritten
            self._backup_current_files(project_source, project_root)

            # Step 2: Copy project files (excluding config files)
            # Walk manually to handle locked files (.exe, .dll, .pyd)
            for source_file in project_source.rglob("*"):
                if source_file.is_dir():
                    continue

                rel_path = source_file.relative_to(project_source)
                rel_str = str(rel_path).replace("\\", "/")

                # Skip config exclusions
                skip = False
                for exclusion in self.CONFIG_EXCLUSIONS:
                    if rel_str == exclusion or rel_str.startswith(exclusion + "/"):
                        skip = True
                        break
                if skip:
                    continue

                target_file = project_root / rel_path
                target_file.parent.mkdir(parents=True, exist_ok=True)
                self._copy_with_locked_fallback(source_file, target_file)

        except (shutil.Error, OSError) as e:
            logger.exception("Failed to apply project files")
            # Try to rollback
            rollback_ok = self._rollback()
            if rollback_ok:
                self._set_error(
                    f"Update failed and was rolled back: {str(e)}"
                )
            else:
                self._set_error(
                    f"Update failed and rollback also failed. "
                    f"Manual recovery may be needed from: {self.backup_dir}"
                )
            return False

        # Step 3: Copy game_data files (if present and game_root configured)
        game_data_source = self.extracted_dir / "game_data"
        if game_data_source.exists() and game_data_source.is_dir():
            game_root = self.config.game_root
            if game_root and Path(game_root).exists():
                game_data_dest = Path(game_root) / "data"
                try:
                    game_data_dest.mkdir(parents=True, exist_ok=True)
                    shutil.copytree(
                        game_data_source,
                        game_data_dest,
                        dirs_exist_ok=True,
                    )
                except PermissionError:
                    game_data_warning = (
                        f"Update applied but could not copy game files to "
                        f"{game_data_dest}. Permission denied. "
                        f"Please copy manually from {game_data_source} "
                        f"or run as administrator."
                    )
                    logger.warning(game_data_warning)
                except OSError as e:
                    game_data_warning = (
                        f"Update applied but could not copy game files: {str(e)}. "
                        f"You can copy manually from {game_data_source}"
                    )
                    logger.warning(game_data_warning)
            else:
                logger.info(
                    "game_root not configured or does not exist, "
                    "skipping game_data deployment"
                )

        # Step 4: Success
        if game_data_warning:
            self._error_message = game_data_warning
        self._set_state(UpdateState.DONE)
        return True

    def _copy_ignore(self, directory: str, contents: list[str]) -> set[str]:
        """Ignore function for shutil.copytree to skip config files.

        Args:
            directory: Current directory being copied.
            contents: List of names in the directory.

        Returns:
            Set of names to ignore.
        """
        ignored = set()
        project_root = self.config.project_root

        for name in contents:
            full_path = Path(directory) / name
            try:
                rel_path = full_path.relative_to(
                    self.extracted_dir / "project"
                )
                # Check if this relative path matches any exclusion
                rel_str = str(rel_path).replace("\\", "/")
                for exclusion in self.CONFIG_EXCLUSIONS:
                    if rel_str == exclusion or rel_str.startswith(exclusion + "/"):
                        ignored.add(name)
                        break
            except ValueError:
                pass

        return ignored

    def _copy_with_locked_fallback(
        self, source: Path, target: Path
    ) -> None:
        """Copy a file, falling back to rename-to-.old for locked files.

        If the target has a LOCKED_EXTENSIONS suffix and cannot be overwritten
        (e.g. running .exe, loaded .dll), the existing file is renamed to
        ``<name>.old`` and the new file is copied to the original path.

        Args:
            source: Source file path.
            target: Target file path.
        """
        try:
            shutil.copy2(source, target)
        except PermissionError:
            if target.suffix.lower() in self.LOCKED_EXTENSIONS and target.exists():
                old_path = target.with_suffix(target.suffix + ".old")
                # Remove any previous .old leftover
                if old_path.exists():
                    try:
                        old_path.unlink()
                    except OSError:
                        pass
                target.rename(old_path)
                shutil.copy2(source, target)
                logger.info("Renamed locked file %s -> %s", target.name, old_path.name)
            else:
                raise

    def _backup_current_files(self, source_dir: Path, target_dir: Path) -> None:
        """Backup files from target that will be overwritten by source.

        Only backs up files that actually exist and will be overwritten.
        Skips CONFIG_EXCLUSIONS since those are never overwritten.

        Args:
            source_dir: Source directory (extracted project/).
            target_dir: Target directory (project_root).
        """
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        backup_project = self.backup_dir / "project"

        for source_file in source_dir.rglob("*"):
            if source_file.is_dir():
                continue

            rel_path = source_file.relative_to(source_dir)
            rel_str = str(rel_path).replace("\\", "/")

            # Skip config exclusions
            skip = False
            for exclusion in self.CONFIG_EXCLUSIONS:
                if rel_str == exclusion or rel_str.startswith(exclusion + "/"):
                    skip = True
                    break
            if skip:
                continue

            # Only backup if the target file exists
            target_file = target_dir / rel_path
            if target_file.exists():
                backup_file = backup_project / rel_path
                backup_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target_file, backup_file)

    # -------------------------------------------------------------------------
    # Rollback
    # -------------------------------------------------------------------------

    def _rollback(self) -> bool:
        """Restore files from backup after failed apply.

        Returns:
            True if rollback succeeded.
        """
        backup_project = self.backup_dir / "project"
        if not backup_project.exists():
            return True  # Nothing to rollback

        project_root = self.config.project_root

        try:
            for backup_file in backup_project.rglob("*"):
                if backup_file.is_dir():
                    continue

                rel_path = backup_file.relative_to(backup_project)
                target_file = project_root / rel_path
                target_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup_file, target_file)

            return True

        except (shutil.Error, OSError) as e:
            logger.exception("Rollback failed")
            self._set_error(
                f"Rollback failed: {str(e)}. "
                f"Manual recovery needed from: {self.staging_dir}"
            )
            return False

    # -------------------------------------------------------------------------
    # Restart
    # -------------------------------------------------------------------------

    def get_restart_command(self) -> list[str]:
        """Build the command to restart the manager with --post-update flag.

        When frozen, restarts the .exe directly.
        In dev mode, restarts via the Python interpreter.

        Returns:
            Command list suitable for subprocess.Popen.
        """
        if getattr(sys, "frozen", False):
            exe_path = sys.executable
            extra_args = [
                arg for arg in sys.argv[1:] if arg != "--post-update"
            ]
            cmd = [exe_path] + extra_args + ["--post-update"]
        else:
            cmd = [sys.executable] + [
                arg for arg in sys.argv if arg != "--post-update"
            ] + ["--post-update"]
        return cmd

    def restart_app(self) -> None:
        """Launch new process and exit current."""
        cmd = self.get_restart_command()

        # Windows-specific: create detached process
        creation_flags = (
            subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
        subprocess.Popen(cmd, creationflags=creation_flags)

        # Close UI and exit
        if self.tk_root:
            self.tk_root.destroy()
        sys.exit(0)

    # -------------------------------------------------------------------------
    # Cleanup
    # -------------------------------------------------------------------------

    def cleanup_staging(self) -> None:
        """Remove staging directory and clean up .old files from a previous update.

        Called post-update on the newly started process.
        """
        shutil.rmtree(self.staging_dir, ignore_errors=True)
        self._cleanup_old_files()

    def _cleanup_old_files(self) -> None:
        """Remove leftover .old files created during locked-file update.

        Scans the project root (or exe directory when frozen) for files
        with extensions like .exe.old, .dll.old, .pyd.old and deletes them.
        """
        if getattr(sys, "frozen", False):
            scan_dir = Path(sys.executable).parent
        else:
            scan_dir = self.config.project_root

        for ext in self.LOCKED_EXTENSIONS:
            pattern = f"*{ext}.old"
            for old_file in scan_dir.rglob(pattern):
                try:
                    old_file.unlink()
                    logger.info("Cleaned up old file: %s", old_file)
                except OSError as e:
                    logger.warning("Could not remove %s: %s", old_file, e)

    # -------------------------------------------------------------------------
    # Game root auto-detection
    # -------------------------------------------------------------------------

    @staticmethod
    def detect_game_root() -> Optional[Path]:
        """Auto-detect Total War Warhammer III game root.

        Delegates to config.detect_game_root() (shared implementation).
        """
        from ..config import detect_game_root
        return detect_game_root()
