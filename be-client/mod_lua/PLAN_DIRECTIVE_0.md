# Implementation Plan - DIRECTIVE 0: Structured Campaign/Turn Export

**Date:** 2026-01-16
**Status:** ✅ ALL PHASES COMPLETE
**Scope:** Refactor JSON export structure to organize by campaign and turn

---

## Objective

Transform the flat export structure into a hierarchical organization:

```
timod/exchange/
├── active_campaign.json              # Updated each session
└── <campaign_id>/
    ├── campaign_info.json            # At campaign launch (one-shot)
    ├── turn_1/
    │   ├── {table}.json
    │   ├── factions/{key}.json
    │   └── _complete                 # Written LAST (triggers pipeline)
    └── turn_N/
        └── ...
```

---

## Current vs. Target State

| Aspect | Current | Target |
|--------|---------|--------|
| Structure | `timod/exchange/*.json` (flat) | `timod/exchange/<campaign_id>/turn_<N>/` |
| Campaign ID | None | `camp_YYYYMMDD_HHMMSS` |
| Completion signal | None | `_complete` marker file |
| History | Overwritten each turn | Preserved per turn |

---

## Implementation Phases

### Phase 1: Core Infrastructure ✅ COMPLETE

#### 1.1 Create `campaign_state.lua` (NEW MODULE) ✅

**Purpose:** Manage campaign identity and dynamic path generation

**Functions:**
```lua
-- NEW CAMPAIGN: Generate + save ID with cm:set_saved_value()
-- Called from FirstTickAfterNewCampaignStarted
create_campaign_id()

-- EVERY LOAD: Retrieve ID with cm:get_saved_value()
-- Called from FirstTickAfterWorldCreated
load_campaign_id()

-- Return stored campaign ID from memory
get_campaign_id()

-- Build path: exchange/<campaign_id>/
get_campaign_path()

-- Build path: exchange/<campaign_id>/turn_<N>/
get_turn_path(turn_number)

-- Build path for specific subfolder within turn
get_turn_subpath(turn_number, subfolder)

-- Path to active_campaign.json
get_active_campaign_file()

-- ISO8601 timestamp for JSON files
get_iso_timestamp()

-- Data structure for active_campaign.json
get_active_campaign_data(campaign_key)

-- Write active_campaign.json file
write_active_campaign()
```

**Storage:**
- Persistent: `cm:set_saved_value("timod_campaign_id", id)` (survives save/load)
- Memory: `_G.timod_campaign_id` (session only)

---

#### 1.2 Modify `config.lua` ✅

**Changes:**
- Keep base constants: `timod_path`, `exchange_path`
- Add helper function: `config.build_path(...)` for path concatenation
- Add directory creation utilities (see 1.3)
- Mark deprecated paths with `[DEPRECATED]` comments

**Keep:**
```lua
config.timod_path      = "timod/"
config.exchange_path   = "timod/exchange/"
config.orders_path     = "timod/orders/"
```

**Deprecated (kept for backward compatibility):**
```lua
config.campaign_info_file  -- [DEPRECATED] use get_campaign_path()
config.region_owners_file  -- [DEPRECATED] use get_turn_path()
config.current_tour_file   -- [DEPRECATED] info in _context
config.factions_dir        -- [DEPRECATED] use get_turn_subpath()
config.battles_dir         -- [DEPRECATED] use get_turn_subpath()
```

---

#### 1.3 Directory Creation Utilities ✅

**Problem:** No folder creation existed - `io.open()` fails silently if parent directory missing.

**Solution:** Added utilities in `config.lua` using `os.execute("mkdir")` (Windows):

```lua
-- Create directory and all parents
config.ensure_directory_exists(path)

-- Extract parent directory from file path
config.get_parent_directory(file_path)

-- Ensure parent exists before writing file (CALL BEFORE io.open)
config.ensure_parent_exists(file_path)
```

**Usage pattern:**
```lua
local file_path = get_turn_path(turn) .. "region_ownership.json"
config.ensure_parent_exists(file_path)  -- Creates timod/exchange/camp_.../turn_N/
local file = io.open(file_path, "w")
```

**Notes:**
- Uses Windows `mkdir` command (creates parents automatically)
- `2>nul` suppresses "already exists" error message
- Converts forward slashes to backslashes for Windows compatibility

---

### Phase 2: Session Files ✅ COMPLETE

#### 2.1 Create `active_campaign.json` ✅

**Location:** `timod/exchange/active_campaign.json`
**Written:** At each `FirstTickAfterWorldCreated`
**Content:**
```json
{
  "campaign_id": "camp_20260116_143052",
  "campaign_key": "wh3_main_combi_map",
  "started_at": "2026-01-16T14:30:52Z"
}
```

**Purpose:** Pipeline knows which campaign folder to monitor

**Implementation:** Added `write_active_campaign()` function in `campaign_state.lua`

---

#### 2.2 Move `campaign_info.json` ✅

**From:** `exchange/campaign_info.json`
**To:** `exchange/<campaign_id>/campaign_info.json`

**Trigger:** Generated at each session start

**Changes in `campaign_info.lua`:**
- Added `require("campaign_state")`
- Updated `export_campaign_info()` to use `get_campaign_path()`
- Added `config.ensure_parent_exists()` before writing

---

#### 2.3 Update `ManageListeners.lua` ✅

**Important Fix:** Campaign ID persistence across save/load

| Event | Trigger | Action |
|-------|---------|--------|
| `FirstTickAfterNewCampaignStarted` | New campaign only | `create_campaign_id()` |
| `FirstTickAfterWorldCreated` | Every load | `load_campaign_id()` |

**New listener for new campaigns:**
```lua
core:add_listener(
    "TIMOD_NewCampaignStarted",
    "FirstTickAfterNewCampaignStarted",
    true,
    new_campaign_started,
    false  -- Only triggers once
)
```

**Changes to `world_is_created()`:**
```lua
-- Phase 1: Charger l'ID depuis la sauvegarde
load_campaign_id()            -- cm:get_saved_value()
write_active_campaign()       -- Écrit active_campaign.json

-- Phase 2: Données campagne (one-shot)
export_campaign_info()        -- Dans <campaign_id>/
write_region_list_to_json()

-- Phase 3: Données du tour
record_current_tour()
update_faction_data(context)
write_region_owners_to_json()
```

---

### Phase 3: Turn-Based Exports ✅ COMPLETE

#### 3.1 Modify `get_all_region_owners.lua` ✅

**Current path:** `exchange/region_ownership.json`
**New path:** `exchange/<campaign_id>/turn_<N>/region_ownership.json`

**Changes:**
- Added `require("campaign_state")`
- Updated `write_region_owners_to_json()` to use `get_turn_path(turn)`
- Added `config.ensure_parent_exists()` before writing
- Updated log messages with module prefix `[region_owners]`

---

#### 3.2 Modify `watch_current_tour.lua`

**Status:** Deferred - turn info is in `_context` of all JSON files

**Recommendation:** Deprecate for simplicity (no changes needed)

---

### Phase 4: Completion Signal ✅ COMPLETE

#### 4.1 Create `turn_completion.lua` (NEW MODULE) ✅

**Purpose:** Write `_complete` marker file as final step of turn export

**Functions:**
```lua
-- Write completion marker - MUST BE CALLED LAST
write_completion_marker(file_count)
```

**Output file:** `exchange/<campaign_id>/turn_<N>/_complete`

**Content:**
```json
{
  "turn": 5,
  "file_count": 1,
  "generated_at": "2026-01-16T14:35:00Z"
}
```

**Critical:** This file triggers the Python pipeline import

---

#### 4.2 Modify `ManageListeners.lua` ✅

**Added module loading:**
```lua
require("turn_completion")         -- Marqueur _complete (fin de tour)
```

**Changes to `world_is_created()`:**
```lua
function world_is_created(context)
    -- Phase 1: Charger l'ID de campagne
    load_campaign_id()
    write_active_campaign()

    -- Phase 2: Données campagne (one-shot)
    export_campaign_info()
    write_region_list_to_json()

    -- Phase 3: Données du tour
    record_current_tour()
    update_faction_data(context)
    write_region_owners_to_json()

    -- DERNIER: Marqueur de complétion
    write_completion_marker(1)
end
```

**Changes to `world_start_a_new_round()`:**
```lua
function world_start_a_new_round(context)
    -- Données du tour
    record_current_tour()
    update_faction_data(context)
    write_region_owners_to_json()

    -- DERNIER: Marqueur de complétion
    write_completion_marker(1)
end
```

---

## Files Summary

### New Files (2)

| File | Purpose | Status |
|------|---------|--------|
| `campaign_state.lua` | Campaign ID generation and path management | ✅ Created |
| `turn_completion.lua` | Write `_complete` marker file | ✅ Phase 4 |

### Modified Files (4)

| File | Changes | Status |
|------|---------|--------|
| `config.lua` | Add path builder, directory utilities, mark deprecated paths | ✅ Phase 1 |
| `ManageListeners.lua` | Orchestrate init sequence, completion marker | ✅ Phase 2+4 |
| `campaign_info.lua` | New output path in campaign folder | ✅ Phase 2 |
| `get_all_region_owners.lua` | New output path in turn folder | ✅ Phase 3 |

### Out of Scope

| File | Reason |
|------|--------|
| `ManageFaction.lua` | Obsolete version - will be migrated separately |
| `ManageBattle.lua` | Obsolete version - will be migrated separately |

---

## Dependency Graph

```
campaign_state.lua (NEW)
       │
       ├──────────────────────────────────┐
       ▼                                  ▼
config.lua                         turn_completion.lua (NEW)
       │                                  │
       ▼                                  │
┌──────────────────────────────┐          │
│  Export Modules (parallel)   │          │
│  ├─ campaign_info.lua        │          │
│  └─ get_all_region_owners.lua│          │
└──────────────────────────────┘          │
       │                                  │
       └──────────────┬───────────────────┘
                      ▼
            ManageListeners.lua
            (orchestration)
```

---

## Validation Checklist

- [x] `campaign_state.lua` generates unique ID once per campaign (Phase 1)
- [x] Directory creation utilities available in `config.lua` (Phase 1)
- [x] `active_campaign.json` written at every session start (Phase 2)
- [x] `campaign_info.json` in `<campaign_id>/` folder (Phase 2)
- [x] `ManageListeners.lua` orchestrates init sequence (Phase 2)
- [x] Turn data in `<campaign_id>/turn_<N>/` folders (Phase 3)
- [x] `_complete` marker written LAST (Phase 4)
- [x] `turn_completion.lua` module created (Phase 4)
- [ ] Pipeline detects new turns via `_complete` files (Python side)
- [ ] Integration test with actual game

---

## Notes

- All paths remain relative to `<game_root>/`
- Lua `os.date()` used for timestamp generation
- Directory creation handled before file writes
- `math.huge` unavailable in TW3 Lua - use fallback values
