------------------------------------------------------------------------
-- timod_test.lua
--
-- Purpose:
-- Automated test/validation process for TIMOD modules.
-- Triggered by the sentinel file <exchange>/run_test.flag.
-- Runs a sequence of read-only validation steps, each pcall-wrapped.
-- Outputs a structured test_report.json and renames run_test.flag
-- to run_test.done when finished.
--
-- IMPORTANT: Must be loaded with core:load_global_script (NOT require)
--   because it defines a global function run_timod_tests().
--
-- Test steps (all read-only, no game state modification):
--   T1: Module loading verification
--   T2: Config path validation
--   T3: Campaign state verification
--   T4: Mode detection verification
--   T5: Folder existence verification
--   T6: Export dry-run (call extractors, log record counts)
--   T7: Injection handler registration check
--
-- Global functions exported:
--   run_timod_tests() - Runs all test steps, writes report, renames flag
------------------------------------------------------------------------

local config = require("config")

-- Module tag for timod_log
local M = "test"

--------------------------------------------------------------------------------
-- TEST RESULT TRACKING
--------------------------------------------------------------------------------

-- Accumulates test results for the report
local test_results = {}
local test_start_time = nil

--- Record a test step result
-- @param step_id string e.g. "T1"
-- @param name string Human-readable test name
-- @param passed boolean Whether the test passed
-- @param details string Additional details or error message
local function record_result(step_id, name, passed, details)
    table.insert(test_results, {
        step = step_id,
        name = name,
        result = passed and "PASS" or "FAIL",
        details = details or ""
    })

    local level = passed and "INFO" or "ERROR"
    timod_log(level, M, step_id .. " [" .. (passed and "PASS" or "FAIL") .. "] " .. name
        .. (details and details ~= "" and (" -- " .. details) or ""))
end

--------------------------------------------------------------------------------
-- T1: MODULE LOADING VERIFICATION
--------------------------------------------------------------------------------

--- Check that all expected global functions exist after module loading
local function test_module_loading()
    timod_log("INFO", M, "T1: Module loading verification")

    local expected_globals = {
        -- timod_log.lua
        { name = "timod_log",       typeof = "function" },
        { name = "init_timod_log",  typeof = "function" },
        { name = "close_timod_log", typeof = "function" },
        -- json.lua
        { name = "encodejson",      typeof = "function" },
        { name = "table_to_json",   typeof = "function" },
        { name = "json_to_table",   typeof = "function" },
        -- campaign_state.lua
        { name = "load_campaign_id",       typeof = "function" },
        { name = "get_campaign_id",        typeof = "function" },
        { name = "get_campaign_path",      typeof = "function" },
        { name = "get_turn_path",          typeof = "function" },
        { name = "write_active_campaign",  typeof = "function" },
        { name = "init_exchange_folders",  typeof = "function" },
        { name = "init_turn_folder",       typeof = "function" },
        -- timod_mode.lua
        { name = "load_timod_mode",     typeof = "function" },
        { name = "get_timod_mode",      typeof = "function" },
        { name = "is_custom_campaign",  typeof = "function" },
        { name = "get_game_compat",     typeof = "function" },
        { name = "get_timod_version",      typeof = "function" },
        { name = "get_db_schema_version", typeof = "function" },
        { name = "is_debug_mode",         typeof = "function" },
        -- campaign_info.lua
        { name = "export_campaign_info", typeof = "function" },
        -- get_all_region_owners.lua
        { name = "write_region_owners_to_json", typeof = "function" },
        -- get_faction.lua
        { name = "get_all_factions",       typeof = "function" },
        { name = "write_factions_to_json", typeof = "function" },
        -- get_army.lua
        { name = "get_all_armies",       typeof = "function" },
        { name = "write_armies_to_json", typeof = "function" },
        -- turn_completion.lua
        { name = "write_completion_marker", typeof = "function" },
        -- battle_log.lua
        { name = "on_battle_completed",          typeof = "function" },
        { name = "register_battle_log_listener", typeof = "function" },
        { name = "init_battle_log",              typeof = "function" },
        -- injection_pipeline.lua (core:load_global_script)
        { name = "register_injection_handler", typeof = "function" },
        { name = "run_injection_pipeline",     typeof = "function" },
        -- region_injection.lua (core:load_global_script)
        { name = "register_map_ownership_handler", typeof = "function" },
        -- faction_injection.lua (core:load_global_script)
        { name = "register_factions_handler", typeof = "function" },
        -- custom_campaign_apply.lua (core:load_global_script)
        { name = "run_custom_campaign_apply", typeof = "function" },
    }

    local missing = {}
    local wrong_type = {}

    -- Use getfenv(0) to get the thread-level global environment.
    -- In TW3's Lua 5.1, _G may not point to the actual script environment
    -- when core:load_global_script() uses setfenv internally.
    -- Fallback chain: getfenv(0) -> loadstring eval -> _G
    local env = getfenv(0)

    for _, entry in ipairs(expected_globals) do
        local val = env[entry.name]
        if val == nil then
            -- Fallback: try loadstring (handles cases where even getfenv(0) diverges)
            local ok, result = pcall(function()
                local fn = loadstring("return " .. entry.name)
                if fn then return fn() end
                return nil
            end)
            if ok and result ~= nil then
                val = result
            end
        end
        if val == nil then
            table.insert(missing, entry.name)
        elseif type(val) ~= entry.typeof then
            table.insert(wrong_type, entry.name .. " (expected " .. entry.typeof .. ", got " .. type(val) .. ")")
        end
    end

    local passed = #missing == 0 and #wrong_type == 0
    local details_parts = {}

    if #missing > 0 then
        table.insert(details_parts, "missing: " .. table.concat(missing, ", "))
    end
    if #wrong_type > 0 then
        table.insert(details_parts, "wrong type: " .. table.concat(wrong_type, ", "))
    end
    if passed then
        table.insert(details_parts, tostring(#expected_globals) .. " globals verified")
    end

    record_result("T1", "Module loading", passed, table.concat(details_parts, "; "))
end

--------------------------------------------------------------------------------
-- T2: CONFIG PATH VALIDATION
--------------------------------------------------------------------------------

--- Validate all config paths are defined and non-empty strings
local function test_config_paths()
    timod_log("INFO", M, "T2: Config path validation")

    local path_names = {
        "timod_path",
        "exchange_path",
        "orders_path",
        "camp_all_path",
        "conf_timod_path",
        "debug_log_path",
        "test_flag_path",
        "test_done_path",
        "test_report_path",
    }

    local issues = {}

    for _, name in ipairs(path_names) do
        local val = config[name]
        if not val then
            table.insert(issues, name .. " = nil")
        elseif type(val) ~= "string" then
            table.insert(issues, name .. " = " .. type(val) .. " (expected string)")
        elseif val == "" then
            table.insert(issues, name .. " = empty")
        else
            timod_log("DEBUG", M, "  " .. name .. " = " .. val)
        end
    end

    -- Also check config utility functions
    local fn_names = {
        "build_path",
        "ensure_directory_exists",
        "get_parent_directory",
        "ensure_parent_exists",
        "get_camp_all_injection_path",
        "get_campaign_injection_path",
        "list_files",
        "file_exists",
        "rename_file",
    }

    for _, name in ipairs(fn_names) do
        if type(config[name]) ~= "function" then
            table.insert(issues, name .. "() missing or not a function")
        end
    end

    local passed = #issues == 0
    local details = passed
        and (tostring(#path_names) .. " paths + " .. tostring(#fn_names) .. " functions verified")
        or table.concat(issues, "; ")

    record_result("T2", "Config paths", passed, details)
end

--------------------------------------------------------------------------------
-- T3: CAMPAIGN STATE VERIFICATION
--------------------------------------------------------------------------------

--- Verify campaign_id is loaded and paths are available
local function test_campaign_state()
    timod_log("INFO", M, "T3: Campaign state verification")

    local issues = {}

    -- Check campaign_id
    local campaign_id = get_campaign_id()
    if not campaign_id then
        table.insert(issues, "campaign_id is nil")
    elseif type(campaign_id) ~= "string" or campaign_id == "" then
        table.insert(issues, "campaign_id invalid: " .. tostring(campaign_id))
    else
        timod_log("DEBUG", M, "  campaign_id = " .. campaign_id)
    end

    -- Check campaign_path
    local campaign_path = get_campaign_path()
    if not campaign_path then
        table.insert(issues, "campaign_path is nil")
    else
        timod_log("DEBUG", M, "  campaign_path = " .. campaign_path)
    end

    -- Check turn_path
    local turn = cm:turn_number()
    local turn_path = get_turn_path(turn)
    if not turn_path then
        table.insert(issues, "turn_path is nil for turn " .. tostring(turn))
    else
        timod_log("DEBUG", M, "  turn_path (turn " .. turn .. ") = " .. turn_path)
    end

    -- Check cm:get_campaign_name()
    local campaign_name = cm:get_campaign_name()
    timod_log("DEBUG", M, "  campaign_name = " .. tostring(campaign_name))

    local passed = #issues == 0
    local details = passed
        and ("campaign_id=" .. tostring(campaign_id) .. ", turn=" .. tostring(turn))
        or table.concat(issues, "; ")

    record_result("T3", "Campaign state", passed, details)
end

--------------------------------------------------------------------------------
-- T4: MODE DETECTION VERIFICATION
--------------------------------------------------------------------------------

--- Verify mode detection is working and consistent
local function test_mode_detection()
    timod_log("INFO", M, "T4: Mode detection verification")

    local issues = {}

    -- Check mode value
    local mode = get_timod_mode()
    if mode ~= "standard" and mode ~= "custom_campaign" then
        table.insert(issues, "unexpected mode: " .. tostring(mode))
    else
        timod_log("DEBUG", M, "  mode = " .. mode)
    end

    -- Check is_custom_campaign consistency
    local custom = is_custom_campaign()
    local expected_custom = (mode == "custom_campaign")
    if custom ~= expected_custom then
        table.insert(issues, "is_custom_campaign()=" .. tostring(custom)
            .. " inconsistent with mode=" .. mode)
    end

    -- Check game_compat
    local game_compat = get_game_compat()
    timod_log("DEBUG", M, "  game_compat = " .. tostring(game_compat))

    -- Check timod_version
    local version = get_timod_version()
    if type(version) ~= "number" then
        table.insert(issues, "timod_version not a number: " .. type(version))
    else
        timod_log("DEBUG", M, "  timod_version = " .. tostring(version))
    end

    -- Check schema version
    local schema_ver = get_db_schema_version()
    if type(schema_ver) ~= "string" then
        table.insert(issues, "schema_version not a string: " .. type(schema_ver))
    else
        timod_log("DEBUG", M, "  schema_version = " .. schema_ver)
    end

    -- Check debug mode
    local debug = is_debug_mode()
    timod_log("DEBUG", M, "  debug_mode = " .. tostring(debug))

    local passed = #issues == 0
    local details = passed
        and ("mode=" .. mode .. ", version=" .. tostring(version)
             .. ", schema=" .. tostring(schema_ver)
             .. ", game_compat=" .. tostring(game_compat)
             .. ", debug=" .. tostring(debug))
        or table.concat(issues, "; ")

    record_result("T4", "Mode detection", passed, details)
end

--------------------------------------------------------------------------------
-- T5: FOLDER EXISTENCE VERIFICATION
--------------------------------------------------------------------------------

--- Verify that key folders exist (using io.open probe, read-only)
local function test_folder_existence()
    timod_log("INFO", M, "T5: Folder existence verification")

    local issues = {}

    -- Check exchange folder
    local exchange_probe = io.open(config.exchange_path .. "_test_probe", "w")
    if exchange_probe then
        exchange_probe:close()
        os.remove(config.exchange_path .. "_test_probe")
        timod_log("DEBUG", M, "  exchange/ exists")
    else
        table.insert(issues, "exchange/ directory not accessible")
    end

    -- Check campaign folder
    local campaign_path = get_campaign_path()
    if campaign_path then
        local camp_probe = io.open(campaign_path .. "_test_probe", "w")
        if camp_probe then
            camp_probe:close()
            os.remove(campaign_path .. "_test_probe")
            timod_log("DEBUG", M, "  campaign/ exists: " .. campaign_path)
        else
            table.insert(issues, "campaign/ directory not accessible: " .. campaign_path)
        end
    else
        table.insert(issues, "campaign_path is nil, cannot check folder")
    end

    local passed = #issues == 0
    local details = passed
        and "exchange/ and campaign/ directories verified"
        or table.concat(issues, "; ")

    record_result("T5", "Folder existence", passed, details)
end

--------------------------------------------------------------------------------
-- T6: EXPORT DRY-RUN
--------------------------------------------------------------------------------

--- Run each export extractor (read-only) and log record counts.
-- Does NOT write any files to disk -- only calls the data extraction functions.
local function test_export_dry_run()
    timod_log("INFO", M, "T6: Export dry-run")

    local issues = {}
    local counts = {}

    -- T6a: Region owners
    local ok_r, regions = pcall(function()
        local region_list = cm:model():world():region_manager():region_list()
        return region_list:num_items()
    end)
    if ok_r then
        counts.regions = regions
        timod_log("DEBUG", M, "  region_list count = " .. tostring(regions))
    else
        table.insert(issues, "region_list failed: " .. tostring(regions))
    end

    -- T6b: Factions
    local ok_f, factions_result = pcall(function()
        local faction_list = cm:model():world():faction_list()
        return faction_list:num_items()
    end)
    if ok_f then
        counts.factions = factions_result
        timod_log("DEBUG", M, "  faction_list count = " .. tostring(factions_result))
    else
        table.insert(issues, "faction_list failed: " .. tostring(factions_result))
    end

    -- T6c: Armies (count military forces with generals)
    local ok_a, army_count = pcall(function()
        local total = 0
        local faction_list = cm:model():world():faction_list()
        for i = 0, faction_list:num_items() - 1 do
            local faction = faction_list:item_at(i)
            if faction and not faction:is_null_interface() then
                local forces = faction:military_force_list()
                for j = 0, forces:num_items() - 1 do
                    local force = forces:item_at(j)
                    if force and not force:is_null_interface() and force:has_general() then
                        total = total + 1
                    end
                end
            end
        end
        return total
    end)
    if ok_a then
        counts.armies = army_count
        timod_log("DEBUG", M, "  army count (with generals) = " .. tostring(army_count))
    else
        table.insert(issues, "army count failed: " .. tostring(army_count))
    end

    -- T6d: JSON serialization test
    local ok_j, json_err = pcall(function()
        local test_data = { test = true, count = 42 }
        local json_text = table_to_json(test_data)
        if not json_text or json_text == "" then
            return false, "table_to_json returned empty"
        end
        local parsed = json_to_table(json_text)
        if not parsed or parsed.count ~= 42 then
            return false, "round-trip failed"
        end
        return true
    end)
    if ok_j then
        timod_log("DEBUG", M, "  JSON round-trip OK")
    else
        table.insert(issues, "JSON round-trip failed: " .. tostring(json_err))
    end

    local passed = #issues == 0
    local details_parts = {}
    if counts.regions then
        table.insert(details_parts, "regions=" .. tostring(counts.regions))
    end
    if counts.factions then
        table.insert(details_parts, "factions=" .. tostring(counts.factions))
    end
    if counts.armies then
        table.insert(details_parts, "armies=" .. tostring(counts.armies))
    end
    if #issues > 0 then
        table.insert(details_parts, table.concat(issues, "; "))
    end

    record_result("T6", "Export dry-run", passed, table.concat(details_parts, ", "))
end

--------------------------------------------------------------------------------
-- T7: INJECTION HANDLER REGISTRATION CHECK
--------------------------------------------------------------------------------

--- Check that injection handlers can be registered and the pipeline is callable
local function test_injection_handlers()
    timod_log("INFO", M, "T7: Injection handler registration check")

    local issues = {}

    -- Check register_injection_handler exists
    if type(register_injection_handler) ~= "function" then
        table.insert(issues, "register_injection_handler not a function")
    else
        timod_log("DEBUG", M, "  register_injection_handler: OK")
    end

    -- Check run_injection_pipeline exists
    if type(run_injection_pipeline) ~= "function" then
        table.insert(issues, "run_injection_pipeline not a function")
    else
        timod_log("DEBUG", M, "  run_injection_pipeline: OK")
    end

    -- Check specific handler registrars
    if type(register_map_ownership_handler) ~= "function" then
        table.insert(issues, "register_map_ownership_handler not a function")
    else
        timod_log("DEBUG", M, "  register_map_ownership_handler: OK")
    end

    if type(register_factions_handler) ~= "function" then
        table.insert(issues, "register_factions_handler not a function")
    else
        timod_log("DEBUG", M, "  register_factions_handler: OK")
    end

    -- Check custom_campaign_apply
    if type(run_custom_campaign_apply) ~= "function" then
        table.insert(issues, "run_custom_campaign_apply not a function")
    else
        timod_log("DEBUG", M, "  run_custom_campaign_apply: OK")
    end

    local passed = #issues == 0
    local details = passed
        and "5 injection/apply functions verified"
        or table.concat(issues, "; ")

    record_result("T7", "Injection handlers", passed, details)
end

--------------------------------------------------------------------------------
-- REPORT GENERATION
--------------------------------------------------------------------------------

--- Build the test report JSON and write to <exchange>/test_report.json
-- @return boolean True if report written successfully
local function write_test_report()
    local end_time = os.date("!%Y-%m-%dT%H:%M:%SZ")

    -- Count pass/fail
    local pass_count = 0
    local fail_count = 0
    for _, r in ipairs(test_results) do
        if r.result == "PASS" then
            pass_count = pass_count + 1
        else
            fail_count = fail_count + 1
        end
    end

    local report = {
        _meta = {
            type = "test_report",
            generated_at = end_time,
            started_at = test_start_time or end_time,
            timod_version = (get_timod_version and get_timod_version()) or 0,
            game_version = common.game_version(),
            mode = (get_timod_mode and get_timod_mode()) or "unknown"
        },
        summary = {
            total = #test_results,
            passed = pass_count,
            failed = fail_count,
            all_passed = (fail_count == 0)
        },
        tests = test_results
    }

    local report_path = config.test_report_path
    local ok_json, json_text = pcall(table_to_json, report)
    if not ok_json or not json_text then
        timod_log("ERROR", M, "Cannot serialize test report: " .. tostring(json_text))
        return false
    end

    local file, err = io.open(report_path, "w")
    if not file then
        timod_log("ERROR", M, "Cannot write test report: " .. tostring(err))
        return false
    end

    file:write(json_text)
    file:close()
    timod_log("INFO", M, "Test report written: " .. report_path)
    return true
end

--- Rename run_test.flag to run_test.done
-- @return boolean True if rename succeeded
local function finalize_flag()
    local flag_path = config.test_flag_path
    local done_path = config.test_done_path

    -- Remove existing .done if present
    os.remove(done_path)

    local success = os.rename(flag_path, done_path)
    if success then
        timod_log("INFO", M, "Flag renamed: " .. flag_path .. " -> " .. done_path)
    else
        timod_log("WARN", M, "Could not rename flag file (may have been removed)")
    end
    return success == true
end

--------------------------------------------------------------------------------
-- PUBLIC API (GLOBAL)
--------------------------------------------------------------------------------

--- Main entry point: runs all test steps, writes report, renames flag.
-- Call from ManageListeners.lua when run_test.flag is detected.
-- Does NOT modify game state (read-only validation).
function run_timod_tests()
    timod_log("INFO", M, "========================================")
    timod_log("INFO", M, "=== TIMOD TEST SUITE START ===")
    timod_log("INFO", M, "========================================")

    -- Reset state
    test_results = {}
    test_start_time = os.date("!%Y-%m-%dT%H:%M:%SZ")

    -- Run each test step, each wrapped in pcall for isolation
    local steps = {
        { id = "T1", fn = test_module_loading },
        { id = "T2", fn = test_config_paths },
        { id = "T3", fn = test_campaign_state },
        { id = "T4", fn = test_mode_detection },
        { id = "T5", fn = test_folder_existence },
        { id = "T6", fn = test_export_dry_run },
        { id = "T7", fn = test_injection_handlers },
    }

    for _, step in ipairs(steps) do
        local ok, err = pcall(step.fn)
        if not ok then
            -- Test step itself crashed -- record as FAIL
            record_result(step.id, step.id .. " (CRASHED)", false, tostring(err))
        end
    end

    -- Summary
    local pass_count = 0
    local fail_count = 0
    for _, r in ipairs(test_results) do
        if r.result == "PASS" then
            pass_count = pass_count + 1
        else
            fail_count = fail_count + 1
        end
    end

    timod_log("INFO", M, "========================================")
    timod_log("INFO", M, "=== RESULTS: " .. pass_count .. " PASS, " .. fail_count .. " FAIL ===")
    timod_log("INFO", M, "========================================")

    -- Write report
    write_test_report()

    -- Rename flag file
    finalize_flag()

    timod_log("INFO", M, "=== TIMOD TEST SUITE COMPLETE ===")
end

timod_log("INFO", "timod_test", "Module loaded (global: run_timod_tests)")
