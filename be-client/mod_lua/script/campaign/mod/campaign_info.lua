-- campaign_info.lua
-- Exports campaign metadata at startup
-- Format: Self-descriptive JSON for SQLite database initialization
--
-- JSON structure:
--   _meta    : type "metadata", table "_campaign_info"
--   _context : turn, campaign_type, generated_at
--   data     : object (not array) with campaign metadata
--
-- Called once at the FirstTickAfterWorldCreated event

require("json")
require("campaign_state")
local config = require("config")
local timod_utils = require("timod_utils")

-- Module tag for timod_log
local M = "campaign_info"

--------------------------------------------------------------------------------
-- TODO: Find a way to retrieve difficulty_battle
--
-- Battle difficulty is not accessible from the campaign context.
-- It is only available in battle via army:army_handicap()
-- Battle values: 1=easy, 0=normal, -1=hard, -2=very hard
--
-- Possible approaches:
-- 1. Read a saved variable from the first battle
-- 2. Use an effect bundle or script value
-- 3. Parse game configuration files
-- 4. Ask the user via UI (inelegant)
--
-- For now, this field is not exported. The limitation is documented.
--------------------------------------------------------------------------------

-- TIMOD_VERSION is defined in timod_mode.lua and exposed via get_timod_version().
-- At runtime (callback time), that global is available from the shared _G.
-- Fallback to 0 if somehow unavailable (should not happen).

-- Retrieves campaign metadata
local function get_campaign_metadata()
    local player_faction_key = cm:get_local_faction_name()

    return {
        player_faction = player_faction_key,
        difficulty_campaign = cm:get_difficulty(true),
        --difficulty_battle = "unknown",  -- TODO: see comment at top of file
        game_version = common.game_version(),
        mod_version = (get_timod_version and get_timod_version()) or 0
    }
end

-- Creates the JSON structure for campaign_info (metadata format)
local function create_campaign_info_json(context, metadata)
    return {
        _meta = {
            table = "_campaign_info",
            type = "metadata",
            schema_version = (get_db_schema_version and get_db_schema_version()) or "1"
        },
        _context = context,
        data = metadata  -- Object, not array (metadata)
    }
end

-- Exports campaign info to campaign_info.json
-- Called from ManageListeners.lua at FirstTickAfterWorldCreated
-- Path: timod/exchange/<campaign_id>/campaign_info.json
function export_campaign_info()
    local campaign_path = get_campaign_path()
    if not campaign_path then
        timod_log("ERROR", M, "Campaign path not available - init_campaign_id() called?")
        return
    end

    local context = timod_utils.get_context()
    local metadata = get_campaign_metadata()
    local output = create_campaign_info_json(context, metadata)

    local json_text = table_to_json(output)
    local file_path = campaign_path .. "campaign_info.json"

    -- Note: campaign folder created at init_exchange_folders, no ensure_parent_exists needed

    local file, err = io.open(file_path, "w")
    if file then
        file:write(json_text)
        file:close()
        timod_log("INFO", M, "campaign_info.json -> " .. file_path)
        timod_log("INFO", M, "  player_faction = " .. metadata.player_faction)
        timod_log("INFO", M, "  difficulty_campaign = " .. metadata.difficulty_campaign)
    else
        timod_log("ERROR", M, "Writing " .. file_path .. ": " .. tostring(err))
    end
end
