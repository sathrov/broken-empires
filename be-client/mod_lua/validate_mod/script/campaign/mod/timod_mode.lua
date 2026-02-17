-- timod_mode.lua
-- Detection du mode pipeline via conf_timod.json
-- Reads game_compat and writes mod_version back as diagnostic.
--
-- Le CLI ecrit conf_timod.json a la racine de l'exchange folder.
-- Ce module le lit une fois au demarrage et cache le resultat.
-- Absence du fichier = mode "standard".

require("json")
local config = require("config")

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
        out("TIMOD [mode] WARNING: Cannot encode conf_timod.json for write-back")
        return
    end

    local ok_write, write_err = pcall(function()
        local file, err = io.open(path, "w")
        if not file then
            out("TIMOD [mode] WARNING: Cannot open conf_timod.json for writing: " .. tostring(err))
            return
        end
        file:write(json_text)
        file:close()
    end)

    if not ok_write then
        out("TIMOD [mode] WARNING: Error writing conf_timod.json: " .. tostring(write_err))
        return
    end

    out("TIMOD [mode] Wrote mod_version=" .. tostring(TIMOD_VERSION) .. " to conf_timod.json")
end

--------------------------------------------------------------------------------
-- PUBLIC API
--------------------------------------------------------------------------------

--- Lit conf_timod.json et stocke le mode dans _G.timod_mode
-- Also reads game_compat and writes mod_version back.
-- Appeler une seule fois au demarrage (world_is_created)
function load_timod_mode()
    local path = config.conf_timod_path
    local file = io.open(path, "r")

    if not file then
        _G.timod_mode = MODE_STANDARD
        _G.timod_game_compat = "unknown"
        out("TIMOD [mode] conf_timod.json not found, defaulting to: " .. MODE_STANDARD)
        return
    end

    local content = file:read("*a")
    file:close()

    if not content or content == "" then
        _G.timod_mode = MODE_STANDARD
        _G.timod_game_compat = "unknown"
        out("TIMOD [mode] conf_timod.json empty, defaulting to: " .. MODE_STANDARD)
        return
    end

    local ok, parsed = pcall(json_to_table, content)
    if not ok or not parsed then
        _G.timod_mode = MODE_STANDARD
        _G.timod_game_compat = "unknown"
        out("TIMOD [mode] conf_timod.json parse error, defaulting to: " .. MODE_STANDARD)
        return
    end

    -- Mode detection
    local db_format = parsed.db_format
    if db_format == MODE_CUSTOM_CAMPAIGN then
        _G.timod_mode = MODE_CUSTOM_CAMPAIGN
    else
        _G.timod_mode = MODE_STANDARD
    end

    out("TIMOD [mode] Detected mode: " .. _G.timod_mode)

    -- Schema version (existing)
    local schema_version = parsed.db_schema_version or "unknown"
    out("TIMOD [mode] Schema version: " .. tostring(schema_version))

    -- Game compatibility version (new - S1)
    _G.timod_game_compat = parsed.game_compat or "unknown"
    out("TIMOD [mode] Game compat: " .. tostring(_G.timod_game_compat))

    -- Write mod_version back to conf_timod.json as diagnostic (S2)
    write_mod_version_to_conf(path, parsed)
end

--- Retourne le mode courant
-- @return string "standard" ou "custom_campaign"
function get_timod_mode()
    return _G.timod_mode or MODE_STANDARD
end

--- Teste si le mode est custom_campaign
-- @return boolean
function is_custom_campaign()
    return get_timod_mode() == MODE_CUSTOM_CAMPAIGN
end

--- Retourne la version de compatibilite jeu lue depuis conf_timod.json
-- @return string Game version (e.g. "7.0.3") or "unknown"
function get_game_compat()
    return _G.timod_game_compat or "unknown"
end

--- Retourne la version du mod TiMod (integer counter)
-- @return number TIMOD_VERSION
function get_timod_version()
    return TIMOD_VERSION
end
