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
-- - campaign_state.lua        : Campaign ID management
-- - timod_mode.lua            : Mode detection (standard/custom_campaign)
-- - campaign_info.lua         : Campaign metadata export
-- - get_all_region_owners.lua : Region ownership per turn
-- - turn_completion.lua       : Completion marker
-- - get_army.lua              : Armies and units extraction
-- - get_faction.lua           : Factions and diplomacy extraction
-- - battle_log.lua            : Battle results logging
--
-- Loaded modules (via core:load_global_script - for shared globals):
-- - injection_pipeline.lua    : Injection pipeline + register_injection_handler
-- - region_injection.lua      : Region ownership injection handler
-- - faction_injection.lua     : Factions injection handler
-- - custom_campaign_apply.lua : Custom campaign apply logic
--
-- NOTE: TW3's require() does NOT share globals between scripts!
--       Use core:load_global_script() for scripts that need shared globals.
------------------------------------------------------------------------

-- ============================================================================
-- MODULE LOADING (order matters)
-- ============================================================================

-- 1. Campaign state + mode detection (must be loaded first)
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

out("TIMOD Modules loaded successfully")
out("TIMOD [DEBUG] register_injection_handler: " .. tostring(register_injection_handler))
out("TIMOD [DEBUG] register_map_ownership_handler: " .. tostring(register_map_ownership_handler))

-- ============================================================================
-- LOCAL CALLBACKS
-- ============================================================================

--- Callback for new campaign start (generates unique campaign ID).
-- Triggered only once when a NEW campaign is started.
-- NOTE: cm may not be available yet, so we defer injection to turn 2

local function new_campaign_started(context)
    out("TIMOD === NEW CAMPAIGN STARTED ===")
    -- create_campaign_id() deferred - cm not ready yet
end

--- Callback for world creation (every load: new + saved games + return from battle).
-- Only handles initialization - turn data export moved to WorldStartRound.
-- NOTE: This event fires after EVERY return to campaign map (including post-battle),
--       so we must NOT export turn data here to avoid duplicates.
local function world_is_created(context)
    out("TIMOD === WORLD CREATED (init only) ===")

    -- These MUST run every load (new game, save load, battle return):
    -- Phase 1: Load or create campaign ID
    load_campaign_id()  -- Will create if not found (handles new campaign)

    -- Phase 1a: Detect pipeline mode
    load_timod_mode()

    -- Update active session marker (every load)
    write_active_campaign()

    -- One-time init per game session (_G resets on save load, persists across battle returns)
    if not _G.timod_world_initialized then
        out("TIMOD One-time session init starting...")
        local custom = is_custom_campaign()

        -- Phase 0: Register injection handlers (global functions via core:load_global_script)
        if register_map_ownership_handler then
            local reg_result = register_map_ownership_handler()
            out("TIMOD [DEBUG] register_map_ownership_handler returned: " .. tostring(reg_result))
        else
            out("TIMOD [ERROR] register_map_ownership_handler not found!")
        end

        if register_factions_handler then
            register_factions_handler()
        end

        -- Phase 1b: Initialize all folders (avoids os.execute during exports)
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

        _G.timod_world_initialized = true
        out("TIMOD One-time session init complete")
    else
        out("TIMOD Session already initialized, skipping one-time init")
    end

    -- NOTE: Turn data export is handled ONLY in WorldStartRound to avoid
    --       duplicate exports when returning from battles.

    out("TIMOD === WORLD CREATED COMPLETE (mode=" .. get_timod_mode() .. ") ===")
end

--- Callback for each world turn start.
-- Exports per-turn data. This is the ONLY place where turn data is exported.
-- (WorldCreated fires after battles too, so we can't export there)
local function world_start_a_new_round(context)
    local turn = cm:turn_number()
    local custom = is_custom_campaign()
    out("TIMOD === NEW ROUND (turn " .. turn .. ", mode=" .. get_timod_mode() .. ") ===")

    -- Initialize turn folder once (avoids os.execute during exports)
    init_turn_folder(turn)

    -- Turn 1: injection / custom apply
    if turn == 1 then
        if custom then
            out("TIMOD === CUSTOM CAMPAIGN APPLY (turn 1) ===")
            if run_custom_campaign_apply then
                run_custom_campaign_apply()
            else
                out("TIMOD [ERROR] run_custom_campaign_apply not found!")
            end
        else
            out("TIMOD === INJECTION PIPELINE TRIGGER (turn 1) ===")
            if run_injection_pipeline then
                run_injection_pipeline({"map_ownership"})
            else
                out("TIMOD [ERROR] run_injection_pipeline not found!")
            end
        end
    end

    -- Turn data export
    write_region_owners_to_json()      -- Always (has building_key now)
    write_factions_to_json()           -- Always (minimal schema in custom)

    if not custom then
        write_armies_to_json()         -- Skip in custom mode
    end

    -- LAST: Completion marker
    -- Standard: region_ownership, armies, army_units, factions, faction_relations = 5
    -- Custom:   region_ownership, factions = 2
    local file_count = custom and 2 or 5
    write_completion_marker(file_count)

    out("TIMOD === NEW ROUND COMPLETE ===")
end

-- ============================================================================
-- LISTENER REGISTRATION
-- ============================================================================

-- New campaign listener (generates campaign ID)
core:add_listener(
    "TIMOD_NewCampaignStarted",
    "FirstTickAfterNewCampaignStarted",
    true,
    new_campaign_started,
    false  -- Once only (new campaign)
)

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

out("TIMOD Listeners registered - READY")
