-- campaign_state.lua
-- Campaign identity management and dynamic path construction
--
-- This module generates a unique ID per campaign (camp_YYYYMMDD_HHMMSS)
-- and provides functions to build export paths per turn.
--
-- Usage:
--   require("campaign_state")
--   init_campaign_id()                    -- Call ONCE at startup
--   local id = get_campaign_id()          -- Retrieve the in-memory ID
--   local path = get_turn_path(5)         -- "timod/exchange/camp_.../turn_5/"

local config = require("config")
require("json")

-- Module tag for timod_log
local M = "campaign_state"

--------------------------------------------------------------------------------
-- GLOBAL STORAGE
--------------------------------------------------------------------------------

-- Campaign ID is stored globally to persist for the entire session
-- Initialized to nil, generated once by init_campaign_id()
_G.timod_campaign_id = _G.timod_campaign_id or nil

--------------------------------------------------------------------------------
-- PRIVATE FUNCTIONS
--------------------------------------------------------------------------------

-- Generates a timestamp in YYYYMMDD_HHMMSS format
local function generate_timestamp()
    local date_info = os.date("*t")
    return string.format("%04d%02d%02d_%02d%02d%02d",
        date_info.year,
        date_info.month,
        date_info.day,
        date_info.hour,
        date_info.min,
        date_info.sec
    )
end

-- Generates an ISO8601 timestamp for JSON files
local function get_iso8601_timestamp()
    local date_info = os.date("*t")
    return string.format("%04d-%02d-%02dT%02d:%02d:%02dZ",
        date_info.year,
        date_info.month,
        date_info.day,
        date_info.hour,
        date_info.min,
        date_info.sec
    )
end

--------------------------------------------------------------------------------
-- CONSTANTS
--------------------------------------------------------------------------------

-- Key for the campaign_manager save system
local SAVED_VALUE_KEY = "timod_campaign_id"

--------------------------------------------------------------------------------
-- PUBLIC FUNCTIONS
--------------------------------------------------------------------------------

--- Generates and saves the campaign ID (NEW CAMPAIGN ONLY)
-- Called from FirstTickAfterNewCampaignStarted
-- Format: camp_YYYYMMDD_HHMMSS
-- Uses cm:set_saved_value() to persist in the save file
function create_campaign_id()
    local campaign_id = "camp_" .. generate_timestamp()

    -- Save to the game's save system
    cm:set_saved_value(SAVED_VALUE_KEY, campaign_id)

    -- Store in memory for the session
    _G.timod_campaign_id = campaign_id

    timod_log("INFO", M, "NEW Campaign ID created: " .. campaign_id)
    return campaign_id
end

--- Loads the campaign ID from save (EVERY LOAD)
-- Called from FirstTickAfterWorldCreated
-- Uses cm:get_saved_value() to retrieve the saved ID
function load_campaign_id()
    local saved_id = cm:get_saved_value(SAVED_VALUE_KEY)

    if saved_id then
        _G.timod_campaign_id = saved_id
        timod_log("INFO", M, "Campaign ID loaded from save: " .. saved_id)
        return saved_id
    else
        -- Fallback: old save without ID? Generate a new one
        timod_log("WARN", M, "No saved campaign ID found, creating new one")
        return create_campaign_id()
    end
end

--- Returns the campaign ID stored in memory
-- @return string|nil The campaign ID or nil if not initialized
function get_campaign_id()
    if not _G.timod_campaign_id then
        timod_log("WARN", M, "Campaign ID not in memory, call load_campaign_id() first")
    end
    return _G.timod_campaign_id
end

--- Builds the campaign directory path
-- @return string "timod/exchange/<campaign_id>/"
function get_campaign_path()
    local campaign_id = get_campaign_id()
    if not campaign_id then
        return nil
    end
    return config.exchange_path .. campaign_id .. "/"
end

--- Builds the directory path for a specific turn
-- @param turn_number number The turn number
-- @return string "timod/exchange/<campaign_id>/turn_<N>/"
function get_turn_path(turn_number)
    local campaign_path = get_campaign_path()
    if not campaign_path then
        return nil
    end
    return campaign_path .. "turn_" .. tostring(turn_number) .. "/"
end

--- Returns the path to the active_campaign.json file
-- @return string "timod/exchange/active_campaign.json"
function get_active_campaign_file()
    return config.exchange_path .. "active_campaign.json"
end

--- Returns an ISO8601 timestamp for JSON files
-- @return string "YYYY-MM-DDTHH:MM:SSZ"
function get_iso_timestamp()
    return get_iso8601_timestamp()
end

--- Returns the data for active_campaign.json
-- @param campaign_type string The campaign key (e.g., "wh3_main_combi_map")
-- @return table Formatted data for JSON
function get_active_campaign_data(campaign_type)
    return {
        campaign_id = get_campaign_id(),
        campaign_type = campaign_type or "unknown",
        started_at = get_iso8601_timestamp()
    }
end

--------------------------------------------------------------------------------
-- FILE WRITING
--------------------------------------------------------------------------------

--- Writes the active_campaign.json file
-- Called each session (FirstTickAfterWorldCreated)
-- Tells the pipeline which campaign is active
function write_active_campaign()
    local campaign_id = get_campaign_id()
    if not campaign_id then
        timod_log("ERROR", M, "Cannot write active_campaign.json - no campaign_id")
        return false
    end

    local campaign_type = cm:get_campaign_name()
    local data = get_active_campaign_data(campaign_type)
    local file_path = get_active_campaign_file()

    -- Note: exchange folder created at init, no ensure_parent_exists needed

    local json_text = table_to_json(data)
    local file, err = io.open(file_path, "w")

    if file then
        file:write(json_text)
        file:close()
        timod_log("INFO", M, "active_campaign.json -> " .. file_path)
        timod_log("INFO", M, "  campaign_id = " .. campaign_id)
        timod_log("INFO", M, "  campaign_type = " .. campaign_type)
        return true
    else
        timod_log("ERROR", M, "Writing " .. file_path .. ": " .. tostring(err))
        return false
    end
end

--------------------------------------------------------------------------------
-- FOLDER INITIALIZATION (performance optimization)
--------------------------------------------------------------------------------

--- Creates base exchange folders at startup.
-- Call once in world_is_created after load_campaign_id.
-- Avoids os.execute calls during data export.
--
-- Optimization: If the campaign_id was loaded from a save (not freshly created),
-- the folders already exist from a previous session. Skip os.execute(mkdir) calls
-- to avoid flashing CMD windows on every battle return / campaign map reload.
function init_exchange_folders()
    local campaign_path = get_campaign_path()
    if not campaign_path then
        timod_log("WARN", M, "Cannot init folders - campaign_id not ready")
        return false
    end

    -- Check if this is a returning session (folders already exist from a previous load)
    if _G.timod_folders_initialized then
        timod_log("INFO", M, "Exchange folders already initialized this session - skipping mkdir")
        return true
    end

    -- Verify if directories already exist using io.open write-probe (no CMD window)
    local probe_path = campaign_path .. "_dir_probe"
    local probe_file = io.open(probe_path, "w")
    if probe_file then
        probe_file:close()
        os.remove(probe_path)
        timod_log("INFO", M, "Exchange folders already exist - skipping mkdir")
        _G.timod_folders_initialized = true
        return true
    end

    -- Folders may not exist yet (new campaign or first load) - create them
    config.ensure_directory_exists(config.exchange_path)
    config.ensure_directory_exists(campaign_path)
    _G.timod_folders_initialized = true

    timod_log("INFO", M, "Exchange folders created")
    return true
end

--- Creates turn folder at start of each turn.
-- Call once at beginning of world_start_a_new_round.
-- Uses io.open probe to skip mkdir if folder already exists (avoids CMD flash).
-- @param turn number The turn number.
function init_turn_folder(turn)
    local turn_path = get_turn_path(turn)
    if not turn_path then
        timod_log("WARN", M, "Cannot init turn folder - campaign_id not ready")
        return false
    end

    -- Probe: try writing a temp file to check if turn folder exists (no CMD window)
    local probe_path = turn_path .. "_dir_probe"
    local probe_file = io.open(probe_path, "w")
    if probe_file then
        probe_file:close()
        os.remove(probe_path)
        timod_log("INFO", M, "Turn folder already exists: " .. turn_path)
        return true
    end

    config.ensure_directory_exists(turn_path)
    timod_log("INFO", M, "Turn folder created: " .. turn_path)
    return true
end
