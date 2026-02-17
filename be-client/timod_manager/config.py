"""Configuration management using ConfigParser.

Two config files:
- Master config (../config.master.ini): Shared paths and pipeline settings at project root
- Local config (timod_manager/config.ini): UI preferences only

Path Resolution (from master config):
- Absolute paths (C:\\...) are used as-is
- Relative paths are resolved from master config directory (project root)
"""

import configparser
import ctypes
import ctypes.wintypes
import logging
import shutil
import sys
from pathlib import Path
from typing import Optional, Tuple

from .constants import (
    DEFAULT_API_BASE_URL,
    DEFAULT_API_BASE_URL_DEV,
    DEFAULT_API_BASE_URL_PREPROD,
    DEFAULT_UI_CONFIG,
    DEFAULT_WEB_BASE_URL,
    DEFAULT_WEB_BASE_URL_DEV,
    DEFAULT_WEB_BASE_URL_PREPROD,
    ENV_LOCAL,
    ENV_PREPROD,
    ENV_PROD,
)

logger = logging.getLogger(__name__)


def _get_base_dir() -> Path:
    """Return the timod_manager package directory.

    When frozen by PyInstaller, sys.executable is the .exe path; the package
    directory is the same directory as the executable.
    In dev mode, use the directory containing this source file.
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


# Common Steam install paths for TW:WH3
_COMMON_GAME_PATHS = [
    r"C:\Program Files (x86)\Steam\steamapps\common\Total War WARHAMMER III",
    r"C:\Program Files\Steam\steamapps\common\Total War WARHAMMER III",
    r"D:\SteamLibrary\steamapps\common\Total War WARHAMMER III",
    r"D:\Steam\steamapps\common\Total War WARHAMMER III",
]


def detect_game_root() -> Optional[Path]:
    """Auto-detect Total War Warhammer III game root.

    Tries Windows Registry first, then common Steam paths.

    Returns:
        Path to game root or None if not found.
    """
    # Step 1: Try Windows Registry (Steam App 1142710)
    try:
        import winreg
        key_path = (
            r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
            r"\Steam App 1142710"
        )
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
            install_location, _ = winreg.QueryValueEx(key, "InstallLocation")
            if install_location:
                path = Path(install_location)
                if path.exists() and path.is_dir():
                    return path
    except (OSError, ImportError):
        pass

    # Step 2: Try common paths
    for path_str in _COMMON_GAME_PATHS:
        path = Path(path_str)
        if path.exists() and path.is_dir():
            return path

    return None


def get_exe_version(exe_path: Path) -> Tuple[str, str]:
    """Read file version from a Windows executable using ctypes.

    Args:
        exe_path: Path to the .exe file.

    Returns:
        Tuple of (compat_version, full_version):
        - compat_version: "MAJOR.MINOR.PATCH" (e.g. "7.0.3")
        - full_version: "MAJOR.MINOR.PATCH.BUILD" (e.g. "7.0.3.12345")
        Returns ("unknown", "unknown") on failure.
    """
    try:
        path_str = str(exe_path)
        size = ctypes.windll.version.GetFileVersionInfoSizeW(path_str, None)
        if not size:
            return ("unknown", "unknown")

        data = ctypes.create_string_buffer(size)
        if not ctypes.windll.version.GetFileVersionInfoW(path_str, 0, size, data):
            return ("unknown", "unknown")

        buf = ctypes.c_void_p()
        length = ctypes.c_uint()
        if not ctypes.windll.version.VerQueryValueW(
            data, "\\", ctypes.byref(buf), ctypes.byref(length)
        ):
            return ("unknown", "unknown")

        class VS_FIXEDFILEINFO(ctypes.Structure):
            _fields_ = [
                ("dwSignature", ctypes.wintypes.DWORD),
                ("dwStrucVersion", ctypes.wintypes.DWORD),
                ("dwFileVersionMS", ctypes.wintypes.DWORD),
                ("dwFileVersionLS", ctypes.wintypes.DWORD),
                ("dwProductVersionMS", ctypes.wintypes.DWORD),
                ("dwProductVersionLS", ctypes.wintypes.DWORD),
                ("dwFileFlagsMask", ctypes.wintypes.DWORD),
                ("dwFileFlags", ctypes.wintypes.DWORD),
                ("dwFileOS", ctypes.wintypes.DWORD),
                ("dwFileType", ctypes.wintypes.DWORD),
                ("dwFileSubtype", ctypes.wintypes.DWORD),
                ("dwFileDateMS", ctypes.wintypes.DWORD),
                ("dwFileDateLS", ctypes.wintypes.DWORD),
            ]

        info = ctypes.cast(buf, ctypes.POINTER(VS_FIXEDFILEINFO)).contents
        major = info.dwFileVersionMS >> 16
        minor = info.dwFileVersionMS & 0xFFFF
        patch = info.dwFileVersionLS >> 16
        build = info.dwFileVersionLS & 0xFFFF

        compat = f"{major}.{minor}.{patch}"
        full = f"{major}.{minor}.{patch}.{build}"
        return (compat, full)

    except Exception:
        return ("unknown", "unknown")


class Config:
    """Handles loading and saving of application configuration."""

    def __init__(self, local_path: Path = None, master_path: Path = None):
        """Initialize configuration.

        Args:
            local_path: Path to local config.ini. If None, uses default.
            master_path: Path to master config. If None, uses default.
        """
        base_dir = _get_base_dir()

        if local_path is None:
            local_path = base_dir / "config.ini"
        if master_path is None:
            if getattr(sys, "frozen", False):
                # Frozen: config.master.ini sits next to the .exe
                master_path = base_dir / "config.master.ini"
            else:
                # Dev: config.master.ini is at project root (one level up)
                master_path = base_dir.parent / "config.master.ini"

        self.local_path = local_path
        self.master_path = master_path

        self._local = configparser.ConfigParser()
        self._master = configparser.ConfigParser()

        self._load()

    def _load(self) -> None:
        """Load both configuration files."""
        # Load local config (UI preferences)
        if self.local_path.exists():
            self._local.read(self.local_path)
        else:
            self._create_local_defaults()
            self._save_local()

        # Load master config (paths) - bootstrap if missing
        self.master_available = self.master_path.exists()
        if self.master_available:
            self._master.read(self.master_path)
            # Sync game version from exe on every startup
            self._sync_game_version()
            # Ensure pack is installed (handles updates)
            self.ensure_pack_installed()
        else:
            self._bootstrap_master_config()

    def _bootstrap_master_config(self) -> None:
        """Create config.master.ini with auto-detected values on first run."""
        self.exe_not_found = False

        # Auto-detect game root
        game_root = detect_game_root()
        game_root_str = str(game_root) if game_root else ""

        # Auto-detect mod_manager_subdir
        mod_manager_subdir = ""
        if game_root:
            if (game_root / "twmm").is_dir():
                mod_manager_subdir = "twmm"

        # Auto-detect game version from exe
        game_compat = "unknown"
        game_version_installed = "unknown"
        if game_root:
            exe_path = game_root / "Warhammer3.exe"
            if exe_path.is_file():
                game_compat, game_version_installed = get_exe_version(exe_path)
            else:
                self.exe_not_found = True
                logger.warning("Game executable not found at %s", exe_path)
        else:
            self.exe_not_found = True
            logger.warning("Game root not found during bootstrap")

        # Populate master config
        self._master["paths"] = {
            "game_root": game_root_str,
            "mod_manager_subdir": mod_manager_subdir,
        }
        self._master["databases"] = {
            "dynamic_dir": "data/databases",
            "static_dir": "data/databases",
            "localisation_dir": "data/databases",
        }
        self._master["timod"] = {
            "game_compat": game_compat,
            "game_version_installed": game_version_installed,
        }

        # Save and mark available
        self._save_master()
        self.master_available = True

        # Install pack file to game data directory
        self.ensure_pack_installed()

    def _sync_game_version(self) -> None:
        """Detect game exe version and update config if changed.

        Called on every startup after loading master config.
        Sets self.exe_not_found flag for the UI to check.
        """
        self.exe_not_found = False

        game_root_str = self._master.get("paths", "game_root", fallback="")
        if not game_root_str:
            self.exe_not_found = True
            logger.warning("Game root not configured")
            return

        game_root = Path(game_root_str)
        exe_path = game_root / "Warhammer3.exe"

        if not exe_path.is_file():
            self.exe_not_found = True
            logger.warning("Game executable not found at %s", exe_path)
            return

        compat, full = get_exe_version(exe_path)
        if compat == "unknown":
            return

        stored_compat = self._master.get("timod", "game_compat", fallback="unknown")
        stored_installed = self._master.get("timod", "game_version_installed", fallback="unknown")
        stored_game_ver = self._master.get("tsv_importer", "game_version", fallback="unknown")

        if compat == stored_compat and full == stored_installed and compat == stored_game_ver:
            return  # No change

        old_compat = stored_compat
        # Update all three keys
        if "timod" not in self._master:
            self._master["timod"] = {}
        self._master["timod"]["game_compat"] = compat
        self._master["timod"]["game_version_installed"] = full

        if "tsv_importer" not in self._master:
            self._master["tsv_importer"] = {}
        self._master["tsv_importer"]["game_version"] = compat

        self._save_master()
        logger.info("Game version updated: %s -> %s", old_compat, compat)

    def ensure_pack_installed(self) -> bool:
        """Copy brokenempiresmod.pack to game data directory if missing or outdated.

        The pack file ships alongside the executables (game_data/brokenempiresmod.pack
        in the release zip). It must be placed in game_root/data/ for the
        game to load it.

        Returns:
            True if pack was copied, False if already up-to-date or skipped.
        """
        game_root = self.game_root
        if not game_root or not game_root.exists():
            return False

        # Source: game_data/brokenempiresmod.pack — next to the exe (flat zip layout)
        project_dir = self.master_path.parent
        source = project_dir / "game_data" / "brokenempiresmod.pack"
        if not source.is_file():
            # Fallback: one level up (dev layout)
            source = project_dir.parent / "game_data" / "brokenempiresmod.pack"
        if not source.is_file():
            return False

        # Destination: game data directory
        dest = game_root / "data" / "brokenempiresmod.pack"

        # Skip if destination exists and is same size (simple check)
        if dest.is_file() and dest.stat().st_size == source.stat().st_size:
            return False

        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, dest)
            return True
        except (PermissionError, OSError):
            # May fail if game dir is read-only (unlikely for Steam)
            return False

    def _create_local_defaults(self) -> None:
        """Populate local config with default UI values."""
        for section, options in DEFAULT_UI_CONFIG.items():
            self._local[section] = options

    def _save_local(self) -> None:
        """Write local configuration to file."""
        with open(self.local_path, "w") as f:
            self._local.write(f)

    def get_local(self, section: str, key: str, fallback: str = None) -> str:
        """Get a local configuration value."""
        return self._local.get(section, key, fallback=fallback)

    def set_local(self, section: str, key: str, value: str) -> None:
        """Set a local configuration value and save to file."""
        if section not in self._local:
            self._local[section] = {}
        self._local[section][key] = value
        self._save_local()

    def get_master(self, section: str, key: str, fallback: str = None) -> str:
        """Get a master configuration value."""
        if not self.master_available:
            return fallback
        return self._master.get(section, key, fallback=fallback)

    def set_master(self, section: str, key: str, value: str) -> None:
        """Set a master config value and save.

        Args:
            section: Config section name.
            key: Config key name.
            value: Value to set.
        """
        if section not in self._master:
            self._master[section] = {}
        self._master[section][key] = value
        self._save_master()
        self.master_available = True

    def _save_master(self) -> None:
        """Write master configuration to file."""
        with open(self.master_path, "w") as f:
            self._master.write(f)

    def resolve_path(self, path_str: str) -> Path:
        """Resolve a path from master config.

        Absolute paths (C:\\...) are used as-is.
        Relative paths are resolved from master config directory (project root).

        Args:
            path_str: Path string from config.

        Returns:
            Resolved Path object, or None if path_str is empty.
        """
        if not path_str:
            return None
        path = Path(path_str)
        if path.is_absolute():
            return path
        # Relative paths resolve from master config directory (project root)
        return self.master_path.parent / path

    # UI properties (from local config)
    @property
    def theme(self) -> str:
        """Get UI theme name (forced to brokenempires)."""
        return "brokenempires"

    @property
    def window_width(self) -> int:
        """Get window width."""
        return int(self.get_local("window", "width", "1200"))

    @property
    def window_height(self) -> int:
        """Get window height."""
        return int(self.get_local("window", "height", "800"))

    # Path properties (from master config)
    @property
    def game_root(self) -> Path:
        """Get game root path."""
        path_str = self.get_master("paths", "game_root", "")
        return Path(path_str) if path_str else None

    @property
    def mod_manager_subdir(self) -> str:
        """Get mod manager subdirectory (e.g., 'twmm')."""
        return self.get_master("paths", "mod_manager_subdir", "")

    @property
    def exchange_dir(self) -> Path:
        """Get full exchange directory path."""
        if not self.game_root:
            return None
        subdir = self.mod_manager_subdir
        if subdir:
            return self.game_root / subdir / "timod" / "exchange"
        return self.game_root / "timod" / "exchange"

    @property
    def environment(self) -> str:
        """Get selected environment (local/preprod/prod)."""
        return self.get_local("api", "environment", "prod")

    @property
    def conf_timod_path(self):
        """Get path to conf_timod.json in exchange dir."""
        exchange = self.exchange_dir
        if not exchange:
            return None
        return exchange / "conf_timod.json"

    @property
    def test_flag_path(self):
        """Get path to run_test.flag in exchange dir."""
        exchange = self.exchange_dir
        if not exchange:
            return None
        return exchange / "run_test.flag"

    @property
    def project_root(self) -> Path:
        """Get project root directory (where config.master.ini resides)."""
        return self.master_path.parent

    @property
    def database_dir(self) -> Path:
        """Get dynamic database directory path."""
        db_dir = self.get_master("databases", "dynamic_dir", "tw3_pipeline/data/databases")
        return self.resolve_path(db_dir)

    @property
    def static_database_dir(self) -> Path:
        """Get static database directory path."""
        db_dir = self.get_master("databases", "static_dir", "tw3_pipeline/data/databases")
        return self.resolve_path(db_dir)

    @property
    def pipeline_dir(self) -> Path:
        """Get tw3_pipeline directory."""
        return self.master_path.parent / "tw3_pipeline"

    @property
    def poll_interval(self) -> float:
        """Get watcher poll interval in seconds."""
        return float(self.get_master("watcher", "poll_interval", "2.0"))

    def api_base_url(self) -> str:
        """Get API base URL.

        Priority: local config override > master config override > environment-based.

        Returns:
            API base URL string.
        """
        # Check local config override first (highest priority)
        url = self.get_local("api", "base_url", "")
        if url:
            return url

        # Check master config
        url = self.get_master("api", "base_url", "")
        if url:
            return url

        # Resolve by environment
        env = self.environment
        if env == ENV_LOCAL:
            return DEFAULT_API_BASE_URL_DEV
        elif env == ENV_PREPROD:
            return DEFAULT_API_BASE_URL_PREPROD
        return DEFAULT_API_BASE_URL

    def api_preprod_key(self) -> str:
        """Get optional preprod access key (sent as X-Preprod-Key header)."""
        return self.get_local("api", "preprod_key", "")

    @property
    def api_timeout(self) -> int:
        """Get API request timeout in seconds."""
        timeout = self.get_master("api", "timeout", "10")
        return int(timeout)

    def web_base_url(self) -> str:
        """Get web frontend base URL.

        Priority: master config override > environment-based.

        Returns:
            Web base URL string (e.g., https://totalinvasion.com).
        """
        # Check master config override first
        url = self.get_master("web", "base_url", "")
        if url:
            return url

        # Resolve by environment
        env = self.environment
        if env == ENV_LOCAL:
            return DEFAULT_WEB_BASE_URL_DEV
        elif env == ENV_PREPROD:
            return DEFAULT_WEB_BASE_URL_PREPROD
        return DEFAULT_WEB_BASE_URL

    # TiMod properties (from master config [timod])
    @property
    def game_compat(self) -> str:
        """Get game compatibility version (e.g. '7.0.3')."""
        return self.get_master("timod", "game_compat", "unknown")

    # Installed version (from local config [timod])
    @property
    def installed_timod_version(self) -> int | None:
        """Get installed TiMod version from local config.

        Returns:
            Installed version as int, or None if not set.
        """
        raw = self.get_local("timod", "installed_version", "")
        if raw:
            try:
                return int(raw)
            except ValueError:
                return None
        return None

    def update_installed_version(self, version: int) -> None:
        """Persist installed TiMod version to local config.

        Only writes if the value actually changed.

        Args:
            version: TiMod version number to store.
        """
        current = self.installed_timod_version
        if current != version:
            self.set_local("timod", "installed_version", str(version))

    def validate_paths(self) -> dict:
        """Check if critical paths exist.

        Returns:
            Dict with path names as keys and (exists, path) tuples as values.
        """
        return {
            "master_config": (self.master_available, self.master_path),
            "game_root": (self.game_root.exists() if self.game_root else False, self.game_root),
            "database_dir": (self.database_dir.exists() if self.database_dir else False, self.database_dir),
        }
