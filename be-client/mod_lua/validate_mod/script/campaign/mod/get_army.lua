------------------------------------------------------------------------
-- get_army.lua
--
-- Purpose:
-- Extracts all army data from the campaign.
-- An "army" is any military force (field armies and garrisons).
-- Character data is NOT included here (handled by get_all_characters.lua).
--
-- Main functions:
-- - get_all_armies()           : Extracts all armies in the campaign.
-- - get_all_army_units()       : Extracts all units from all armies.
-- - write_armies_to_json()     : Writes armies.json for current turn.
-- - write_army_units_to_json() : Writes army_units.json for current turn.
--
-- Output: Two self-descriptive JSON files per turn:
-- - timod/exchange/<campaign_id>/turn_<N>/armies.json
-- - timod/exchange/<campaign_id>/turn_<N>/army_units.json
------------------------------------------------------------------------

require("json")
require("campaign_state")
local config = require("config")

--------------------------------------------------------------------------------
-- TABLE SCHEMAS
--------------------------------------------------------------------------------

-- SQLite schema for armies table
local ARMIES_SCHEMA = {
    table = "armies",
    primary_key = {"army_cqi"},
    columns = {
        army_cqi = "INTEGER NOT NULL",
        faction_key = "TEXT NOT NULL",
        is_garrison = "INTEGER NOT NULL",      -- 0 or 1
        has_general = "INTEGER NOT NULL",      -- 0 or 1
        general_cqi = "INTEGER",               -- NULL if no general
        pos_x = "REAL",
        pos_y = "REAL",
        region_key = "TEXT",
        stance_key = "TEXT",
        upkeep = "INTEGER",
        unit_count = "INTEGER NOT NULL"
    }
}

-- SQLite schema for army_units table
local ARMY_UNITS_SCHEMA = {
    table = "army_units",
    primary_key = {"unit_cqi"},
    columns = {
        unit_cqi = "INTEGER NOT NULL",
        army_cqi = "INTEGER NOT NULL",         -- FK to armies
        unit_key = "TEXT NOT NULL",
        health_percent = "REAL"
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

--- Extracts unit data from a military force.
-- @param army MILITARY_FORCE_SCRIPT_INTERFACE The military force.
-- @param army_cqi number The army's CQI for reference.
-- @return table Array of unit records.
local function extract_units_from_army(army, army_cqi)
    local units_data = {}
    local unit_list = army:unit_list()

    for i = 0, unit_list:num_items() - 1 do
        local unit = unit_list:item_at(i)
        if unit and not unit:is_null_interface() then
            table.insert(units_data, {
                unit_cqi = unit:command_queue_index(),
                army_cqi = army_cqi,
                unit_key = unit:unit_key(),
                health_percent = unit:percentage_proportion_of_full_strength()
            })
        end
    end

    return units_data
end

--- Extracts army data from a military force.
-- @param army MILITARY_FORCE_SCRIPT_INTERFACE The military force.
-- @param is_garrison boolean Whether this is a garrison army.
-- @param pos_x number X position (for garrisons from settlement).
-- @param pos_y number Y position (for garrisons from settlement).
-- @param region_key string Region key (for garrisons).
-- @return table Army record.
local function extract_army_data(army, is_garrison, pos_x, pos_y, region_key)
    local army_cqi = army:command_queue_index()
    local faction_key = army:faction():name()
    local has_general = army:has_general()
    local general_cqi = nil
    local stance_key = army:active_stance()

    -- Get position from general if available
    if has_general and not is_garrison then
        local general = army:general_character()
        if general and not general:is_null_interface() then
            general_cqi = general:command_queue_index()
            pos_x = general:logical_position_x()
            pos_y = general:logical_position_y()
            if general:has_region() then
                region_key = general:region():name()
            end
        end
    end

    return {
        army_cqi = army_cqi,
        faction_key = faction_key,
        is_garrison = is_garrison and 1 or 0,
        has_general = has_general and 1 or 0,
        general_cqi = general_cqi,
        pos_x = pos_x,
        pos_y = pos_y,
        region_key = region_key or "",
        stance_key = is_garrison and "GARRISON" or (stance_key or ""),
        upkeep = army:upkeep(),
        unit_count = army:unit_list():num_items()
    }
end

--------------------------------------------------------------------------------
-- PUBLIC FUNCTIONS
--------------------------------------------------------------------------------

--- Retrieves all armies (field armies + garrisons) from all factions.
-- @return table armies_data Array of army records.
-- @return table units_data Array of unit records.
function get_all_armies()
    out("TIMOD [get_army] Extracting all armies...")

    local armies_data = {}
    local units_data = {}

    local faction_list = cm:model():world():faction_list()

    for i = 0, faction_list:num_items() - 1 do
        local faction = faction_list:item_at(i)
        if faction and not faction:is_null_interface() then
            local faction_key = faction:name()

            -- Extract field armies
            local military_forces = faction:military_force_list()
            for j = 0, military_forces:num_items() - 1 do
                local army = military_forces:item_at(j)
                if army and not army:is_null_interface() then
                    -- Only include armies with generals (field armies)
                    if army:has_general() then
                        local general = army:general_character()
                        if general and not general:is_null_interface() then
                            -- Check if it's a real army (not embedded)
                            if cm:char_is_general_with_army(general) then
                                local army_record = extract_army_data(army, false, 0, 0, "")
                                table.insert(armies_data, army_record)

                                -- Extract units
                                local army_units = extract_units_from_army(army, army:command_queue_index())
                                for _, unit in ipairs(army_units) do
                                    table.insert(units_data, unit)
                                end
                            end
                        end
                    end
                end
            end

            -- Extract garrisons from regions owned by this faction
            local regions = faction:region_list()
            for j = 0, regions:num_items() - 1 do
                local region = regions:item_at(j)
                if region and not region:is_null_interface() then
                    local garrison_residence = region:garrison_residence()
                    if garrison_residence and not garrison_residence:is_null_interface() then
                        local garrison_army = cm:get_armed_citizenry_from_garrison(garrison_residence, false)
                        if garrison_army and not garrison_army:is_null_interface() then
                            -- Get position from settlement
                            local settlement = region:settlement()
                            local pos_x, pos_y = 0, 0
                            if settlement and not settlement:is_null_interface() then
                                pos_x = settlement:logical_position_x()
                                pos_y = settlement:logical_position_y()
                            end

                            local army_record = extract_army_data(garrison_army, true, pos_x, pos_y, region:name())
                            table.insert(armies_data, army_record)

                            -- Extract units
                            local garrison_units = extract_units_from_army(garrison_army, garrison_army:command_queue_index())
                            for _, unit in ipairs(garrison_units) do
                                table.insert(units_data, unit)
                            end
                        end
                    end
                end
            end
        end
    end

    out("TIMOD [get_army] Extracted " .. #armies_data .. " armies, " .. #units_data .. " units")
    return armies_data, units_data
end

--- Writes armies.json for the current turn.
-- Path: timod/exchange/<campaign_id>/turn_<N>/armies.json
function write_armies_to_json()
    out("TIMOD [get_army] Starting armies export...")

    local turn = cm:turn_number()
    local turn_path = get_turn_path(turn)

    if not turn_path then
        out("TIMOD [get_army] ERROR: Turn path not available - campaign_id initialized?")
        return
    end

    local armies_data, units_data = get_all_armies()

    -- Write armies.json
    local context = get_context()
    local armies_output = create_auto_descriptive_json(ARMIES_SCHEMA, context, armies_data)
    local armies_json = table_to_json(armies_output)
    local armies_path = turn_path .. "armies.json"

    -- Note: turn folder created at init_turn_folder, no ensure_parent_exists needed

    local file, err = io.open(armies_path, "w")
    if file then
        file:write(armies_json)
        file:close()
        out("TIMOD [get_army] armies.json (" .. #armies_data .. " rows) -> " .. armies_path)
    else
        out("TIMOD [get_army] ERROR writing " .. armies_path .. ": " .. tostring(err))
    end

    -- Write army_units.json
    local units_output = create_auto_descriptive_json(ARMY_UNITS_SCHEMA, context, units_data)
    local units_json = table_to_json(units_output)
    local units_path = turn_path .. "army_units.json"

    local file2, err2 = io.open(units_path, "w")
    if file2 then
        file2:write(units_json)
        file2:close()
        out("TIMOD [get_army] army_units.json (" .. #units_data .. " rows) -> " .. units_path)
    else
        out("TIMOD [get_army] ERROR writing " .. units_path .. ": " .. tostring(err2))
    end
end