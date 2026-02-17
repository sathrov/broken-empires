------------------------------------------------------------------------
-- battle_log.lua
--
-- Purpose:
-- Logs battle results to JSON files for pipeline processing.
-- One JSON file is created per battle in the campaign battles folder.
--
-- Main functions:
-- - on_battle_completed()     : Event handler for BattleCompleted
-- - write_battle_to_json()    : Writes a single battle JSON file
-- - init_battle_log()         : Initialize battles folder and counter
--
-- Output: Self-descriptive JSON file per battle:
-- - timod/exchange/<campaign_id>/battles/<battle_id>.json
------------------------------------------------------------------------

require("json")
require("campaign_state")
require("timod_mode")
local config = require("config")

--------------------------------------------------------------------------------
-- BATTLE COUNTER (auto-increment for unique IDs)
--------------------------------------------------------------------------------

-- Global counter to ensure unique battle IDs even when os.time() collides
_G.timod_battle_counter = _G.timod_battle_counter or 0

--------------------------------------------------------------------------------
-- TABLE SCHEMAS
--------------------------------------------------------------------------------

-- SQLite schema for battles table
local BATTLES_SCHEMA = {
    table = "battles",
    primary_key = {"battle_id"},
    columns = {
        battle_id = "TEXT NOT NULL",
        campaign_id = "TEXT NOT NULL",
        turn = "INTEGER NOT NULL",
        region_key = "TEXT",
        pos_x = "INTEGER",
        pos_y = "INTEGER",
        battle_type = "TEXT",
        result = "TEXT NOT NULL",
        is_autoresolve = "INTEGER NOT NULL",
        is_quest_battle = "INTEGER NOT NULL",
        attacker_strength = "REAL",
        defender_strength = "REAL",
        attacker_casualties = "INTEGER",
        defender_casualties = "INTEGER"
    },
    nested = {
        participants = {
            table = "battle_participants",
            foreign_key = "battle_id",
            columns = {
                role = "TEXT NOT NULL",
                faction_key = "TEXT NOT NULL",
                army_type = "TEXT",
                general_cqi = "INTEGER",
                mf_cqi = "INTEGER",
                is_destroyed = "INTEGER",
                general_killed = "INTEGER"
            }
        }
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

--- Generates a unique battle ID.
-- Format: turn_<N>_<counter>
-- Uses auto-increment counter to avoid collisions during fast AI battles.
-- @return string The battle ID.
local function generate_battle_id()
    local turn = cm:turn_number()
    _G.timod_battle_counter = _G.timod_battle_counter + 1
    return string.format("turn_%d_%d", turn, _G.timod_battle_counter)
end

--- Gets the battles folder path for current campaign.
-- @return string Path to battles folder or nil if no campaign.
local function get_battles_path()
    local campaign_path = get_campaign_path()
    if not campaign_path then
        return nil
    end
    return campaign_path .. "battles/"
end

--- Determines battle result from pending_battle.
-- @param pb PENDING_BATTLE_SCRIPT_INTERFACE
-- @return string "attacker_win", "defender_win", or "draw"
local function get_battle_result(pb)
    if pb:attacker_won() then
        return "attacker_win"
    elseif pb:defender_won() then
        return "defender_win"
    else
        return "draw"
    end
end

--- Extracts region key from pending battle.
-- @param pb PENDING_BATTLE_SCRIPT_INTERFACE
-- @return string Region key or empty string.
local function get_region_key(pb)
    local region_data = pb:region_data()
    if region_data and not region_data:is_null_interface() then
        local region = region_data:region()
        if region and not region:is_null_interface() then
            return region:name()
        end
    end
    return ""
end

--- Gets garrison CQI for the battle region (to detect garrison participants).
-- @param pb PENDING_BATTLE_SCRIPT_INTERFACE
-- @return number Garrison CQI or nil.
local function get_garrison_cqi(pb)
    local region_data = pb:region_data()
    if region_data and not region_data:is_null_interface() then
        local region = region_data:region()
        if region and not region:is_null_interface() then
            local garrison_residence = region:garrison_residence()
            if garrison_residence and not garrison_residence:is_null_interface() then
                local garrison_army = cm:get_armed_citizenry_from_garrison(garrison_residence, false)
                if garrison_army and not garrison_army:is_null_interface() then
                    return garrison_army:command_queue_index()
                end
            end
        end
    end
    return nil
end

--- Checks if a military force still exists (not destroyed).
-- @param mf_cqi number Military force CQI.
-- @return boolean True if destroyed.
local function is_military_force_destroyed(mf_cqi)
    local mf = cm:get_military_force_by_cqi(mf_cqi)
    -- API returns false (not nil) when MF doesn't exist
    if not mf then
        return true
    end
    if mf:is_null_interface() then
        return true
    end
    return false
end

--- Checks if a character is killed (dead or wounded/immortal).
-- @param char_cqi number Character CQI.
-- @return boolean True if killed.
local function is_general_killed(char_cqi)
    local char = cm:get_character_by_cqi(char_cqi)
    -- API returns false (not nil) when character doesn't exist
    if not char then
        return true
    end
    if char:is_null_interface() then
        return true
    end
    -- Immortal characters become wounded instead of dying
    if char:is_wounded() then
        return true
    end
    return false
end

--- Extracts participant data from battle cache.
-- @param index number 1-based index in cache.
-- @param is_attacker boolean True for attacker, false for defender.
-- @param garrison_cqi number Garrison CQI to detect garrison type.
-- @param is_reinforcement boolean True if secondary attacker/defender.
-- @return table Participant record.
local function extract_participant(index, is_attacker, garrison_cqi, is_reinforcement)
    local char_cqi, mf_cqi, faction_name

    if is_attacker then
        char_cqi, mf_cqi, faction_name = cm:pending_battle_cache_get_attacker(index)
    else
        char_cqi, mf_cqi, faction_name = cm:pending_battle_cache_get_defender(index)
    end

    -- Determine role
    local role
    if is_attacker then
        role = is_reinforcement and "attacker_reinforcement" or "attacker"
    else
        role = is_reinforcement and "defender_reinforcement" or "defender"
    end

    -- Determine army type (garrison vs field army)
    local army_type = "army"
    if garrison_cqi and mf_cqi == garrison_cqi then
        army_type = "garrison"
    end

    return {
        role = role,
        faction_key = faction_name or "",
        army_type = army_type,
        general_cqi = char_cqi,
        mf_cqi = mf_cqi,
        is_destroyed = is_military_force_destroyed(mf_cqi) and 1 or 0,
        general_killed = is_general_killed(char_cqi) and 1 or 0
    }
end

--- Extracts all participants from battle cache.
-- @param garrison_cqi number Garrison CQI for type detection.
-- @return table Array of participant records.
local function extract_all_participants(garrison_cqi)
    local participants = {}

    -- Primary attacker (index 1)
    local num_attackers = cm:pending_battle_cache_num_attackers()
    for i = 1, num_attackers do
        local is_reinforcement = (i > 1)
        local participant = extract_participant(i, true, garrison_cqi, is_reinforcement)
        table.insert(participants, participant)
    end

    -- Primary defender (index 1)
    local num_defenders = cm:pending_battle_cache_num_defenders()
    for i = 1, num_defenders do
        local is_reinforcement = (i > 1)
        local participant = extract_participant(i, false, garrison_cqi, is_reinforcement)
        table.insert(participants, participant)
    end

    return participants
end

--------------------------------------------------------------------------------
-- PUBLIC FUNCTIONS
--------------------------------------------------------------------------------

--- Writes a battle to JSON file.
-- @param battle_data table The battle data structure.
-- @return boolean True if successful.
function write_battle_to_json(battle_data)
    local battles_path = get_battles_path()
    if not battles_path then
        out("TIMOD [battle_log] ERROR: Battles path not available - campaign_id initialized?")
        return false
    end

    local context = get_context()

    -- Build auto-descriptive JSON structure
    local output = {
        _meta = BATTLES_SCHEMA,
        _context = context,
        data = battle_data
    }

    local json_text = table_to_json(output)
    local file_path = battles_path .. battle_data.battle_id .. ".json"

    -- Note: battles directory created at init, no ensure_parent_exists needed

    local file, err = io.open(file_path, "w")
    if file then
        file:write(json_text)
        file:close()
        out("TIMOD [battle_log] Battle logged: " .. file_path)
        return true
    else
        out("TIMOD [battle_log] ERROR writing " .. file_path .. ": " .. tostring(err))
        return false
    end
end

--- Event handler for BattleCompleted.
-- Called by the event listener when a battle ends.
function on_battle_completed()
    -- Skip entirely in custom_campaign mode (no battle logging needed)
    if is_custom_campaign() then
        return
    end

    out("TIMOD [battle_log] BattleCompleted event triggered")

    local pb = cm:model():pending_battle()

    -- Skip if battle wasn't actually fought (retreat/withdrawal before combat)
    if not pb:has_been_fought() then
        out("TIMOD [battle_log] Battle not fought (retreat?) - skipping")
        return
    end

    -- Get position
    local pos_x, pos_y = pb:logical_position()

    -- Get garrison CQI for army type detection
    local garrison_cqi = get_garrison_cqi(pb)

    -- Build battle data
    local battle_data = {
        battle_id = generate_battle_id(),
        campaign_id = get_campaign_id() or "unknown",
        turn = cm:turn_number(),
        region_key = get_region_key(pb),
        pos_x = pos_x,
        pos_y = pos_y,
        battle_type = pb:battle_type(),
        result = get_battle_result(pb),
        is_autoresolve = pb:is_auto_resolved() and 1 or 0,
        is_quest_battle = cm:pending_battle_cache_is_quest_battle() and 1 or 0,
        attacker_strength = pb:attacker_strength(),
        defender_strength = pb:defender_strength(),
        attacker_casualties = pb:attacker_casulaties(),
        defender_casualties = pb:defender_casulaties(),
        participants = extract_all_participants(garrison_cqi)
    }

    -- Log summary
    out("TIMOD [battle_log] Battle: " .. battle_data.battle_type ..
        " | Result: " .. battle_data.result ..
        " | Participants: " .. #battle_data.participants)

    -- Write to JSON
    write_battle_to_json(battle_data)
end

--- Registers the BattleCompleted event listener.
-- Call this from ManageListeners.lua during initialization.
function register_battle_log_listener()
    core:add_listener(
        "timod_battle_completed",
        "BattleCompleted",
        true,
        function(context)
            on_battle_completed()
        end,
        true
    )
    out("TIMOD [battle_log] BattleCompleted listener registered")
end

--- Initializes the battle log system.
-- Creates the battles directory (if needed) and resets the counter.
-- Call this from ManageListeners.lua in world_is_created.
function init_battle_log()
    -- Reset counter for this session
    _G.timod_battle_counter = 0

    -- Create battles directory once at startup (avoids os.execute during battles)
    local battles_path = get_battles_path()
    if not battles_path then
        out("TIMOD [battle_log] WARNING: Cannot init battles dir - campaign_id not ready")
        return
    end

    -- Skip if already initialized this session (avoids CMD flash on battle return)
    if _G.timod_battles_dir_initialized then
        out("TIMOD [battle_log] Battles directory already initialized this session")
        return
    end

    -- Probe: try writing a temp file to check if directory exists (no CMD window)
    local probe_path = battles_path .. "_dir_probe"
    local probe_file = io.open(probe_path, "w")
    if probe_file then
        probe_file:close()
        os.remove(probe_path)
        _G.timod_battles_dir_initialized = true
        out("TIMOD [battle_log] Battles directory already exists: " .. battles_path)
        return
    end

    -- Directory does not exist yet - create it (one CMD window on first session only)
    config.ensure_directory_exists(battles_path)
    _G.timod_battles_dir_initialized = true
    out("TIMOD [battle_log] Battles directory created: " .. battles_path)
end
