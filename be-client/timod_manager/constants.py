"""Application constants and mode flags."""

# Application modes
MODE_RELEASE = "RELEASE"
MODE_DEV = "DEV"

# Application info
APP_NAME = "Broken Empires Connector"
APP_VERSION = "0.1.0"  # Legacy, superseded by TIMOD_VERSION

# Unified TiMod version (from pipeline, per versioning policy)
try:
    from tw3_pipeline.mode import TIMOD_VERSION
except ImportError:
    TIMOD_VERSION = None

# Default UI configuration values (local config only)
# Paths come from master config (../config.master.ini)
DEFAULT_UI_CONFIG = {
    "ui": {
        "theme": "brokenempires",
        "language": "en",
    },
    "window": {
        "width": "1200",
        "height": "800",
    },
    "dev": {
        "show_raw_sql": "false",
        "log_level": "INFO",
    },
}

# Navigation items (label, view_name, dev_only)
NAV_ITEMS = [
    ("nav.whatif", "whatif", False),
    ("nav.account", "account", False),
    ("nav.settings", "settings", False),
    # DEV only items below
    ("nav.status", "status", True),
    ("nav.campaign_explorer", "campaign_explorer", True),
    ("nav.campaigns", "campaigns", True),
    ("nav.explorer", "explorer", True),
]

# API defaults
DEFAULT_API_BASE_URL = "https://api.broken-empires.com/v1"
DEFAULT_API_BASE_URL_DEV = "http://localhost:8000/api/v1"

# Web frontend defaults
DEFAULT_WEB_BASE_URL = "https://broken-empires.com"
DEFAULT_WEB_BASE_URL_DEV = "http://localhost:5173"

# Environment constants
ENV_LOCAL = "local"
ENV_PREPROD = "preprod"
ENV_PROD = "prod"
ENV_CHOICES = [ENV_LOCAL, ENV_PREPROD, ENV_PROD]

# Preprod URLs
DEFAULT_API_BASE_URL_PREPROD = "https://dev.broken-empires.com/api/v1"
DEFAULT_WEB_BASE_URL_PREPROD = "https://dev.broken-empires.com"
