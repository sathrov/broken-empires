------------------------------------------------------------------------
-- get_all_region_owners.lua
--
-- Purpose:
-- Extracts region ownership data (which faction owns which region).
-- Format: Self-descriptive JSON for SQLite import.
--
-- Main functions:
-- - get_all_region_owners()         : Extracts all regions with their owning faction.
-- - write_region_owners_to_json()   : Writes region_ownership.json for current turn.
--
-- Output: Self-descriptive JSON file per turn:
-- - timod/exchange/<campaign_id>/turn_<N>/region_ownership.json
--
-- JSON structure:
--   _meta    : SQLite table schema (table, primary_key, columns)
--   _context : Snapshot globals (turn, campaign_type, generated_at)
--   data     : Array of rows (without global fields)
------------------------------------------------------------------------

require("json")
require("campaign_state")
local config = require("config")
local timod_utils = require("timod_utils")

-- Module tag for timod_log
local M = "region_owners"

-- SQLite table schema definition
-- Note: faction_key can be empty string for abandoned regions (ruins)
local TABLE_SCHEMA = {
    table = "region_ownership",
    primary_key = {"region_key"},
    columns = {
        region_key = "TEXT NOT NULL",
        faction_key = "TEXT",  -- Empty string = abandoned/ruin
        building_key = "TEXT"  -- Primary slot building name, empty for ruins
    }
}

-- Retrieves the list of all regions with their owning faction
-- Note: "turn" field is not included per row; it is in _context
local function get_all_region_owners()
    local regions = cm:model():world():region_manager():region_list()
    local data = {}

    for i = 0, regions:num_items() - 1 do
        local region = regions:item_at(i)
        if region and not region:is_null_interface() then
            local faction = region:owning_faction()
            local faction_key = ""
            if faction and not faction:is_null_interface() then
                faction_key = faction:name()
            end

            -- Extract primary slot building key (empty for ruins)
            local building_key = ""
            local settlement = region:settlement()
            if settlement and not settlement:is_null_interface() then
                local primary_slot = settlement:primary_slot()
                if primary_slot and not primary_slot:is_null_interface() and primary_slot:has_building() then
                    building_key = primary_slot:building():name()
                end
            end

            -- Include all regions: owned (faction_key filled) and ruins (faction_key empty)
            table.insert(data, {
                region_key = region:name(),
                faction_key = faction_key,
                building_key = building_key
            })
        end
    end

    return data
end

-- Writes region ownership data to region_ownership.json
-- Called from ManageListeners.lua at each turn start
-- Path: timod/exchange/<campaign_id>/turn_<N>/region_ownership.json
function write_region_owners_to_json()
    local turn = cm:turn_number()
    local turn_path = get_turn_path(turn)

    if not turn_path then
        timod_log("ERROR", M, "Turn path not available - campaign_id initialized?")
        return
    end

    local context = timod_utils.get_context()
    local region_owners = get_all_region_owners()
    local output = timod_utils.create_auto_descriptive_json(TABLE_SCHEMA, context, region_owners)

    local json_text = table_to_json(output)
    local file_path = turn_path .. "region_ownership.json"

    -- Note: turn folder created at init_turn_folder, no ensure_parent_exists needed

    local file, err = io.open(file_path, "w")
    if file then
        file:write(json_text)
        file:close()
        timod_log("INFO", M, "region_ownership.json (" .. #region_owners .. " rows, turn " .. turn .. ") -> " .. file_path)
    else
        timod_log("ERROR", M, "Writing " .. file_path .. ": " .. tostring(err))
    end
end
