"""CLI wrapper for tw3_pipeline subprocess calls."""

import re
import subprocess
import sys
from pathlib import Path
from typing import Optional


def _get_pipeline_cmd() -> list[str]:
    """Return the base command to invoke the tw3_pipeline CLI.

    When frozen by PyInstaller, uses be_cli.exe next to the running executable.
    In dev mode, uses the current Python interpreter with -m tw3_pipeline.

    Returns:
        Command list suitable for subprocess calls.
    """
    if getattr(sys, "frozen", False):
        cli_exe = Path(sys.executable).parent / "be_cli.exe"
        return [str(cli_exe)]
    return [sys.executable, "-m", "tw3_pipeline"]


class PipelineCLI:
    """Wrapper for tw3_pipeline CLI commands."""

    LOG_FILE_NAME = "watcher_session.log"

    def __init__(self, project_root: Path):
        """Initialize CLI wrapper.

        Args:
            project_root: Path to project root (where python -m tw3_pipeline runs).
        """
        self.project_root = project_root
        self._process: Optional[subprocess.Popen] = None
        self._last_error: Optional[str] = None
        self._last_log_position: int = 0  # Track read position in log file
        self._log_handle = None  # File handle for watcher stdout redirect

    @property
    def log_file_path(self) -> Path:
        """Get path to watcher log file."""
        if getattr(sys, "frozen", False):
            return self.project_root / "logs" / self.LOG_FILE_NAME
        return self.project_root / "tw3_pipeline" / "logs" / self.LOG_FILE_NAME

    @property
    def last_error(self) -> Optional[str]:
        """Get the last error message."""
        return self._last_error

    def start_watcher(
        self,
        campaign_id: str = None,
        no_purge: bool = False,
        verbose: bool = False,
        mode: str = None,
    ) -> bool:
        """Start the watcher process in background.

        Args:
            campaign_id: Optional campaign ID to force.
            no_purge: If True, don't delete turn folders after import.
            verbose: If True, show detailed output.
            mode: Pipeline mode (e.g. "custom_campaign"). None = default.

        Returns:
            True if watcher started successfully.
        """
        self._last_error = None

        if self.is_running():
            self._last_error = "Watcher already running"
            return False

        # Ensure logs directory exists
        log_dir = self.log_file_path.parent
        log_dir.mkdir(parents=True, exist_ok=True)

        # Clear previous log file (ignore if locked by another process)
        if self.log_file_path.exists():
            try:
                self.log_file_path.unlink()
            except PermissionError:
                pass  # File locked, will be appended to
        self._last_log_position = 0

        cmd = _get_pipeline_cmd() + ["watch"]
        cmd.extend(["--log-file", str(self.log_file_path)])
        if campaign_id:
            cmd.extend(["--campaign", campaign_id])
        if no_purge:
            cmd.append("--no-purge")
        if verbose:
            cmd.append("--verbose")
        if mode:
            cmd.extend(["--mode", mode])

        try:
            # Redirect stdout/stderr to the log file so:
            # - Early errors (before watcher's own log handler) are captured
            # - No PIPE buffer to fill up and block the long-running process
            log_dir = self.log_file_path.parent
            log_dir.mkdir(parents=True, exist_ok=True)
            self._log_handle = open(self.log_file_path, "w", encoding="utf-8")

            self._process = subprocess.Popen(
                cmd,
                cwd=str(self.project_root),
                stdout=self._log_handle,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0,
            )
            # Check if process started and didn't immediately fail
            import time
            time.sleep(0.5)
            if self._process.poll() is not None:
                self._log_handle.close()
                self._log_handle = None
                # Read log file for error diagnosis
                error_msg = ""
                if self.log_file_path.exists():
                    error_msg = self.log_file_path.read_text(encoding="utf-8")[:500]
                self._last_error = f"Process exited immediately. Output: {error_msg}"
                self._process = None
                return False

            return True
        except Exception as e:
            if hasattr(self, '_log_handle') and self._log_handle:
                self._log_handle.close()
                self._log_handle = None
            self._last_error = f"Failed to start: {e}"
            return False

    def stop_watcher(self) -> bool:
        """Stop the watcher process.

        Returns:
            True if watcher was stopped.
        """
        if self._process is None:
            return False

        try:
            self._process.terminate()
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            # Force kill if terminate fails
            try:
                self._process.kill()
                self._process.wait(timeout=3)
            except Exception:
                return False
        except Exception:
            try:
                self._process.kill()
            except Exception:
                return False

        self._process = None
        # Close log file handle
        if hasattr(self, '_log_handle') and self._log_handle:
            try:
                self._log_handle.close()
            except Exception:
                pass
            self._log_handle = None
        return True

    def is_running(self) -> bool:
        """Check if watcher process is running.

        Returns:
            True if watcher is currently running.
        """
        if self._process is None:
            return False
        return self._process.poll() is None

    def get_output(self, max_lines: int = 50) -> list[str]:
        """Get recent output from watcher log file.

        Args:
            max_lines: Maximum number of lines to return.

        Returns:
            List of recent output lines (newest last).
        """
        if not self.log_file_path.exists():
            return []

        try:
            content = self.log_file_path.read_text(encoding="utf-8")
            lines = content.strip().split("\n") if content.strip() else []
            return lines[-max_lines:] if len(lines) > max_lines else lines
        except Exception:
            return []

    def get_new_output(self) -> list[str]:
        """Get new output since last call.

        Returns:
            List of new output lines since last call.
        """
        if not self.log_file_path.exists():
            return []

        try:
            with open(self.log_file_path, "r", encoding="utf-8") as f:
                f.seek(self._last_log_position)
                new_content = f.read()
                self._last_log_position = f.tell()

            if not new_content.strip():
                return []

            lines = new_content.strip().split("\n")
            return lines
        except Exception:
            return []

    def run_stats(self) -> dict:
        """Run stats command and parse output.

        Returns:
            Dict with stats information.
        """
        try:
            result = subprocess.run(
                _get_pipeline_cmd() + ["stats"],
                cwd=str(self.project_root),
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode != 0:
                return {"error": f"Stats failed: {result.stderr or result.stdout}"}
            return self._parse_stats(result.stdout)
        except Exception as e:
            return {"error": str(e)}

    def generate_injection(
        self,
        campaign_id: str,
        turn: int,
        injection_type: str = "map_ownership",
        target_campaign: str = None,
    ) -> bool:
        """Generate injection file for mod consumption.

        Calls tw3_pipeline generate-injection command to create
        injection data for campaign initialization.

        Args:
            campaign_id: Source campaign ID (e.g., camp_20260119_130628).
            turn: Source turn number.
            injection_type: Type of injection (default: map_ownership).
            target_campaign: Target campaign ID for targeted injection (None = global).

        Returns:
            True on success, False on failure.
        """
        self._last_error = None

        cmd = _get_pipeline_cmd() + [
            "generate-injection",
            "--campaign", campaign_id,
            "--turn", str(turn),
            "--type", injection_type,
        ]

        if target_campaign:
            cmd.extend(["--target-campaign", target_campaign])

        try:
            result = subprocess.run(
                cmd,
                cwd=str(self.project_root),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != 0:
                self._last_error = result.stderr.strip() or result.stdout.strip()
                return False
            return True
        except subprocess.TimeoutExpired:
            self._last_error = "Command timed out"
            return False
        except Exception as e:
            self._last_error = str(e)
            return False

    def export_injection(self, campaign_id: str, turn: int) -> bool:
        """Export snapshot for injection (legacy wrapper).

        Deprecated: Use generate_injection() instead.
        Kept for backward compatibility with existing UI code.

        Args:
            campaign_id: Campaign ID (e.g., camp_20260119_130628).
            turn: Turn number.

        Returns:
            True on success, False on failure.
        """
        return self.generate_injection(campaign_id, turn)

    def prepare_custom_campaign(
        self,
        db_path: Path,
        config_path: Path,
        output_dir: Path = None,
    ) -> bool:
        """Prepare a custom campaign from downloaded snapshot.

        Calls tw3_pipeline prepare-custom-campaign command.

        Args:
            db_path: Path to the source .db file.
            config_path: Path to the config JSON file.
            output_dir: Optional output directory override.

        Returns:
            True on success, False on failure.
        """
        self._last_error = None

        cmd = _get_pipeline_cmd() + [
            "prepare-custom-campaign",
            "--db", str(db_path),
            "--config", str(config_path),
        ]

        if output_dir:
            cmd.extend(["--output", str(output_dir)])

        try:
            result = subprocess.run(
                cmd,
                cwd=str(self.project_root),
                capture_output=True,
                text=True,
                timeout=60,
            )

            if result.returncode == 0:
                return True

            self._last_error = result.stderr.strip() or result.stdout.strip()
            return False

        except subprocess.TimeoutExpired:
            self._last_error = "Command timed out"
            return False
        except Exception as e:
            self._last_error = str(e)
            return False

    def _parse_stats(self, output: str) -> dict:
        """Parse stats command output.

        Args:
            output: Raw stats output.

        Returns:
            Parsed stats dict.
        """
        stats = {
            "static_db": None,
            "static_tables": 0,
            "static_rows": 0,
            "dynamic_count": 0,
            "dynamic_files": [],
        }

        lines = output.strip().split("\n")
        for i, line in enumerate(lines):
            # Parse static database info
            if "Base statique" in line:
                match = re.search(r"\(([^)]+)\)", line)
                if match:
                    stats["static_db"] = match.group(1)

            if "Tables:" in line:
                match = re.search(r"Tables:\s*(\d+)", line)
                if match:
                    stats["static_tables"] = int(match.group(1))

            if "Lignes totales:" in line or "Total rows:" in line:
                match = re.search(r":\s*(\d+)", line)
                if match:
                    stats["static_rows"] = int(match.group(1))

            # Parse dynamic databases
            if "Bases dynamiques:" in line or "Dynamic databases:" in line:
                match = re.search(r"(\d+)", line)
                if match:
                    stats["dynamic_count"] = int(match.group(1))

            if line.strip().startswith("- timod_"):
                stats["dynamic_files"].append(line.strip()[2:])

        return stats


class DatabaseScanner:
    """Scans database directory for campaign information."""

    # Pattern: timod_camp_YYYYMMDD_HHMMSS_turn_N.db
    CAMPAIGN_PATTERN = re.compile(r"timod_(camp_\d{8}_\d{6})_turn_(\d+)\.db")

    def __init__(self, database_dir: Path):
        """Initialize scanner.

        Args:
            database_dir: Path to database directory.
        """
        self.database_dir = database_dir

    def scan(self) -> dict:
        """Scan database directory for campaigns.

        Returns:
            Dict with campaign information.
        """
        if not self.database_dir or not self.database_dir.exists():
            return {"campaigns": {}, "error": "Database directory not found"}

        campaigns = {}

        for db_file in self.database_dir.glob("timod_*_turn_*.db"):
            match = self.CAMPAIGN_PATTERN.match(db_file.name)
            if match:
                campaign_id = match.group(1)
                turn_num = int(match.group(2))
                mtime = db_file.stat().st_mtime

                if campaign_id not in campaigns:
                    campaigns[campaign_id] = {
                        "id": campaign_id,
                        "turns": [],
                        "last_turn": 0,
                        "last_modified": 0,
                    }

                campaigns[campaign_id]["turns"].append(turn_num)
                if turn_num > campaigns[campaign_id]["last_turn"]:
                    campaigns[campaign_id]["last_turn"] = turn_num
                    campaigns[campaign_id]["last_modified"] = mtime

        # Sort turns for each campaign
        for camp in campaigns.values():
            camp["turns"].sort()

        return {"campaigns": campaigns, "error": None}

    def get_latest_campaign(self) -> Optional[dict]:
        """Get the most recently modified campaign.

        Returns:
            Campaign dict or None.
        """
        scan_result = self.scan()
        if scan_result["error"] or not scan_result["campaigns"]:
            return None

        # Find campaign with most recent modification
        latest = None
        latest_time = 0
        for camp in scan_result["campaigns"].values():
            if camp["last_modified"] > latest_time:
                latest_time = camp["last_modified"]
                latest = camp

        return latest
