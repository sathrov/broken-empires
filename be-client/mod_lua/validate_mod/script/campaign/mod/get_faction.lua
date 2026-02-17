------------------------------------------------------------------------
-- get_faction.lua
--
-- Purpose:
-- Extracts all faction data from the campaign.
-- Includes basic faction info, economy, and diplomatic relations.
--
-- Main functions:
-- - get_all_factions()         : Extracts all factions in the campaign.
-- - get_all_faction_relations(): Extracts diplomatic relations between factions.
-- - write_factions_to_json()   : Writes factions.json and faction_relations.json.
--
-- Output: Two self-descriptive JSON files per turn:
-- - timod/exchange/<campaign_id>/turn_<N>/factions.json
-- - timod/exchange/<campaign_id>/turn_<N>/faction_relations.json
------------------------------------------------------------------------

require("json")
require("campaign_state")
require("timod_mode")
local config = require("config")

--------------------------------------------------------------------------------
-- TABLE SCHEMAS
--------------------------------------------------------------------------------

-- SQLite schema for factions table
local FACTIONS_SCHEMA = {
    table = "factions",
    primary_key = {"faction_key"},
    columns = {
        faction_key = "TEXT NOT NULL",
        is_human = "INTEGER NOT NULL",         -- 0 or 1
        is_dead = "INTEGER NOT NULL",          -- 0 or 1
        is_vassal = "INTEGER NOT NULL",        -- 0 or 1
        culture = "TEXT",
        subculture = "TEXT",
        capital_region_key = "TEXT",
        treasury = "INTEGER",
        income = "INTEGER",
        expenditure = "INTEGER",
        upkeep = "INTEGER",
        region_count = "INTEGER NOT NULL",
        army_count = "INTEGER NOT NULL",
        imperium_level = "INTEGER"
    }
}

-- SQLite schema for factions table (custom_campaign mode: minimal fields)
local FACTIONS_SCHEMA_CUSTOM = {
    table = "factions",
    primary_key = {"faction_key"},
    columns = {
        faction_key = "TEXT NOT NULL",
        capital_region_key = "TEXT",
        is_dead = "INTEGER NOT NULL",
        region_count = "INTEGER NOT NULL"
    }
}

-- SQLite schema for faction_relations table
local FACTION_RELATIONS_SCHEMA = {
    table = "faction_relations",
    primary_key = {"faction_key", "target_faction_key", "relation_type"},
    columns = {
        faction_key = "TEXT NOT NULL",
        target_faction_key = "TEXT NOT NULL",
        relation_type = "TEXT NOT NULL"        -- war, alliance, defensive_alliance, military_alliance, trade, non_aggression, military_access
    }
}

--------------------------------------------------------------------------------
-- PRIVATE FUNCTIONS
--------------------------------------------------------------------------------

--- Builds context data for JSON export.
-- @return table Context with turn, campaign_type, generated_at.
local function get_context()
    return {
        turn = cm:turn_number(),
        campaign_type = cm:get_campaign_name(),
        generated_at = os.date("!%Y-%m-%dT%H:%M:%SZ")
    }
end

--- Creates self-descriptive JSON structure.
-- @param schema table The table schema (_meta).
-- @param context table The context data (_context).
-- @param data table The array of records.
-- @return table The complete JSON structure.
local function create_auto_descriptive_json(schema, context, data)
    return {
        _meta = {
            table = schema.table,
            primary_key = schema.primary_key,
            columns = schema.columns,
            row_count = #data
        },
        _context = context,
        data = data
    }
end

--- Extracts relations from a faction list and adds them to relations_data.
-- @param faction_key string The source faction key.
-- @param faction_list FACTION_LIST_SCRIPT_INTERFACE List of related factions.
-- @param relation_type string The type of relation.
-- @param relations_data table The array to add relations to.
local function extract_relations(faction_key, faction_list, relation_type, relations_data)
    -- Safety check: some API calls may return nil or invalid objects
    if not faction_list then
        return
    end

    -- Check if is_null_interface exists before calling it
    if faction_list.is_null_interface and faction_list:is_null_interface() then
        return
    end

    -- Check if num_items exists (valid list interface)
    if not faction_list.num_items then
        return
    end

    for i = 0, faction_list:num_items() - 1 do
        local target = faction_list:item_at(i)
        if target and (not target.is_null_interface or not target:is_null_interface()) then
            table.insert(relations_data, {
                faction_key = faction_key,
                target_faction_key = target:name(),
                relation_type = relation_type
            })
        end
    end
end

--------------------------------------------------------------------------------
-- PUBLIC FUNCTIONS
--------------------------------------------------------------------------------

--- Retrieves all factions from the campaign.
-- @return table factions_data Array of faction records.
-- @return table relations_data Array of relation records.
function get_all_factions()
    out("TIMOD [get_faction] Extracting all factions...")

    local factions_data = {}
    local relations_data = {}

    local faction_list = cm:model():world():faction_list()

    for i = 0, faction_list:num_items() - 1 do
        local faction = faction_list:item_at(i)
        if faction and not faction:is_null_interface() then
            local faction_key = faction:name()

            -- Get capital region
            local capital_region_key = ""
            if faction:has_home_region() then
                local home_region = faction:home_region()
                if home_region and not home_region:is_null_interface() then
                    capital_region_key = home_region:name()
                end
            end

            -- Count armies (military forces with generals)
            local army_count = 0
            local military_forces = faction:military_force_list()
            for j = 0, military_forces:num_items() - 1 do
                local force = military_forces:item_at(j)
                if force and not force:is_null_interface() and force:has_general() then
                    army_count = army_count + 1
                end
            end

            -- Build faction record (minimal in custom_campaign mode)
            local faction_record
            local custom = is_custom_campaign()

            if custom then
                faction_record = {
                    faction_key = faction_key,
                    capital_region_key = capital_region_key,
                    is_dead = faction:is_dead() and 1 or 0,
                    region_count = faction:region_list():num_items()
                }
            else
                faction_record = {
                    faction_key = faction_key,
                    is_human = faction:is_human() and 1 or 0,
                    is_dead = faction:is_dead() and 1 or 0,
                    is_vassal = faction:is_vassal() and 1 or 0,
                    culture = faction:culture(),
                    subculture = faction:subculture(),
                    capital_region_key = capital_region_key,
                    treasury = faction:treasury(),
                    income = faction:income(),
                    expenditure = faction:expenditure(),
                    upkeep = faction:upkeep(),
                    region_count = faction:region_list():num_items(),
                    army_count = army_count,
                    imperium_level = faction:imperium_level()
                }
            end
            table.insert(factions_data, faction_record)

            -- Extract diplomatic relations (only for living factions, not in custom mode)
            if not custom and not faction:is_dead() then
                extract_relations(faction_key, faction:factions_at_war_with(), "war", relations_data)
                extract_relations(faction_key, faction:factions_allied_with(), "alliance", relations_data)
                extract_relations(faction_key, faction:factions_defensive_allies_with(), "defensive_alliance", relations_data)
                extract_relations(faction_key, faction:factions_military_allies_with(), "military_alliance", relations_data)
                extract_relations(faction_key, faction:factions_trading_with(), "trade", relations_data)
                extract_relations(faction_key, faction:factions_non_aggression_pact_with(), "non_aggression", relations_data)
                extract_relations(faction_key, faction:factions_military_access_pact_with(), "military_access", relations_data)
            end
        end
    end

    out("TIMOD [get_faction] Extracted " .. #factions_data .. " factions, " .. #relations_data .. " relations")
    return factions_data, relations_data
end

--- Writes factions.json and faction_relations.json for the current turn.
-- Path: timod/exchange/<campaign_id>/turn_<N>/factions.json
-- Path: timod/exchange/<campaign_id>/turn_<N>/faction_relations.json
function write_factions_to_json()
    out("TIMOD [get_faction] Starting factions export...")

    local turn = cm:turn_number()
    local turn_path = get_turn_path(turn)

    if not turn_path then
        out("TIMOD [get_faction] ERROR: Turn path not available - campaign_id initialized?")
        return
    end

    local custom = is_custom_campaign()
    local factions_data, relations_data = get_all_factions()

    -- Write factions.json (use minimal schema in custom mode)
    local context = get_context()
    local schema = custom and FACTIONS_SCHEMA_CUSTOM or FACTIONS_SCHEMA
    local factions_output = create_auto_descriptive_json(schema, context, factions_data)
    local factions_json = table_to_json(factions_output)
    local factions_path = turn_path .. "factions.json"

    -- Note: turn folder created at init_turn_folder, no ensure_parent_exists needed

    local file, err = io.open(factions_path, "w")
    if file then
        file:write(factions_json)
        file:close()
        out("TIMOD [get_faction] factions.json (" .. #factions_data .. " rows) -> " .. factions_path)
    else
        out("TIMOD [get_faction] ERROR writing " .. factions_path .. ": " .. tostring(err))
    end

    -- Write faction_relations.json (skip entirely in custom mode)
    if not custom then
        local relations_output = create_auto_descriptive_json(FACTION_RELATIONS_SCHEMA, context, relations_data)
        local relations_json = table_to_json(relations_output)
        local relations_path = turn_path .. "faction_relations.json"

        local file2, err2 = io.open(relations_path, "w")
        if file2 then
            file2:write(relations_json)
            file2:close()
            out("TIMOD [get_faction] faction_relations.json (" .. #relations_data .. " rows) -> " .. relations_path)
        else
            out("TIMOD [get_faction] ERROR writing " .. relations_path .. ": " .. tostring(err2))
        end
    end
end