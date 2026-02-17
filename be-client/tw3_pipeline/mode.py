"""
Pipeline execution mode definitions.

Modes:
- standard: Default mode, full data processing
- custom_campaign: Restricted mode for Start Custom Campaign
"""

import json
from pathlib import Path

STANDARD = "standard"
CUSTOM_CAMPAIGN = "custom_campaign"

VALID_MODES = {STANDARD, CUSTOM_CAMPAIGN}

DB_SCHEMA_VERSION = "1"

# Unified TiMod version (incremental counter per versioning policy)
TIMOD_VERSION = 2


def validate_mode(mode: str) -> str:
    """
    Validate and return the mode string.

    Raises:
        ValueError: If mode is not valid
    """
    if mode not in VALID_MODES:
        raise ValueError(
            f"Invalid mode '{mode}'. Valid modes: {', '.join(sorted(VALID_MODES))}"
        )
    return mode


def emit_conf_timod(exchange_dir: Path, mode: str, game_compat: str | None = None) -> Path:
    """
    Write conf_timod.json at the exchange root to inform Mod_lua of the
    current pipeline mode.

    Always overwrites to avoid stale state.

    Args:
        exchange_dir: Exchange directory root (timod/exchange/)
        mode: Current pipeline mode
        game_compat: Game compatibility version (e.g. "7.0.3").
                     If None, reads from config.

    Returns:
        Path to the written conf_timod.json
    """
    if game_compat is None:
        from tw3_pipeline.config import GAME_COMPAT
        game_compat = GAME_COMPAT

    conf_path = exchange_dir / "conf_timod.json"
    conf_data = {
        "db_format": mode,
        "db_schema_version": DB_SCHEMA_VERSION,
        "game_compat": game_compat,
    }
    exchange_dir.mkdir(parents=True, exist_ok=True)
    with open(conf_path, "w", encoding="utf-8") as f:
        json.dump(conf_data, f, indent=2, ensure_ascii=False)
    return conf_path
