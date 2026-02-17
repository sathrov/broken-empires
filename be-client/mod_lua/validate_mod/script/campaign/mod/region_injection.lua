-- region_injection.lua
-- Handler for map_ownership injection type
--
-- Purpose:
--   Apply region ownership changes from injection file.
--   Provides handler for "map_ownership" injection type.
--
-- IMPORTANT: Must be loaded with core:load_global_script (NOT require)
--   Requires global function register_injection_handler from injection_pipeline.lua
--   TW3's require() does NOT share globals between scripts.
--
-- Usage:
--   core:load_global_script("injection_pipeline")  -- must be loaded first
--   core:load_global_script("region_injection")
--   register_map_ownership_handler()  -- call to register the handler
--
-- Global functions exported:
--   register_map_ownership_handler() - Registers map_ownership handler
--
-- Injection file format:
--   { "_meta": {...}, "data": [{"region_key": "...", "faction_key": "..."}] }
--   faction_key = "" means region becomes abandoned (ruin)

--------------------------------------------------------------------------------
-- LOCAL HELPERS
--------------------------------------------------------------------------------

--- Validate injection data structure
-- @param data table Parsed JSON data
-- @return boolean True if valid
-- @return string|nil Error message if invalid
local function validate_data(data)
    if not data.data then
        return false, "Missing 'data' array in injection file"
    end

    if type(data.data) ~= "table" then
        return false, "'data' is not an array"
    end

    return true, nil
end

--- Apply region ownership changes and track first region per faction for capital
-- @param data table Parsed injection data
-- @return table Statistics {success, failed, abandoned, faction_capitals, errors}
local function apply_region_ownership(data)
    local stats = {
        success = 0,
        failed = 0,
        abandoned = 0,
        skipped = 0,
        errors = {}
    }

    -- Track first region per faction (will become capital)
    local faction_first_region = {}

    for _, row in pairs(data.data) do
        local region_key = row.region_key
        local faction_key = row.faction_key

        if not region_key then
            out("TIMOD [map_ownership] WARNING: Row missing region_key, skipping")
            stats.failed = stats.failed + 1
            table.insert(stats.errors, "missing_region_key")
        elseif faction_key == nil then
            out("TIMOD [map_ownership] WARNING: Row missing faction_key for " .. region_key .. ", skipping")
            stats.failed = stats.failed + 1
            table.insert(stats.errors, "missing_faction_key:" .. region_key)
        elseif faction_key == "" or faction_key == "rebels" then
            -- Empty faction_key or "rebels" = make region abandoned (ruin)
            -- Guard: verify region exists on this map before abandoning
            local region_check = cm:get_region(region_key)
            if not region_check or region_check:is_null_interface() then
                out("TIMOD [map_ownership] SKIP: Region not on map: " .. region_key)
                stats.skipped = stats.skipped + 1
            else
                cm:set_region_abandoned(region_key)
                stats.abandoned = stats.abandoned + 1
            end
        else
            -- Validate faction and region exist
            local region = cm:get_region(region_key)
            local faction = cm:get_faction(faction_key)

            if not region or region:is_null_interface() then
                -- Region doesn't exist on this map, skip silently
                out("TIMOD [map_ownership] SKIP: Region not on map: " .. region_key)
                stats.skipped = stats.skipped + 1
            elseif not faction or faction:is_null_interface() then
                -- Fallback: faction not found -> make region abandoned (ruin)
                out("TIMOD [map_ownership] WARNING: Faction not found: " .. faction_key .. " -> abandoning " .. region_key)
                cm:set_region_abandoned(region_key)
                stats.abandoned = stats.abandoned + 1
            else
                -- Transfer region to faction
                cm:transfer_region_to_faction(region_key, faction_key)
                cm:heal_garrison(region:cqi())
                stats.success = stats.success + 1

                -- Track first region for this faction (for capital)
                if not faction_first_region[faction_key] then
                    faction_first_region[faction_key] = region_key
                end
            end
        end
    end

    stats.faction_capitals = faction_first_region
    return stats
end

--- Set capitals for each faction (first region received)
-- @param faction_capitals table {faction_key = region_key}
local function set_faction_capitals(faction_capitals)
    for faction_key, region_key in pairs(faction_capitals) do
        local faction = cm:get_faction(faction_key)
        local region = cm:get_region(region_key)

        if faction and region then
            cm:change_home_region_of_faction(faction, region)
            out("TIMOD [map_ownership] Capital set: " .. faction_key .. " -> " .. region_key)
        end
    end
end

--- Teleport all faction armies to their capital region
-- @param faction_capitals table {faction_key = region_key}
local function teleport_armies_to_capitals(faction_capitals)
    local teleported = 0

    for faction_key, region_key in pairs(faction_capitals) do
        local faction = cm:get_faction(faction_key)
        if faction then
            local characters = faction:character_list()
            for i = 0, characters:num_items() - 1 do
                local character = characters:item_at(i)

                -- Only teleport mobile generals with armies
                if cm:char_is_mobile_general_with_army(character) then
                    local cqi = character:cqi()
                    local char_lookup = cm:char_lookup_str(cqi)

                    -- Find valid spawn location near the capital
                    local pos_x, pos_y = cm:find_valid_spawn_location_for_character_from_settlement(
                        faction_key,
                        region_key,
                        false,  -- not on sea
                        true,   -- in same region
                        5       -- preferred distance
                    )

                    if pos_x ~= -1 and pos_y ~= -1 then
                        cm:teleport_to(char_lookup, pos_x, pos_y)
                        teleported = teleported + 1
                    else
                        out("TIMOD [map_ownership] WARNING: Could not find spawn location for army of " .. faction_key)
                    end
                end
            end
        end
    end

    out("TIMOD [map_ownership] Teleported " .. teleported .. " armies to capitals")
end

--------------------------------------------------------------------------------
-- HANDLER REGISTRATION
--------------------------------------------------------------------------------

--- Handler for map_ownership injection type
-- @param file_path string Path to the injection file (for logging)
-- @param data table Parsed JSON data
-- @return table {success=bool, errors={}}
local function handle_map_ownership(file_path, data)
    out("TIMOD [map_ownership] Processing map ownership injection...")

    -- Validate structure
    local valid, err = validate_data(data)
    if not valid then
        out("TIMOD [map_ownership] ERROR: " .. err)
        return {success = false, errors = {err}}
    end

    -- Log source info if available
    if data._meta then
        out("TIMOD [map_ownership] Source: " .. tostring(data._meta.source or "unknown"))
        out("TIMOD [map_ownership] Rows to process: " .. tostring(#data.data))
    elseif data._export then
        -- Legacy format support
        out("TIMOD [map_ownership] Source: " .. tostring(data._export.source_db or "unknown"))
        out("TIMOD [map_ownership] Rows to process: " .. tostring(data._export.row_count or #data.data))
    end

    -- Apply region ownership changes
    local stats = apply_region_ownership(data)

    out("TIMOD [map_ownership] Results: " .. stats.success .. " transferred, "
        .. stats.abandoned .. " abandoned, " .. stats.skipped .. " skipped, " .. stats.failed .. " failed")

    -- Set capitals (first region per faction)
    if stats.faction_capitals then
        set_faction_capitals(stats.faction_capitals)
    end

    -- Teleport armies to their new capitals
    if stats.faction_capitals then
        teleport_armies_to_capitals(stats.faction_capitals)
    end

    out("TIMOD [map_ownership] Injection completed")

    -- Return result for pipeline
    local success = stats.failed == 0
    return {
        success = success,
        errors = stats.errors
    }
end

--------------------------------------------------------------------------------
-- PUBLIC REGISTRATION FUNCTION (GLOBAL)
-- Note: Loaded via core:load_global_script to share global environment
--------------------------------------------------------------------------------

--- Register the map_ownership handler with injection pipeline
function register_map_ownership_handler()
    out("TIMOD [map_ownership] Registering handler...")
    if not register_injection_handler then
        out("TIMOD [map_ownership] ERROR: register_injection_handler not found")
        return false
    end
    register_injection_handler("map_ownership", handle_map_ownership)
    out("TIMOD [map_ownership] Handler registered OK")
    return true
end

out("TIMOD [region_injection] Module loaded (global: register_map_ownership_handler)")
