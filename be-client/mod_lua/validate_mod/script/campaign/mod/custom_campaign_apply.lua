-- custom_campaign_apply.lua
-- Orchestrator for Start Custom Campaign apply logic
--
-- Purpose:
--   Reads injection files (map_ownership, factions, config) from camp_all/injection/
--   Validates completeness, then applies all changes in-game at turn 1.
--
-- IMPORTANT: Must be loaded with core:load_global_script (NOT require)
--   Uses globals from injection_pipeline.lua and timod_mode.lua.
--
-- Global functions exported:
--   run_custom_campaign_apply() - Main entry point, called at turn 1 in custom_campaign mode

require("json")
require("campaign_state")
require("timod_mode")
local config = require("config")

--------------------------------------------------------------------------------
-- CONSTANTS
--------------------------------------------------------------------------------

-- Required injection files (all must be present)
local REQUIRED_FILES = {
    "map_ownership.json",
    "factions.json",
    "next_custom_start_config.json"
}

-- Subculture -> corruption type mapping
-- Factions with these subcultures spread the corresponding corruption
local SUBCULTURE_CORRUPTION = {
    -- Vampiric
    wh_main_sc_vmp      = "wh3_main_corruption_vampiric",
    wh2_dlc11_sc_cst    = "wh3_main_corruption_vampiric",
    -- Skaven
    wh2_main_sc_skv     = "wh3_main_corruption_skaven",
    -- Chaos gods
    wh3_main_sc_nur     = "wh3_main_corruption_nurgle",
    wh3_main_sc_kho     = "wh3_main_corruption_khorne",
    wh3_main_sc_sla     = "wh3_main_corruption_slaanesh",
    wh3_main_sc_tze     = "wh3_main_corruption_tzeentch",
    -- Chaos undivided
    wh_main_sc_chs      = "wh3_main_corruption_chaos",
    wh3_main_sc_dae     = "wh3_main_corruption_chaos",
    wh_main_sc_nor      = "wh3_main_corruption_chaos",
    wh_dlc03_sc_bst     = "wh3_main_corruption_chaos",
}

-- Corruption amount to set for owning faction
local CORRUPTION_BASE_VALUE = 30

-- Pooled resource factor key used to apply scripted corruption changes.
-- Must exist in `pooled_resource_factors` (base game includes `wh2_main_resource_factor_other`).
local SCRIPTED_CORRUPTION_FACTOR_KEY = "wh2_main_resource_factor_other"

-- Max units in an army
local MAX_ARMY_UNITS = 20

--------------------------------------------------------------------------------
-- FILE I/O HELPERS
--------------------------------------------------------------------------------

--- Read and parse a JSON file
-- @param file_path string
-- @return table|nil parsed data
-- @return string|nil error message
local function read_json_file(file_path)
    local file, err = io.open(file_path, "r")
    if not file then
        return nil, "Cannot open: " .. tostring(err)
    end
    local content = file:read("*a")
    file:close()

    if not content or content == "" then
        return nil, "File is empty"
    end

    local ok, parsed = pcall(json_to_table, content)
    if not ok or not parsed then
        return nil, "Invalid JSON: " .. tostring(parsed)
    end

    return parsed, nil
end

--- Rename injection file with status prefix (DONE_ or FAIL_)
-- @param file_path string
-- @param success boolean
local function rename_with_status(file_path, success)
    local prefix = success and "DONE_" or "FAIL_"
    local dir = config.get_parent_directory(file_path)
    local filename = string.match(file_path, "[/\\]([^/\\]+)$")
    if dir and filename then
        local new_path = dir .. "/" .. prefix .. filename
        config.rename_file(file_path, new_path)
    end
end

--------------------------------------------------------------------------------
-- VALIDATION
--------------------------------------------------------------------------------

--- Check all required injection files are present
-- @param injection_dir string Path to injection directory
-- @return boolean all_present
-- @return table file_paths Map of filename -> full path
-- @return table missing List of missing filenames
local function validate_files_present(injection_dir)
    local file_paths = {}
    local missing = {}

    for _, filename in ipairs(REQUIRED_FILES) do
        local path = injection_dir .. filename
        if config.file_exists(path) then
            file_paths[filename] = path
        else
            table.insert(missing, filename)
        end
    end

    return #missing == 0, file_paths, missing
end

--- Extract data array from parsed JSON (supports both _meta and _export formats)
-- @param parsed table Parsed JSON
-- @return table|nil data array
local function extract_data(parsed)
    if parsed and parsed.data and type(parsed.data) == "table" then
        return parsed.data
    end
    return nil
end

--------------------------------------------------------------------------------
-- APPLY STEPS
--------------------------------------------------------------------------------

--- Step A: Kill dead factions (except player)
-- @param factions_data table Array of faction records from injection
-- @param player_faction string Player faction key
-- @return boolean player_is_dead True if player faction is marked dead
local function apply_kill_dead_factions(factions_data, player_faction)
    out("TIMOD [custom_apply] Step A: Kill dead factions...")
    local killed = 0
    local player_is_dead = false

    for _, faction_record in ipairs(factions_data) do
        local fk = faction_record.faction_key
        local is_dead = faction_record.is_dead

        -- Normalize is_dead (could be 1/true/"1")
        local dead = (is_dead == 1 or is_dead == true or is_dead == "1")

        if dead then
            if fk == player_faction then
                player_is_dead = true
                out("TIMOD [custom_apply]   Player faction " .. fk .. " is dead -> exception, skip kill")
            else
                local faction_obj = cm:get_faction(fk)
                if faction_obj and not faction_obj:is_null_interface() and not faction_obj:is_dead() then
                    custom_starts:kill_faction(fk)
                    killed = killed + 1
                    out("TIMOD [custom_apply]   Killed: " .. fk)
                end
            end
        end
    end

    out("TIMOD [custom_apply]   Dead factions killed: " .. killed)
    return player_is_dead
end

--- Step B: Apply region ownership transfers
-- @param map_data table Array of region records from map_ownership injection
-- @return table faction_capitals Map of faction_key -> capital_region_key (first region seen)
local function apply_region_ownership(map_data)
    out("TIMOD [custom_apply] Step B: Apply region ownership...")
    local transferred = 0
    local abandoned = 0
    local skipped = 0

    for _, row in ipairs(map_data) do
        local region_key = row.region_key
        local faction_key = row.faction_key

        if not region_key then
            skipped = skipped + 1
        else
            -- Guard: verify region exists on this map before any operation
            local region_obj = cm:get_region(region_key)
            if not region_obj or region_obj:is_null_interface() then
                out("TIMOD [custom_apply]   SKIP: Region not on map: " .. region_key)
                skipped = skipped + 1
            elseif not faction_key or faction_key == "" or faction_key == "rebels" then
                -- Abandon region (ruins)
                cm:set_region_abandoned(region_key)
                abandoned = abandoned + 1
            else
                -- Check faction exists in game
                local faction_obj = cm:get_faction(faction_key)
                if not faction_obj or faction_obj:is_null_interface() or faction_obj:is_dead() then
                    -- Faction doesn't exist or is dead -> abandon
                    cm:set_region_abandoned(region_key)
                    abandoned = abandoned + 1
                    out("TIMOD [custom_apply]   " .. region_key .. " -> abandoned (faction " .. faction_key .. " not found/dead)")
                else
                    cm:transfer_region_to_faction(region_key, faction_key)
                    cm:heal_garrison(region_obj:cqi())
                    transferred = transferred + 1
                end
            end
        end
    end

    out("TIMOD [custom_apply]   Transferred: " .. transferred .. ", Abandoned: " .. abandoned .. ", Skipped: " .. skipped)
end

--- Step B2: Set faction capitals from factions injection data
-- @param factions_data table Array of faction records
local function apply_faction_capitals(factions_data)
    out("TIMOD [custom_apply] Step B2: Set faction capitals...")
    local set_count = 0

    for _, record in ipairs(factions_data) do
        local fk = record.faction_key
        local capital = record.capital_region_key

        if fk and capital and capital ~= "" then
            local faction_obj = cm:get_faction(fk)
            local region_obj = cm:get_region(capital)

            if faction_obj and not faction_obj:is_null_interface()
               and not faction_obj:is_dead()
               and region_obj and not region_obj:is_null_interface() then
                cm:change_home_region_of_faction(faction_obj, region_obj)
                set_count = set_count + 1
            end
        end
    end

    out("TIMOD [custom_apply]   Capitals set: " .. set_count)
end

--- Step B3: Teleport all faction characters (armies + agents) to their capital region
-- @param factions_data table Array of faction records (with capital_region_key)
local function apply_teleport_armies(factions_data)
    out("TIMOD [custom_apply] Step B3: Teleport characters to capitals...")
    local teleported_armies = 0
    local teleported_agents = 0

    for _, record in ipairs(factions_data) do
        local fk = record.faction_key
        local capital = record.capital_region_key

        if fk and capital and capital ~= "" then
            local faction_obj = cm:get_faction(fk)
            if faction_obj and not faction_obj:is_null_interface() and not faction_obj:is_dead() then
                local characters = faction_obj:character_list()
                for i = 0, characters:num_items() - 1 do
                    local character = characters:item_at(i)

                    if character and not character:is_null_interface() then
                        local should_teleport = false
                        local char_type = "unknown"

                        -- Generals with armies
                        if cm:char_is_mobile_general_with_army(character) then
                            should_teleport = true
                            char_type = "army"
                        -- Agents/heroes (skip embedded and wounded)
                        elseif cm:char_is_agent(character)
                            and not character:is_wounded()
                            and not character:is_embedded_in_military_force() then
                            should_teleport = true
                            char_type = "agent"
                        end

                        if should_teleport then
                            local cqi = character:cqi()
                            local char_lookup = cm:char_lookup_str(cqi)

                            local pos_x, pos_y = cm:find_valid_spawn_location_for_character_from_settlement(
                                fk,
                                capital,
                                false,  -- not on sea
                                true,   -- in same region
                                5       -- preferred distance
                            )

                            if pos_x ~= -1 and pos_y ~= -1 then
                                cm:teleport_to(char_lookup, pos_x, pos_y)
                                if char_type == "army" then
                                    teleported_armies = teleported_armies + 1
                                else
                                    teleported_agents = teleported_agents + 1
                                end
                            else
                                out("TIMOD [custom_apply]   WARNING: No spawn for " .. char_type .. " of " .. fk .. " near " .. capital)
                            end
                        end
                    end
                end
            end
        end
    end

    out("TIMOD [custom_apply]   Teleported: " .. teleported_armies .. " armies, " .. teleported_agents .. " agents")
end

--- Step C: Apply building levels
-- @param map_data table Array of region records (with building_key)
-- @param custom_config table next_custom_start_config values
-- @param factions_data table Factions data for capital detection
local function apply_building_levels(map_data, custom_config, factions_data)
    out("TIMOD [custom_apply] Step C: Apply building levels...")

    local keep = custom_config.keep_building_levels
    local minor_level = custom_config.minor_city_level or 1
    local major_level = custom_config.major_city_level or 2
    local capital_level = custom_config.capital_level or 3

    -- Build capital lookup from factions data
    local faction_capital = {}
    for _, record in ipairs(factions_data) do
        if record.capital_region_key and record.capital_region_key ~= "" then
            faction_capital[record.faction_key] = record.capital_region_key
        end
    end

    local applied = 0

    for _, row in ipairs(map_data) do
        local region_key = row.region_key
        local faction_key = row.faction_key

        -- Only process non-ruin regions that exist and are not abandoned
        if faction_key and faction_key ~= "" and faction_key ~= "rebels" then
            local region_obj = cm:get_region(region_key)
            if region_obj and not region_obj:is_null_interface() and not region_obj:is_abandoned() then

                if keep then
                    -- Use building_key from data as-is
                    local building_key = row.building_key
                    if building_key and building_key ~= "" then
                        local ok = custom_starts:primary_slot_change(region_key, building_key)
                        if ok then
                            applied = applied + 1
                        else
                            out("TIMOD [custom_apply]   WARNING: primary_slot_change failed for " .. region_key .. " / " .. building_key)
                        end
                    end
                else
                    -- Determine target level from config
                    local target_level = minor_level
                    local settlement = region_obj:settlement()

                    if settlement and not settlement:is_null_interface() then
                        -- Check if province capital (major settlement)
                        if region_obj:is_province_capital() then
                            target_level = major_level
                        end

                        -- Check if faction capital
                        local owner = region_obj:owning_faction()
                        if owner and not owner:is_null_interface() then
                            local owner_key = owner:name()
                            if faction_capital[owner_key] == region_key then
                                target_level = capital_level
                            end
                        end

                        cm:instantly_set_settlement_primary_slot_level(settlement, target_level)
                        applied = applied + 1
                    end
                end

            end
        end
    end

    out("TIMOD [custom_apply]   Buildings applied: " .. applied .. " (keep_levels=" .. tostring(keep) .. ")")
end

--- Step D: Kill living factions with 0 regions (except player)
-- @param player_faction string Player faction key
local function apply_kill_zero_region_factions(player_faction)
    out("TIMOD [custom_apply] Step D: Kill 0-region factions...")
    local killed = 0

    local faction_list = cm:model():world():faction_list()
    for i = 0, faction_list:num_items() - 1 do
        local faction = faction_list:item_at(i)
        if faction and not faction:is_null_interface() and not faction:is_dead() then
            local fk = faction:name()
            local region_count = faction:region_list():num_items()

            if region_count == 0 and fk ~= player_faction then
                custom_starts:kill_faction(fk)
                killed = killed + 1
                out("TIMOD [custom_apply]   Killed (0 regions): " .. fk)
            end
        end
    end

    out("TIMOD [custom_apply]   0-region factions killed: " .. killed)
end

--- Step E: Apply starting money bonus
-- @param player_faction string Player faction key
-- @param custom_config table Config values
local function apply_starting_money(player_faction, custom_config)
    local bonus = custom_config.starting_money_bonus or 0
    if bonus > 0 then
        cm:treasury_mod(player_faction, bonus)
        out("TIMOD [custom_apply] Step E: Starting money +" .. bonus .. " -> " .. player_faction)
    else
        out("TIMOD [custom_apply] Step E: No starting money bonus")
    end
end

-- All corruption types to reset
local ALL_CORRUPTION_KEYS = {
    "wh3_main_corruption_chaos",
    "wh3_main_corruption_khorne",
    "wh3_main_corruption_nurgle",
    "wh3_main_corruption_slaanesh",
    "wh3_main_corruption_tzeentch",
    "wh3_main_corruption_skaven",
    "wh3_main_corruption_vampiric",
}

--- Step F: Reset corruption in all provinces, then add per-faction corruption
-- NOTE: Wrapped in pcall because cm:change_corruption_in_province_by may error
-- on some game versions (pooled_resource_factor nil). Non-critical step.
local function apply_corruption_reset()
    out("TIMOD [custom_apply] Step F: Corruption reset...")

    local ok, err = pcall(function()
        local reset_count = 0
        local region_list = cm:model():world():region_manager():region_list()

        -- Track processed provinces to avoid duplicates
        local processed_provinces = {}

        local function get_corruption_resource_for_province(province, corruption_key)
            if not province or province:is_null_interface() then
                return false
            end

            local prm = province:pooled_resource_manager()
            if not prm or prm:is_null_interface() then
                return false
            end

            local res = prm:resource(corruption_key)
            if not res or res:is_null_interface() then
                return false
            end

            return res
        end

        local function set_corruption_value_for_province(province, corruption_key, target_value)
            local res = get_corruption_resource_for_province(province, corruption_key)
            if not res then
                return false
            end

            local current = res:value()
            if not is_number(current) then
                return false
            end

            local clamped_target = target_value
            if clamped_target < 0 then clamped_target = 0 end
            if clamped_target > 100 then clamped_target = 100 end

            local delta = clamped_target - current
            if delta ~= 0 then
                cm:pooled_resource_factor_transaction(res, SCRIPTED_CORRUPTION_FACTOR_KEY, delta)
            end

            return true
        end

        -- Phase 1: Reset all corruption types to 0 (scripted factor transaction)
        for i = 0, region_list:num_items() - 1 do
            local region = region_list:item_at(i)
            if region and not region:is_null_interface() then
                local province_name = region:province_name()

                if province_name and not processed_provinces[province_name] then
                    processed_provinces[province_name] = true
                    local province = region:province()

                    for _, corruption_key in ipairs(ALL_CORRUPTION_KEYS) do
                        set_corruption_value_for_province(province, corruption_key, 0)
                    end

                    reset_count = reset_count + 1
                end
            end
        end

        out("TIMOD [custom_apply]   Provinces reset: " .. reset_count)

        -- Phase 2: Add corruption based on region owners
        local added = 0
        processed_provinces = {}

        for i = 0, region_list:num_items() - 1 do
            local region = region_list:item_at(i)
            if region and not region:is_null_interface() and not region:is_abandoned() then
                local faction = region:owning_faction()
                if faction and not faction:is_null_interface() then
                    local subculture = faction:subculture()
                    local corruption_key = SUBCULTURE_CORRUPTION[subculture]
                    if corruption_key then
                        local province_name = region:province_name()
                        local dedup_key = province_name .. corruption_key
                        if not processed_provinces[dedup_key] then
                            processed_provinces[dedup_key] = true
                            local province = region:province()
                            set_corruption_value_for_province(province, corruption_key, CORRUPTION_BASE_VALUE)
                            added = added + 1
                        end
                    end
                end
            end
        end

        out("TIMOD [custom_apply]   Corruption set for " .. added .. " province/type combos")
    end)

    if not ok then
        out("TIMOD [custom_apply]   WARNING: Corruption reset failed (non-critical): " .. tostring(err))
        out("TIMOD [custom_apply]   Corruption will regenerate naturally based on current owners")
    end
end

--- Step G: Reinforce player army (dead faction exception)
-- Doubles units from most expensive to cheapest until army is full (20 units)
-- @param player_faction string Player faction key
local function apply_reinforce_player_army(player_faction)
    out("TIMOD [custom_apply] Step G: Reinforce player army (dead faction exception)...")

    local faction_obj = cm:get_faction(player_faction)
    if not faction_obj or faction_obj:is_null_interface() then
        out("TIMOD [custom_apply]   ERROR: Player faction not found")
        return
    end

    -- Find faction leader with army
    local leader = faction_obj:faction_leader()
    if not leader or leader:is_null_interface() then
        out("TIMOD [custom_apply]   WARNING: No faction leader found")
        return
    end

    if not leader:has_military_force() then
        out("TIMOD [custom_apply]   WARNING: Leader has no military force")
        return
    end

    local force = leader:military_force()
    local unit_list = force:unit_list()
    local current_count = unit_list:num_items()

    out("TIMOD [custom_apply]   Current army size: " .. current_count .. "/" .. MAX_ARMY_UNITS)

    if current_count >= MAX_ARMY_UNITS then
        out("TIMOD [custom_apply]   Army already full, nothing to add")
        return
    end

    -- Collect units with their costs
    local units = {}
    for i = 0, unit_list:num_items() - 1 do
        local unit = unit_list:item_at(i)
        if unit and not unit:is_null_interface() then
            table.insert(units, {
                key = unit:unit_key(),
                cost = unit:get_unit_custom_battle_cost()
            })
        end
    end

    -- Sort by cost descending (most expensive first)
    table.sort(units, function(a, b) return a.cost > b.cost end)

    -- Add units starting from most expensive until full
    local char_cqi = leader:cqi()
    local char_lookup = cm:char_lookup_str(char_cqi)
    local added = 0
    local slots = MAX_ARMY_UNITS - current_count

    for _, unit_info in ipairs(units) do
        if slots <= 0 then break end
        cm:grant_unit_to_character(char_lookup, unit_info.key)
        added = added + 1
        slots = slots - 1
    end

    out("TIMOD [custom_apply]   Units added: " .. added .. " (army now " .. (current_count + added) .. "/" .. MAX_ARMY_UNITS .. ")")
end

--------------------------------------------------------------------------------
-- MAIN ENTRY POINT (GLOBAL)
--------------------------------------------------------------------------------

--- Run the full custom campaign apply sequence
-- Called from ManageListeners.lua at turn 1 in custom_campaign mode
function run_custom_campaign_apply()
    out("TIMOD [custom_apply] === CUSTOM CAMPAIGN APPLY START ===")

    local injection_dir = config.get_camp_all_injection_path()

    -- 1. Validate all files present
    local all_present, file_paths, missing = validate_files_present(injection_dir)
    if not all_present then
        out("TIMOD [custom_apply] BLOCKED: Missing injection files: " .. table.concat(missing, ", "))
        out("TIMOD [custom_apply] === CUSTOM CAMPAIGN APPLY ABORTED ===")
        return false
    end

    out("TIMOD [custom_apply] All 3 injection files found")

    -- 2. Read and parse all files
    local map_parsed, map_err = read_json_file(file_paths["map_ownership.json"])
    if not map_parsed then
        out("TIMOD [custom_apply] ERROR reading map_ownership.json: " .. tostring(map_err))
        rename_with_status(file_paths["map_ownership.json"], false)
        return false
    end

    local factions_parsed, factions_err = read_json_file(file_paths["factions.json"])
    if not factions_parsed then
        out("TIMOD [custom_apply] ERROR reading factions.json: " .. tostring(factions_err))
        rename_with_status(file_paths["factions.json"], false)
        return false
    end

    local config_parsed, config_err = read_json_file(file_paths["next_custom_start_config.json"])
    if not config_parsed then
        out("TIMOD [custom_apply] ERROR reading next_custom_start_config.json: " .. tostring(config_err))
        rename_with_status(file_paths["next_custom_start_config.json"], false)
        return false
    end

    -- 3. Extract data arrays
    local map_data = extract_data(map_parsed)
    if not map_data then
        out("TIMOD [custom_apply] ERROR: map_ownership.json has no 'data' array")
        rename_with_status(file_paths["map_ownership.json"], false)
        return false
    end

    local factions_data = extract_data(factions_parsed)
    if not factions_data then
        out("TIMOD [custom_apply] ERROR: factions.json has no 'data' array")
        rename_with_status(file_paths["factions.json"], false)
        return false
    end

    -- config is plain JSON (no data wrapper)
    local custom_config = config_parsed

    out("TIMOD [custom_apply] map_ownership: " .. #map_data .. " regions")
    out("TIMOD [custom_apply] factions: " .. #factions_data .. " factions")

    -- 4. Get player faction
    local player_faction = cm:get_local_faction_name(true)
    out("TIMOD [custom_apply] Player faction: " .. tostring(player_faction))

    -- 5. Apply in sequence
    local player_is_dead = apply_kill_dead_factions(factions_data, player_faction)
    apply_region_ownership(map_data)
    apply_faction_capitals(factions_data)
    apply_teleport_armies(factions_data)
    apply_building_levels(map_data, custom_config, factions_data)
    apply_kill_zero_region_factions(player_faction)
    apply_starting_money(player_faction, custom_config)
    apply_corruption_reset()

    if player_is_dead then
        apply_reinforce_player_army(player_faction)
    end

    -- 6. Mark all injection files as done
    rename_with_status(file_paths["map_ownership.json"], true)
    rename_with_status(file_paths["factions.json"], true)
    rename_with_status(file_paths["next_custom_start_config.json"], true)

    out("TIMOD [custom_apply] === CUSTOM CAMPAIGN APPLY COMPLETE ===")
    return true
end

out("TIMOD [custom_campaign_apply] Module loaded (global: run_custom_campaign_apply)")
