"""
Configuration centrale du pipeline TW3.

Reads configuration from two sources:
- config.master.ini (project root): Shared paths for all subprojects
- config.ini (local): tw3_pipeline-specific settings

Path Resolution:
- Absolute paths are used as-is
- Relative paths are resolved from config.master.ini directory (project root)
"""

from pathlib import Path
import configparser
import sys

# ============================================================================
# Configuration Files
# ============================================================================

# When frozen by PyInstaller, sys.executable is the .exe; the project root is
# the directory containing the executable.  In dev mode, derive from __file__.
if getattr(sys, "frozen", False):
    _TW3_PIPELINE_DIR = Path(sys.executable).parent
    MASTER_CONFIG_PATH = _TW3_PIPELINE_DIR / "config.master.ini"
    LOCAL_CONFIG_PATH = _TW3_PIPELINE_DIR / "config.ini"
else:
    # tw3_pipeline directory
    _TW3_PIPELINE_DIR = Path(__file__).parent
    # Master config at project root (shared by all subprojects)
    MASTER_CONFIG_PATH = _TW3_PIPELINE_DIR.parent / "config.master.ini"
    # Local config (tw3_pipeline-specific settings)
    LOCAL_CONFIG_PATH = _TW3_PIPELINE_DIR / "config.ini"

MASTER_CONFIG_DIR = MASTER_CONFIG_PATH.parent  # Base for relative path resolution

# Legacy alias for compatibility
CONFIG_INI_PATH = MASTER_CONFIG_PATH

# Project root (same as master config directory)
PROJECT_ROOT = MASTER_CONFIG_DIR

# ============================================================================
# Load Configuration Files
# ============================================================================

_master_config = configparser.ConfigParser()
_local_config = configparser.ConfigParser()

# Read master config (shared paths)
if MASTER_CONFIG_PATH.exists():
    _master_config.read(MASTER_CONFIG_PATH, encoding="utf-8")

# Read local config (tw3_pipeline-specific)
if LOCAL_CONFIG_PATH.exists():
    _local_config.read(LOCAL_CONFIG_PATH, encoding="utf-8")

# Legacy alias
_config = _master_config


def _resolve_path(rel_path: str) -> Path:
    """
    Resolve a path from config.

    - Absolute paths (C:\\..., /...) are used as-is
    - Relative paths are resolved from MASTER_CONFIG_DIR (project root)
    """
    p = Path(rel_path)
    if p.is_absolute():
        return p
    return MASTER_CONFIG_DIR / rel_path

# ============================================================================
# Paths from Master Config [paths]
# ============================================================================

GAME_ROOT = Path(_master_config.get("paths", "game_root", fallback=""))
MOD_MANAGER_SUBDIR = _master_config.get("paths", "mod_manager_subdir", fallback="")

# ============================================================================
# Local Settings from config.ini
# ============================================================================

# Version from local config (tw3_pipeline-specific)
PIPELINE_VERSION = _local_config.get("pipeline", "version", fallback="1.0.0")

# ============================================================================
# TiMod Settings (from Master Config [timod])
# ============================================================================

# Game compatibility version (MAJOR.MINOR.HOTFIX per versioning policy)
GAME_COMPAT = _master_config.get("timod", "game_compat", fallback="unknown")

# Chemin d'échange avec le mod Lua : <game_root>/<subdir>/timod/exchange/
if MOD_MANAGER_SUBDIR:
    TIMOD_ROOT = GAME_ROOT / MOD_MANAGER_SUBDIR / "timod"
else:
    TIMOD_ROOT = GAME_ROOT / "timod"
EXCHANGE_DIR = TIMOD_ROOT / "exchange"

# Sous-dossiers d'échange
FACTIONS_DIR = EXCHANGE_DIR / "factions"
BATTLES_DIR = EXCHANGE_DIR / "battles"
MODTOBDD_DIR = EXCHANGE_DIR / "modtobdd"
INJECTION_DIR = EXCHANGE_DIR / "injection"

# Chemins des données locales du pipeline
DATA_DIR = PROJECT_ROOT / "data"
STATIC_TSV_DIR = DATA_DIR / "static_tsv"
JSON_EXPORTS_DIR = DATA_DIR / "json_exports"
DATABASES_DIR = DATA_DIR / "databases"

# Base de données statique (unique)
STATIC_DB_PATH = DATABASES_DIR / "tw3_static.db"

# Chemin de sortie du mod Lua (pour tests avec fichiers sample)
MOD_OUTPUT_DIR = PROJECT_ROOT / "mod_lua" / "output"

# ============================================================================
# TSV Importer (from Master Config [tsv_importer])
# ============================================================================

# TSV input directory (relative paths resolved from project root)
_tsv_input_rel = _master_config.get("tsv_importer", "input_dir", fallback="tw3_pipeline/tsv_importer/input")
TSV_INPUT_DIR = _resolve_path(_tsv_input_rel)

# TSV output directory
_tsv_output_rel = _master_config.get("tsv_importer", "output_dir", fallback="tw3_pipeline/tsv_importer/output")
TSV_OUTPUT_DIR = _resolve_path(_tsv_output_rel)

# Game version (for database naming)
GAME_VERSION = _master_config.get("tsv_importer", "game_version", fallback="unknown")

# ============================================================================
# Localisation Importer (from Master Config [localisation])
# ============================================================================

# Localisation source file (relative paths resolved from project root)
_loc_input_rel = _master_config.get("localisation", "input_file", fallback="")
LOC_INPUT_FILE = _resolve_path(_loc_input_rel) if _loc_input_rel else None

# Language
LOC_LANGUAGE = _master_config.get("localisation", "language", fallback="french")

# ============================================================================
# Database Directories (from Master Config [databases])
# ============================================================================

# Directory for static database (game data from RPFM)
_static_db_rel = _master_config.get("databases", "static_dir", fallback="tw3_pipeline/data/databases")
STATIC_DB_DIR = _resolve_path(_static_db_rel)

# Directory for dynamic databases (campaign turn snapshots)
_dynamic_db_rel = _master_config.get("databases", "dynamic_dir", fallback="tw3_pipeline/data/databases")
DYNAMIC_DB_DIR = _resolve_path(_dynamic_db_rel)

# Directory for localisation database
_loc_db_rel = _master_config.get("databases", "localisation_dir", fallback="tw3_pipeline/data/databases")
LOCALISATION_DB_DIR = _resolve_path(_loc_db_rel)

# ============================================================================
# Watcher Configuration (from Local Config [watcher])
# ============================================================================

# Poll interval from local config (tw3_pipeline-specific)
WATCHER_POLL_INTERVAL = _local_config.getfloat("watcher", "poll_interval", fallback=2.0)

# Configuration d'import
TSV_ENCODING = "utf-8"
TSV_DELIMITER = "\t"
JSON_ENCODING = "utf-8"

# Tables statiques prioritaires à importer
PRIORITY_STATIC_TABLES = [
    "main_units_tables",
    "factions_tables",
    "land_units_tables",
    "building_level_effects",
    "regions",
    "provinces",
    "cultures",
    "character_skills",
]

# Configuration de la base de données
DB_CONFIG = {
    "timeout": 30,
    "isolation_level": None,  # Autocommit
    "check_same_thread": False,
}


def ensure_directories():
    """Crée les répertoires locaux nécessaires s'ils n'existent pas."""
    directories = [
        DATA_DIR,
        STATIC_TSV_DIR,
        JSON_EXPORTS_DIR,
        DATABASES_DIR,
        TSV_OUTPUT_DIR,
        STATIC_DB_DIR,
        DYNAMIC_DB_DIR,
        LOCALISATION_DB_DIR,
    ]
    for directory in directories:
        directory.mkdir(parents=True, exist_ok=True)


def get_turn_db_path(campaign_id: str, turn: int) -> Path:
    """
    Retourne le chemin de la base SQLite pour un tour donné.

    Convention : timod_<campaign_id>_turn_<n>.db
    Directory: DYNAMIC_DB_DIR (from config.master.ini [databases] dynamic_dir)

    Args:
        campaign_id: Identifiant unique de la campagne (ex: "camp_20260119_143000")
        turn: Numéro du tour

    Returns:
        Path vers le fichier de base de données
    """
    db_name = f"timod_{campaign_id}_turn_{turn}.db"
    return DYNAMIC_DB_DIR / db_name


def get_active_campaign_path() -> Path:
    """
    Retourne le chemin vers le fichier active_campaign.json.

    Returns:
        Path vers EXCHANGE_DIR/active_campaign.json
    """
    return EXCHANGE_DIR / "active_campaign.json"


def get_campaign_dir(campaign_id: str) -> Path:
    """
    Retourne le chemin vers le dossier d'une campagne.

    Args:
        campaign_id: Identifiant unique de la campagne (ex: "camp_20260119_143000")

    Returns:
        Path vers EXCHANGE_DIR/<campaign_id>/
    """
    return EXCHANGE_DIR / campaign_id


def get_turn_dir(campaign_id: str, turn: int) -> Path:
    """
    Retourne le chemin vers le dossier d'un tour.

    Args:
        campaign_id: Identifiant unique de la campagne
        turn: Numéro du tour

    Returns:
        Path vers EXCHANGE_DIR/<campaign_id>/turn_<n>/
    """
    return EXCHANGE_DIR / campaign_id / f"turn_{turn}"


def get_injection_dir(campaign_id: str | None = None) -> Path:
    """
    Retourne le chemin vers le dossier d'injection.

    Args:
        campaign_id: ID de campagne pour injection ciblée, ou None pour global

    Returns:
        Path vers:
        - EXCHANGE_DIR/camp_all/injection/ (global, default)
        - EXCHANGE_DIR/<campaign_id>/injection/ (ciblée)
    """
    if campaign_id:
        return EXCHANGE_DIR / campaign_id / "injection"
    else:
        return EXCHANGE_DIR / "camp_all" / "injection"


def get_turn_db_from_context(context: dict) -> Path:
    """
    Retourne le chemin de la base SQLite depuis un _context JSON.

    Args:
        context: Dictionnaire _context du JSON (turn, campaign_type, ...)

    Returns:
        Path vers le fichier de base de données

    Raises:
        ValueError: Si turn ou campaign_type manquant/invalide
    """
    turn = context.get("turn")
    campaign_type = context.get("campaign_type") or context.get("campaign_key")

    if turn is None:
        raise ValueError("_context.turn manquant")
    if not campaign_type:
        raise ValueError("_context.campaign_type manquant ou invalide")

    return get_turn_db_path(campaign_type, turn)


def get_static_db_path(version: str | None = None) -> Path:
    """
    Retourne le chemin de la base SQLite statique.

    Convention : timod_tw3_static_v<version>.db
    Directory: STATIC_DB_DIR (from config.master.ini [databases] static_dir)

    Args:
        version: Version du jeu (defaut: GAME_VERSION depuis config.master.ini)

    Returns:
        Path vers le fichier de base de donnees
    """
    v = version or GAME_VERSION
    # Nettoyer la version pour le nom de fichier (remplacer . par _)
    v_clean = v.replace(".", "_")
    db_name = f"timod_tw3_static_v{v_clean}.db"
    return STATIC_DB_DIR / db_name


def get_loc_db_path(version: str | None = None, language: str | None = None) -> Path:
    """
    Retourne le chemin de la base SQLite de localisation.

    Convention : timod_tw3_loc_v<version>_<language>.db
    Directory: LOCALISATION_DB_DIR (from config.master.ini [databases] localisation_dir)

    Args:
        version: Version du jeu (defaut: GAME_VERSION depuis config.master.ini)
        language: Langue (defaut: LOC_LANGUAGE depuis config.master.ini)

    Returns:
        Path vers le fichier de base de donnees
    """
    v = version or GAME_VERSION
    lang = language or LOC_LANGUAGE
    v_clean = v.replace(".", "_")
    db_name = f"timod_tw3_loc_v{v_clean}_{lang}.db"
    return LOCALISATION_DB_DIR / db_name
