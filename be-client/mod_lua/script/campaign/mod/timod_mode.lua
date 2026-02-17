-- timod_mode.lua
-- Pipeline mode detection via conf_timod.json
-- Reads game_compat, debug flag, and writes mod_version back as diagnostic.
--
-- The CLI writes conf_timod.json at the exchange folder root.
-- This module reads it once at startup and caches the result.
-- Missing file = "standard" mode, debug disabled.

require("json")
local config = require("config")

-- Module tag for timod_log
local M = "mode"

-- Mode constants
local MODE_STANDARD = "standard"
local MODE_CUSTOM_CAMPAIGN = "custom_campaign"

-- Unified TiMod version (integer counter, matches pipeline TIMOD_VERSION)
local TIMOD_VERSION = 1

--------------------------------------------------------------------------------
-- LOCAL HELPERS
--------------------------------------------------------------------------------

--- Write mod_version back to conf_timod.json as diagnostic
-- Reads existing content, adds mod_version, writes back.
-- @param path string Path to conf_timod.json
-- @param parsed table Already-parsed JSON table from the file
local function write_mod_version_to_conf(path, parsed)
    parsed.mod_version = TIMOD_VERSION

    local ok_encode, json_text = pcall(table_to_json, parsed)
    if not ok_encode or not json_text then
        timod_log("WARN", M, "Cannot encode conf_timod.json for write-back")
        return
    end

    local ok_write, write_err = pcall(function()
        local file, err = io.open(path, "w")
        if not file then
            timod_log("WARN", M, "Cannot open conf_timod.json for writing: " .. tostring(err))
            return
        end
        file:write(json_text)
        file:close()
    end)

    if not ok_write then
        timod_log("WARN", M, "Error writing conf_timod.json: " .. tostring(write_err))
        return
    end

    timod_log("INFO", M, "Wrote mod_version=" .. tostring(TIMOD_VERSION) .. " to conf_timod.json")
end

--------------------------------------------------------------------------------
-- PUBLIC API
--------------------------------------------------------------------------------

--- Reads conf_timod.json and stores the mode in _G.timod_mode
-- Also reads game_compat, debug flag, and writes mod_version back.
-- Call once at startup (world_is_created)
function load_timod_mode()
    local path = config.conf_timod_path
    local file = io.open(path, "r")

    if not file then
        _G.timod_mode = MODE_STANDARD
        _G.timod_game_compat = "unknown"
        _G.timod_debug_mode = false
        _G.timod_db_schema_version = "1"
        timod_log("INFO", M, "conf_timod.json not found, defaulting to: " .. MODE_STANDARD)
        return
    end

    local content = file:read("*a")
    file:close()

    if not content or content == "" then
        _G.timod_mode = MODE_STANDARD
        _G.timod_game_compat = "unknown"
        _G.timod_debug_mode = false
        _G.timod_db_schema_version = "1"
        timod_log("INFO", M, "conf_timod.json empty, defaulting to: " .. MODE_STANDARD)
        return
    end

    local ok, parsed = pcall(json_to_table, content)
    if not ok or not parsed then
        _G.timod_mode = MODE_STANDARD
        _G.timod_game_compat = "unknown"
        _G.timod_debug_mode = false
        _G.timod_db_schema_version = "1"
        timod_log("WARN", M, "conf_timod.json parse error, defaulting to: " .. MODE_STANDARD)
        return
    end

    -- Mode detection
    local db_format = parsed.db_format
    if db_format == MODE_CUSTOM_CAMPAIGN then
        _G.timod_mode = MODE_CUSTOM_CAMPAIGN
    else
        _G.timod_mode = MODE_STANDARD
    end

    timod_log("INFO", M, "Detected mode: " .. _G.timod_mode)

    -- Schema version — stored in _G for export modules
    _G.timod_db_schema_version = parsed.db_schema_version or "1"
    timod_log("INFO", M, "Schema version: " .. tostring(_G.timod_db_schema_version))

    -- Game compatibility version
    _G.timod_game_compat = parsed.game_compat or "unknown"
    timod_log("INFO", M, "Game compat: " .. tostring(_G.timod_game_compat))

    -- Debug mode flag
    _G.timod_debug_mode = (parsed.debug == true)
    timod_log("INFO", M, "Debug mode: " .. tostring(_G.timod_debug_mode))

    -- Write mod_version back to conf_timod.json as diagnostic
    write_mod_version_to_conf(path, parsed)
end

--- Returns the current mode
-- @return string "standard" or "custom_campaign"
function get_timod_mode()
    return _G.timod_mode or MODE_STANDARD
end

--- Tests whether the mode is custom_campaign
-- @return boolean
function is_custom_campaign()
    return get_timod_mode() == MODE_CUSTOM_CAMPAIGN
end

--- Returns the game compatibility version read from conf_timod.json
-- @return string Game version (e.g. "7.0.3") or "unknown"
function get_game_compat()
    return _G.timod_game_compat or "unknown"
end

--- Returns the TiMod mod version (integer counter)
-- @return number TIMOD_VERSION
function get_timod_version()
    return TIMOD_VERSION
end

--- Returns the database schema version from conf_timod.json
-- @return string Schema version (e.g. "1") or "1" as default
function get_db_schema_version()
    return _G.timod_db_schema_version or "1"
end

--- Returns whether debug mode is enabled
-- @return boolean True if debug mode is active
function is_debug_mode()
    return _G.timod_debug_mode == true
end
