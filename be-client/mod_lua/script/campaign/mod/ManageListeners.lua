------------------------------------------------------------------------
-- ManageListeners.lua
--
-- Purpose:
-- Main entry point for TIMOD - loads all validated modules.
-- Handles campaign events and triggers data export to JSON.
--
-- Event Strategy:
-- - FirstTickAfterWorldCreated: Init only (fires after battles too!)
--   -> Load campaign ID, register handlers, one-shot data
-- - WorldStartRound: ALL turn data export (fires once per turn only)
--   -> Turn data, completion marker, injection pipeline
--
-- Loaded modules (via require):
-- - timod_log.lua              : Debug logging (MUST be first)
-- - campaign_state.lua         : Campaign ID management
-- - timod_mode.lua             : Mode detection (standard/custom_campaign)
-- - campaign_info.lua          : Campaign metadata export
-- - get_all_region_owners.lua  : Region ownership per turn
-- - turn_completion.lua        : Completion marker
-- - get_army.lua               : Armies and units extraction
-- - get_faction.lua            : Factions and diplomacy extraction
-- - battle_log.lua             : Battle results logging
--
-- Loaded modules (via core:load_global_script - for shared globals):
-- - injection_pipeline.lua     : Injection pipeline + register_injection_handler
-- - region_injection.lua       : Region ownership injection handler
-- - faction_injection.lua      : Factions injection handler
-- - custom_campaign_apply.lua  : Custom campaign apply logic
-- - timod_test.lua             : Test validation suite
--
-- NOTE: TW3's require() does NOT share globals between scripts!
--       Use core:load_global_script() for scripts that need shared globals.
------------------------------------------------------------------------

-- Module tag for timod_log
local M = "main"

-- ============================================================================
-- MODULE LOADING (order matters)
-- ============================================================================

-- 0. Logging module (MUST be loaded FIRST - provides timod_log() global)
require("timod_log")

-- 1. Campaign state + mode detection
require("campaign_state")
require("timod_mode")

-- 2. Data export modules
require("campaign_info")
require("get_all_region_owners")
require("turn_completion")
require("get_army")
require("get_faction")
require("battle_log")

-- 3. Injection pipeline (processes CLI -> mod data)
-- Use core:load_global_script to share global environment (require doesn't!)
core:load_global_script("injection_pipeline")
core:load_global_script("region_injection")
core:load_global_script("faction_injection")
core:load_global_script("custom_campaign_apply")

-- 4. Test suite (core:load_global_script for global run_timod_tests())
core:load_global_script("timod_test")

timod_log("INFO", M, "Modules loaded successfully")
timod_log("DEBUG", M, "register_injection_handler: " .. tostring(register_injection_handler))
timod_log("DEBUG", M, "register_map_ownership_handler: " .. tostring(register_map_ownership_handler))

-- ============================================================================
-- LOCAL HELPERS
-- ============================================================================

local config = require("config")

--- Check for run_test.flag and run the test suite if found.
-- Called once during one-time session init.
-- @return boolean True if tests were run
local function check_and_run_tests()
    local flag_path = config.test_flag_path
    if not config.file_exists(flag_path) then
        return false
    end

    timod_log("INFO", M, "Test flag detected: " .. flag_path)

    if not run_timod_tests then
        timod_log("ERROR", M, "run_timod_tests not found (timod_test.lua not loaded?)")
        return false
    end

    local ok, err = pcall(run_timod_tests)
    if not ok then
        timod_log("ERROR", M, "Test suite crashed: " .. tostring(err))
    end

    return true
end

-- ============================================================================
-- LOCAL CALLBACKS
-- ============================================================================

--- Callback for world creation (every load: new + saved games + return from battle).
-- Only handles initialization - turn data export moved to WorldStartRound.
-- NOTE: This event fires after EVERY return to campaign map (including post-battle),
--       so we must NOT export turn data here to avoid duplicates.
local function world_is_created(context)
    timod_log("INFO", M, "=== WORLD CREATED (init only) ===")

    -- These MUST run every load (new game, save load, battle return):
    -- Phase 1: Load or create campaign ID
    load_campaign_id()  -- Will create if not found (handles new campaign)

    -- Phase 1a: Detect pipeline mode (also reads debug flag)
    load_timod_mode()

    -- Phase 1b: Initialize debug log file (after mode is known)
    init_timod_log()

    -- Update active session marker (every load)
    write_active_campaign()

    -- One-time init per game session (_G resets on save load, persists across battle returns)
    if not _G.timod_world_initialized then
        timod_log("INFO", M, "One-time session init starting...")
        local custom = is_custom_campaign()

        -- Phase 0: Register injection handlers (global functions via core:load_global_script)
        if register_map_ownership_handler then
            local reg_result = register_map_ownership_handler()
            timod_log("DEBUG", M, "register_map_ownership_handler returned: " .. tostring(reg_result))
        else
            timod_log("ERROR", M, "register_map_ownership_handler not found!")
        end

        if register_factions_handler then
            register_factions_handler()
        end

        -- Phase 1c: Initialize all folders (avoids os.execute during exports)
        init_exchange_folders()  -- exchange/, campaign_id/

        if not custom then
            init_battle_log()    -- battles/, reset counter (not needed in custom mode)
            -- Register battle listener here (mode is now known) - only in standard mode
            -- Guard: only register once per game session to avoid duplicate listeners
            if not _G.timod_battle_listener_registered then
                register_battle_log_listener()
                _G.timod_battle_listener_registered = true
            end
        end

        -- Phase 2: One-shot data (campaign level, no completion marker needed)
        export_campaign_info()  -- Always exported (same in both modes)

        -- Phase 3: Check for test flag and run test suite if present
        check_and_run_tests()

        _G.timod_world_initialized = true
        timod_log("INFO", M, "One-time session init complete")
    else
        timod_log("INFO", M, "Session already initialized, skipping one-time init")
    end

    -- NOTE: Turn data export is handled ONLY in WorldStartRound to avoid
    --       duplicate exports when returning from battles.

    timod_log("INFO", M, "=== WORLD CREATED COMPLETE (mode=" .. get_timod_mode() .. ") ===")
end

--- Callback for each world turn start.
-- Exports per-turn data. This is the ONLY place where turn data is exported.
-- (WorldCreated fires after battles too, so we can't export there)
local function world_start_a_new_round(context)
    local turn = cm:turn_number()
    local custom = is_custom_campaign()
    timod_log("INFO", M, "=== NEW ROUND (turn " .. turn .. ", mode=" .. get_timod_mode() .. ") ===")

    -- Initialize turn folder once (avoids os.execute during exports)
    init_turn_folder(turn)

    -- Turn 1: injection / custom apply (wrapped in pcall - non-fatal)
    if turn == 1 then
        if custom then
            timod_log("INFO", M, "=== CUSTOM CAMPAIGN APPLY (turn 1) ===")
            if run_custom_campaign_apply then
                local ok, err = pcall(run_custom_campaign_apply)
                if not ok then
                    timod_log("ERROR", M, "run_custom_campaign_apply failed: " .. tostring(err))
                end
            else
                timod_log("ERROR", M, "run_custom_campaign_apply not found!")
            end
        else
            timod_log("INFO", M, "=== INJECTION PIPELINE TRIGGER (turn 1) ===")
            if run_injection_pipeline then
                local ok, err = pcall(run_injection_pipeline, {"map_ownership"})
                if not ok then
                    timod_log("ERROR", M, "run_injection_pipeline failed: " .. tostring(err))
                end
            else
                timod_log("ERROR", M, "run_injection_pipeline not found!")
            end
        end
    end

    -- Turn data export (each wrapped in pcall so one failure does not block others)
    local file_count = 0

    local ok, err = pcall(write_region_owners_to_json)
    if ok then
        file_count = file_count + 1  -- region_ownership.json
    else
        timod_log("ERROR", M, "write_region_owners_to_json failed: " .. tostring(err))
    end

    ok, err = pcall(write_factions_to_json)
    if ok then
        -- Standard: factions.json + faction_relations.json = 2
        -- Custom:   factions.json = 1
        file_count = file_count + (custom and 1 or 2)
    else
        timod_log("ERROR", M, "write_factions_to_json failed: " .. tostring(err))
    end

    if not custom then
        ok, err = pcall(write_armies_to_json)
        if ok then
            file_count = file_count + 2  -- armies.json + army_units.json
        else
            timod_log("ERROR", M, "write_armies_to_json failed: " .. tostring(err))
        end
    end

    -- LAST: Completion marker (always written, file_count reflects actual successes)
    -- Standard max: region_ownership(1) + factions+relations(2) + armies+units(2) = 5
    -- Custom max:   region_ownership(1) + factions(1) = 2
    write_completion_marker(file_count)

    timod_log("INFO", M, "=== NEW ROUND COMPLETE (exported " .. file_count .. " files) ===")
end

-- ============================================================================
-- LISTENER REGISTRATION
-- ============================================================================

-- World created listener (every load + return from battle - init only, no turn export)
core:add_listener(
    "TIMOD_WorldCreated",
    "FirstTickAfterWorldCreated",
    true,
    world_is_created,
    true
)

-- World start round listener (each turn - ALL turn data export happens here)
core:add_listener(
    "TIMOD_WorldStartRound",
    "WorldStartRound",
    true,
    world_start_a_new_round,
    true
)

-- NOTE: Battle listener is registered inside world_is_created() (gated by mode).
-- It cannot be registered here because mode is not known until load_timod_mode() runs.

timod_log("INFO", M, "Listeners registered - READY")
