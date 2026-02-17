-- campaign_state.lua
-- Gestion de l'identite de campagne et des chemins dynamiques
--
-- Ce module genere un ID unique par campagne (camp_YYYYMMDD_HHMMSS)
-- et fournit les fonctions pour construire les chemins d'export par tour.
--
-- Usage:
--   require("campaign_state")
--   init_campaign_id()                    -- Appeler UNE SEULE FOIS au lancement
--   local id = get_campaign_id()          -- Recuperer l'ID en memoire
--   local path = get_turn_path(5)         -- "timod/exchange/camp_.../turn_5/"

local config = require("config")
require("json")

--------------------------------------------------------------------------------
-- STOCKAGE GLOBAL
--------------------------------------------------------------------------------

-- L'ID de campagne est stocke en global pour persister toute la session
-- Initialise a nil, genere une seule fois par init_campaign_id()
_G.timod_campaign_id = _G.timod_campaign_id or nil

--------------------------------------------------------------------------------
-- FONCTIONS PRIVEES
--------------------------------------------------------------------------------

-- Genere un timestamp au format YYYYMMDD_HHMMSS
local function generate_timestamp()
    local date_info = os.date("*t")
    return string.format("%04d%02d%02d_%02d%02d%02d",
        date_info.year,
        date_info.month,
        date_info.day,
        date_info.hour,
        date_info.min,
        date_info.sec
    )
end

-- Genere un timestamp ISO8601 pour les fichiers JSON
local function get_iso8601_timestamp()
    local date_info = os.date("*t")
    return string.format("%04d-%02d-%02dT%02d:%02d:%02dZ",
        date_info.year,
        date_info.month,
        date_info.day,
        date_info.hour,
        date_info.min,
        date_info.sec
    )
end

--------------------------------------------------------------------------------
-- CONSTANTES
--------------------------------------------------------------------------------

-- Cle pour le systeme de sauvegarde du campaign_manager
local SAVED_VALUE_KEY = "timod_campaign_id"

--------------------------------------------------------------------------------
-- FONCTIONS PUBLIQUES
--------------------------------------------------------------------------------

--- Genere et sauvegarde l'ID de campagne (NOUVELLE CAMPAGNE UNIQUEMENT)
-- Appeler depuis FirstTickAfterNewCampaignStarted
-- Format: camp_YYYYMMDD_HHMMSS
-- Utilise cm:set_saved_value() pour persister dans la sauvegarde
function create_campaign_id()
    local campaign_id = "camp_" .. generate_timestamp()

    -- Sauvegarder dans le systeme de sauvegarde du jeu
    cm:set_saved_value(SAVED_VALUE_KEY, campaign_id)

    -- Stocker en memoire pour la session
    _G.timod_campaign_id = campaign_id

    out("TIMOD [campaign_state] NEW Campaign ID created: " .. campaign_id)
    return campaign_id
end

--- Charge l'ID de campagne depuis la sauvegarde (CHAQUE LOAD)
-- Appeler depuis FirstTickAfterWorldCreated
-- Utilise cm:get_saved_value() pour recuperer l'ID sauvegarde
function load_campaign_id()
    local saved_id = cm:get_saved_value(SAVED_VALUE_KEY)

    if saved_id then
        _G.timod_campaign_id = saved_id
        out("TIMOD [campaign_state] Campaign ID loaded from save: " .. saved_id)
        return saved_id
    else
        -- Fallback: ancienne sauvegarde sans ID? Generer un nouveau
        out("TIMOD [campaign_state] WARNING: No saved campaign ID found, creating new one")
        return create_campaign_id()
    end
end

--- Retourne l'ID de campagne stocke en memoire
-- @return string|nil L'ID de campagne ou nil si non initialise
function get_campaign_id()
    if not _G.timod_campaign_id then
        out("TIMOD [campaign_state] WARNING: Campaign ID not in memory, call load_campaign_id() first")
    end
    return _G.timod_campaign_id
end

--- Construit le chemin du dossier de campagne
-- @return string "timod/exchange/<campaign_id>/"
function get_campaign_path()
    local campaign_id = get_campaign_id()
    if not campaign_id then
        return nil
    end
    return config.exchange_path .. campaign_id .. "/"
end

--- Construit le chemin du dossier pour un tour specifique
-- @param turn_number number Le numero du tour
-- @return string "timod/exchange/<campaign_id>/turn_<N>/"
function get_turn_path(turn_number)
    local campaign_path = get_campaign_path()
    if not campaign_path then
        return nil
    end
    return campaign_path .. "turn_" .. tostring(turn_number) .. "/"
end

--- Construit le chemin d'un sous-dossier dans un tour
-- @param turn_number number Le numero du tour
-- @param subfolder string Le nom du sous-dossier (ex: "factions", "battles")
-- @return string "timod/exchange/<campaign_id>/turn_<N>/<subfolder>/"
function get_turn_subpath(turn_number, subfolder)
    local turn_path = get_turn_path(turn_number)
    if not turn_path then
        return nil
    end
    return turn_path .. subfolder .. "/"
end

--- Retourne le chemin du fichier active_campaign.json
-- @return string "timod/exchange/active_campaign.json"
function get_active_campaign_file()
    return config.exchange_path .. "active_campaign.json"
end

--- Retourne un timestamp ISO8601 pour les fichiers JSON
-- @return string "YYYY-MM-DDTHH:MM:SSZ"
function get_iso_timestamp()
    return get_iso8601_timestamp()
end

--- Retourne les donnees pour active_campaign.json
-- @param campaign_type string La cle de la campagne (ex: "wh3_main_combi_map")
-- @return table Les donnees formatees pour JSON
function get_active_campaign_data(campaign_type)
    return {
        campaign_id = get_campaign_id(),
        campaign_type = campaign_type or "unknown",
        started_at = get_iso8601_timestamp()
    }
end

--------------------------------------------------------------------------------
-- ECRITURE FICHIERS
--------------------------------------------------------------------------------

--- Ecrit le fichier active_campaign.json
-- Appele a chaque session (FirstTickAfterWorldCreated)
-- Indique au pipeline quelle campagne est active
function write_active_campaign()
    local campaign_id = get_campaign_id()
    if not campaign_id then
        out("TIMOD [campaign_state] ERROR: Cannot write active_campaign.json - no campaign_id")
        return false
    end

    local campaign_type = cm:get_campaign_name()
    local data = get_active_campaign_data(campaign_type)
    local file_path = get_active_campaign_file()

    -- Note: exchange folder created at init, no ensure_parent_exists needed

    local json_text = table_to_json(data)
    local file, err = io.open(file_path, "w")

    if file then
        file:write(json_text)
        file:close()
        out("TIMOD [campaign_state] active_campaign.json -> " .. file_path)
        out("TIMOD [campaign_state]   campaign_id = " .. campaign_id)
        out("TIMOD [campaign_state]   campaign_type = " .. campaign_type)
        return true
    else
        out("TIMOD [campaign_state] ERROR writing " .. file_path .. ": " .. tostring(err))
        return false
    end
end

--------------------------------------------------------------------------------
-- FOLDER INITIALIZATION (performance optimization)
--------------------------------------------------------------------------------

--- Creates base exchange folders at startup.
-- Call once in world_is_created after load_campaign_id.
-- Avoids os.execute calls during data export.
--
-- Optimization: If the campaign_id was loaded from a save (not freshly created),
-- the folders already exist from a previous session. Skip os.execute(mkdir) calls
-- to avoid flashing CMD windows on every battle return / campaign map reload.
function init_exchange_folders()
    local campaign_path = get_campaign_path()
    if not campaign_path then
        out("TIMOD [campaign_state] WARNING: Cannot init folders - campaign_id not ready")
        return false
    end

    -- Check if this is a returning session (folders already exist from a previous load)
    -- cm:get_saved_value returns the campaign_id if it was persisted in a prior session.
    -- If the ID was loaded from save (not freshly created this instant), folders exist.
    if _G.timod_folders_initialized then
        out("TIMOD [campaign_state] Exchange folders already initialized this session - skipping mkdir")
        return true
    end

    -- Verify if directories already exist using io.open write-probe (no CMD window)
    -- Try to create a temp file in the campaign folder; if it succeeds, dir exists
    local probe_path = campaign_path .. "_dir_probe"
    local probe_file = io.open(probe_path, "w")
    if probe_file then
        probe_file:close()
        os.remove(probe_path)
        out("TIMOD [campaign_state] Exchange folders already exist - skipping mkdir")
        _G.timod_folders_initialized = true
        return true
    end

    -- Folders may not exist yet (new campaign or first load) - create them
    config.ensure_directory_exists(config.exchange_path)
    config.ensure_directory_exists(campaign_path)
    _G.timod_folders_initialized = true

    out("TIMOD [campaign_state] Exchange folders created")
    return true
end

--- Creates turn folder at start of each turn.
-- Call once at beginning of world_start_a_new_round.
-- Uses io.open probe to skip mkdir if folder already exists (avoids CMD flash).
-- @param turn number The turn number.
function init_turn_folder(turn)
    local turn_path = get_turn_path(turn)
    if not turn_path then
        out("TIMOD [campaign_state] WARNING: Cannot init turn folder - campaign_id not ready")
        return false
    end

    -- Probe: try writing a temp file to check if turn folder exists (no CMD window)
    local probe_path = turn_path .. "_dir_probe"
    local probe_file = io.open(probe_path, "w")
    if probe_file then
        probe_file:close()
        os.remove(probe_path)
        out("TIMOD [campaign_state] Turn folder already exists: " .. turn_path)
        return true
    end

    config.ensure_directory_exists(turn_path)
    out("TIMOD [campaign_state] Turn folder created: " .. turn_path)
    return true
end

--------------------------------------------------------------------------------
-- DEBUG
--------------------------------------------------------------------------------

--- Affiche l'etat actuel du module (pour debug)
function debug_campaign_state()
    out("TIMOD [campaign_state] === DEBUG ===")
    out("TIMOD [campaign_state] campaign_id: " .. tostring(_G.timod_campaign_id))
    out("TIMOD [campaign_state] campaign_path: " .. tostring(get_campaign_path()))
    out("TIMOD [campaign_state] turn_path(1): " .. tostring(get_turn_path(1)))
    out("TIMOD [campaign_state] === END DEBUG ===")
end
