"""Central configuration manager for all project config files.

Manages three config files:
- config.master.ini (project root) - Shared paths and settings
- tw3_pipeline/config.ini - Pipeline-specific settings
- timod_manager/config.ini - UI preferences
"""

import configparser
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional


@dataclass
class ValidationResult:
    """Result of a validation check."""
    valid: bool
    message: str = ""


@dataclass
class SettingDef:
    """Definition of a configuration setting."""
    section: str
    key: str
    setting_type: str  # folder, file, string, float, int, bool, choice
    label: str
    description: str = ""
    choices: list = None  # For choice type
    default: Any = None
    restart_required: bool = False


class ConfigManager:
    """Central manager for all project configuration files."""

    # Language choices
    UI_LANGUAGE_CHOICES = ["en", "fr"]

    # Log level choices
    LOG_LEVEL_CHOICES = ["DEBUG", "INFO", "WARNING", "ERROR"]

    def __init__(self, project_root: Path = None):
        """Initialize config manager.

        Args:
            project_root: Path to project root. If None, auto-detect.
                         When frozen, project root is the exe directory.
        """
        if project_root is None:
            if getattr(sys, "frozen", False):
                project_root = Path(sys.executable).parent
            else:
                # Auto-detect from this file's location
                project_root = Path(__file__).parent.parent.parent

        self.project_root = project_root
        self.master_path = project_root / "config.master.ini"
        if getattr(sys, "frozen", False):
            # Frozen: all config files at project root (flat layout)
            self.pipeline_path = project_root / "config.ini"
            self.ui_path = project_root / "config.ini"
        else:
            self.pipeline_path = project_root / "tw3_pipeline" / "config.ini"
            self.ui_path = project_root / "timod_manager" / "config.ini"

        # Config parsers
        self._master = configparser.ConfigParser()
        self._pipeline = configparser.ConfigParser()
        self._ui = configparser.ConfigParser()

        # Track modifications
        self._master_modified = False
        self._pipeline_modified = False
        self._ui_modified = False

        # Load all configs
        self._load_all()

        # Define all settings
        self._define_settings()

    def _load_all(self) -> None:
        """Load all configuration files."""
        if self.master_path.exists():
            self._master.read(self.master_path, encoding="utf-8")
        if self.pipeline_path.exists():
            self._pipeline.read(self.pipeline_path, encoding="utf-8")
        if self.ui_path.exists():
            self._ui.read(self.ui_path, encoding="utf-8")

    def _define_settings(self) -> None:
        """Define all available settings."""
        self.master_settings = [
            # [paths]
            SettingDef("paths", "game_root", "folder", "Game Root",
                      "Total War: Warhammer III installation directory"),
            SettingDef("paths", "mod_manager_subdir", "string", "Mod Manager Subfolder",
                      "Subfolder for mod manager (e.g., 'twmm'). Leave empty if not used."),
        ]

        self.pipeline_settings = []

        self.ui_settings = [
            # [ui]
            SettingDef("ui", "language", "choice", "UI Language",
                      "User interface language", choices=self.UI_LANGUAGE_CHOICES, default="en"),
            # [window]
            SettingDef("window", "width", "int", "Window Width",
                      "Window width in pixels", default=1200),
            SettingDef("window", "height", "int", "Window Height",
                      "Window height in pixels", default=800),
        ]

        # Dev settings — shown only in Dev Tools tab
        self.dev_settings = [
            # [databases] — moved from master_settings
            SettingDef("databases", "static_dir", "folder", "Static Database Dir",
                      "Directory for static game data database"),
            SettingDef("databases", "dynamic_dir", "folder", "Dynamic Database Dir",
                      "Directory for campaign snapshot databases"),
            SettingDef("databases", "localisation_dir", "folder", "Localisation Dir",
                      "Directory for localisation database"),
            # [pipeline] — moved from pipeline_settings
            SettingDef("pipeline", "version", "string", "Pipeline Version",
                      "Pipeline version string", restart_required=True),
            # [watcher] — moved from pipeline_settings
            SettingDef("watcher", "poll_interval", "float", "Poll Interval",
                      "Watcher polling interval in seconds", default=2.0),
            # [dev]
            SettingDef("dev", "show_raw_sql", "bool", "Show Raw SQL",
                      "Show raw SQL queries in DEV mode", default=False),
            SettingDef("dev", "log_level", "choice", "Log Level",
                      "Logging level", choices=self.LOG_LEVEL_CHOICES, default="INFO"),
        ]

    # -------------------------------------------------------------------------
    # Path Resolution
    # -------------------------------------------------------------------------

    def resolve_path(self, path_str: str) -> Path:
        """Resolve a path from config.

        Absolute paths are used as-is.
        Relative paths are resolved from project root.

        Args:
            path_str: Path string from config.

        Returns:
            Resolved Path object.
        """
        if not path_str:
            return None
        path = Path(path_str)
        if path.is_absolute():
            return path
        return self.project_root / path

    def make_relative(self, path: Path) -> str:
        """Convert absolute path to relative if under project root.

        Args:
            path: Absolute path.

        Returns:
            Relative path string if under project root, otherwise absolute.
        """
        try:
            relative = path.relative_to(self.project_root)
            return str(relative).replace("\\", "/")
        except ValueError:
            # Not under project root, use absolute
            return str(path)

    # -------------------------------------------------------------------------
    # Getters
    # -------------------------------------------------------------------------

    def get_master(self, section: str, key: str, fallback: str = "") -> str:
        """Get value from master config."""
        return self._master.get(section, key, fallback=fallback)

    def get_pipeline(self, section: str, key: str, fallback: str = "") -> str:
        """Get value from pipeline config."""
        return self._pipeline.get(section, key, fallback=fallback)

    def get_ui(self, section: str, key: str, fallback: str = "") -> str:
        """Get value from UI config."""
        return self._ui.get(section, key, fallback=fallback)

    def get(self, config_name: str, section: str, key: str, fallback: str = "") -> str:
        """Get value from specified config.

        Args:
            config_name: 'master', 'pipeline', or 'ui'
            section: Config section
            key: Config key
            fallback: Default value if not found
        """
        if config_name == "master":
            return self.get_master(section, key, fallback)
        elif config_name == "pipeline":
            return self.get_pipeline(section, key, fallback)
        elif config_name == "ui":
            return self.get_ui(section, key, fallback)
        else:
            raise ValueError(f"Unknown config: {config_name}")

    # -------------------------------------------------------------------------
    # Setters
    # -------------------------------------------------------------------------

    def set_master(self, section: str, key: str, value: str) -> None:
        """Set value in master config."""
        if section not in self._master:
            self._master[section] = {}
        self._master[section][key] = value
        self._master_modified = True

    def set_pipeline(self, section: str, key: str, value: str) -> None:
        """Set value in pipeline config."""
        if section not in self._pipeline:
            self._pipeline[section] = {}
        self._pipeline[section][key] = value
        self._pipeline_modified = True

    def set_ui(self, section: str, key: str, value: str) -> None:
        """Set value in UI config."""
        if section not in self._ui:
            self._ui[section] = {}
        self._ui[section][key] = value
        self._ui_modified = True

    def set(self, config_name: str, section: str, key: str, value: str) -> None:
        """Set value in specified config.

        Args:
            config_name: 'master', 'pipeline', or 'ui'
            section: Config section
            key: Config key
            value: Value to set
        """
        if config_name == "master":
            self.set_master(section, key, value)
        elif config_name == "pipeline":
            self.set_pipeline(section, key, value)
        elif config_name == "ui":
            self.set_ui(section, key, value)
        else:
            raise ValueError(f"Unknown config: {config_name}")

    # -------------------------------------------------------------------------
    # Validation
    # -------------------------------------------------------------------------

    def validate_setting(self, setting: SettingDef, value: str) -> ValidationResult:
        """Validate a single setting value.

        Args:
            setting: Setting definition
            value: Value to validate

        Returns:
            ValidationResult with valid flag and message.
        """
        if setting.setting_type == "folder":
            path = self.resolve_path(value)
            if path and path.exists() and path.is_dir():
                return ValidationResult(True)
            return ValidationResult(False, f"Folder not found: {path}")

        elif setting.setting_type == "file":
            path = self.resolve_path(value)
            if path and path.exists() and path.is_file():
                return ValidationResult(True)
            return ValidationResult(False, f"File not found: {path}")

        elif setting.setting_type == "float":
            try:
                val = float(value)
                if val <= 0:
                    return ValidationResult(False, "Value must be positive")
                return ValidationResult(True)
            except ValueError:
                return ValidationResult(False, "Invalid number")

        elif setting.setting_type == "int":
            try:
                val = int(value)
                if val <= 0:
                    return ValidationResult(False, "Value must be positive")
                return ValidationResult(True)
            except ValueError:
                return ValidationResult(False, "Invalid integer")

        elif setting.setting_type == "bool":
            if value.lower() in ("true", "false", "1", "0", "yes", "no"):
                return ValidationResult(True)
            return ValidationResult(False, "Invalid boolean (use true/false)")

        elif setting.setting_type == "choice":
            if setting.choices and value in setting.choices:
                return ValidationResult(True)
            return ValidationResult(False, f"Invalid choice. Must be one of: {setting.choices}")

        elif setting.setting_type == "string":
            # Strings are always valid (can be empty)
            return ValidationResult(True)

        return ValidationResult(True)

    def validate_all(self, config_name: str) -> list[tuple[SettingDef, ValidationResult]]:
        """Validate all settings in a config.

        Args:
            config_name: 'master', 'pipeline', or 'ui'

        Returns:
            List of (setting, result) tuples for invalid settings only.
        """
        if config_name == "master":
            settings = self.master_settings
        elif config_name == "pipeline":
            settings = self.pipeline_settings
        elif config_name == "ui":
            settings = self.ui_settings
        else:
            raise ValueError(f"Unknown config: {config_name}")

        errors = []
        for setting in settings:
            value = self.get(config_name, setting.section, setting.key, "")
            result = self.validate_setting(setting, value)
            if not result.valid:
                errors.append((setting, result))

        return errors

    # -------------------------------------------------------------------------
    # Save
    # -------------------------------------------------------------------------

    def save_master(self) -> bool:
        """Save master config to file.

        Returns:
            True if saved successfully.
        """
        try:
            with open(self.master_path, "w", encoding="utf-8") as f:
                # Write header comment
                f.write("# =============================================================================\n")
                f.write("# MASTER CONFIGURATION - TW3 Pipeline Project\n")
                f.write("# =============================================================================\n")
                f.write(f"# Location: {self.master_path}\n")
                f.write("#\n")
                f.write("# PATH RESOLUTION:\n")
                f.write("#   - Absolute paths (C:\\...) are used as-is\n")
                f.write("#   - Relative paths are resolved from THIS FILE's directory\n")
                f.write("# =============================================================================\n\n")
                self._master.write(f)
            self._master_modified = False
            return True
        except Exception:
            return False

    def save_pipeline(self) -> bool:
        """Save pipeline config to file.

        Returns:
            True if saved successfully.
        """
        try:
            with open(self.pipeline_path, "w", encoding="utf-8") as f:
                # Write header comment
                f.write("# =============================================================================\n")
                f.write("# LOCAL CONFIGURATION - tw3_pipeline\n")
                f.write("# =============================================================================\n")
                f.write("# This file contains settings specific to tw3_pipeline only.\n")
                f.write("# Shared paths are in ../config.master.ini\n")
                f.write("# =============================================================================\n\n")
                self._pipeline.write(f)
            self._pipeline_modified = False
            return True
        except Exception:
            return False

    def save_ui(self) -> bool:
        """Save UI config to file.

        Returns:
            True if saved successfully.
        """
        try:
            with open(self.ui_path, "w", encoding="utf-8") as f:
                # Write header comment
                f.write("# =============================================================================\n")
                f.write("# LOCAL CONFIGURATION - timod_manager\n")
                f.write("# =============================================================================\n")
                f.write("# This file contains UI preferences only.\n")
                f.write("# Shared paths are in ../config.master.ini\n")
                f.write("# =============================================================================\n\n")
                self._ui.write(f)
            self._ui_modified = False
            return True
        except Exception:
            return False

    def save(self, config_name: str) -> bool:
        """Save specified config to file.

        Args:
            config_name: 'master', 'pipeline', or 'ui'

        Returns:
            True if saved successfully.
        """
        if config_name == "master":
            return self.save_master()
        elif config_name == "pipeline":
            return self.save_pipeline()
        elif config_name == "ui":
            return self.save_ui()
        else:
            raise ValueError(f"Unknown config: {config_name}")

    def save_all(self) -> dict[str, bool]:
        """Save all modified configs.

        Returns:
            Dict with config names and save success status.
        """
        results = {}
        if self._master_modified:
            results["master"] = self.save_master()
        if self._pipeline_modified:
            results["pipeline"] = self.save_pipeline()
        if self._ui_modified:
            results["ui"] = self.save_ui()
        return results

    def has_changes(self) -> bool:
        """Check if any config has unsaved changes."""
        return self._master_modified or self._pipeline_modified or self._ui_modified

    def reload(self) -> None:
        """Reload all configs from disk, discarding changes."""
        self._master = configparser.ConfigParser()
        self._pipeline = configparser.ConfigParser()
        self._ui = configparser.ConfigParser()
        self._master_modified = False
        self._pipeline_modified = False
        self._ui_modified = False
        self._load_all()

    # -------------------------------------------------------------------------
    # Convenience Properties
    # -------------------------------------------------------------------------

    @property
    def game_root(self) -> Optional[Path]:
        """Get resolved game root path."""
        value = self.get_master("paths", "game_root", "")
        return Path(value) if value else None

    @property
    def database_dir(self) -> Optional[Path]:
        """Get resolved dynamic database directory."""
        value = self.get_master("databases", "dynamic_dir", "")
        return self.resolve_path(value) if value else None

    @property
    def static_database_dir(self) -> Optional[Path]:
        """Get resolved static database directory."""
        value = self.get_master("databases", "static_dir", "")
        return self.resolve_path(value) if value else None

    @property
    def poll_interval(self) -> float:
        """Get watcher poll interval."""
        return float(self.get_pipeline("watcher", "poll_interval", "2.0"))

    @property
    def theme(self) -> str:
        """Get UI theme."""
        return self.get_ui("ui", "theme", "brokenempires")

    @property
    def window_size(self) -> tuple[int, int]:
        """Get window size as (width, height)."""
        width = int(self.get_ui("window", "width", "1200"))
        height = int(self.get_ui("window", "height", "800"))
        return (width, height)
