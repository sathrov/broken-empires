"""
Surveillance des fichiers JSON exportés par le mod.

Permet de détecter automatiquement les nouveaux exports
et de déclencher leur traitement.

Classes:
- FileWatcher: Surveillant de fichiers simple (legacy)
- CampaignWatcher: Surveillant multi-campagne avec détection _complete
"""

import os
import sys
import time
import json
import shutil
from pathlib import Path
from typing import Callable, Any
from dataclasses import dataclass, field
from datetime import datetime
import threading
import re


# ============================================================================
# Parent process monitoring (orphan protection)
# ============================================================================


def _open_parent_handle():
    """
    Open a Windows handle to the parent process for orphan detection.

    Uses kernel32.OpenProcess with SYNCHRONIZE access to pin the process
    kernel object. This prevents PID-recycling false positives: even if
    the parent PID is reused by another process, the handle still refers
    to the original parent.

    Returns:
        int (handle) or None if not on Windows or cannot open.
    """
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        ppid = os.getppid()
        if ppid <= 0:
            return None
        SYNCHRONIZE = 0x00100000
        handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE, False, ppid)
        return handle if handle else None
    except Exception:
        return None


def _is_parent_alive(handle) -> bool:
    """
    Check if the parent process (by handle) is still alive.

    Uses WaitForSingleObject with zero timeout for a non-blocking check.
    Returns WAIT_TIMEOUT (258) when the process is still running, or
    WAIT_OBJECT_0 (0) when it has terminated.

    Args:
        handle: Windows process handle from _open_parent_handle(), or None.

    Returns:
        True if the parent is alive or if monitoring is disabled (handle is None).
    """
    if handle is None:
        return True  # monitoring disabled, assume alive
    try:
        import ctypes
        WAIT_TIMEOUT = 0x00000102
        result = ctypes.windll.kernel32.WaitForSingleObject(handle, 0)
        return result == WAIT_TIMEOUT
    except Exception:
        return True  # on error, assume alive (safe default)


def _close_handle(handle):
    """Close a Windows process handle."""
    if handle is not None:
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(handle)
        except Exception:
            pass


@dataclass
class FileEvent:
    """Événement de fichier détecté."""
    path: Path
    event_type: str  # 'created', 'modified'
    timestamp: datetime = field(default_factory=datetime.now)
    size: int = 0


class FileWatcher:
    """Surveillant de fichiers pour le pipeline."""

    def __init__(
        self,
        watch_dir: Path,
        patterns: list[str] | None = None,
        poll_interval: float = 1.0,
    ):
        """
        Initialise le surveillant.

        Args:
            watch_dir: Répertoire à surveiller
            patterns: Patterns de fichiers (ex: ["*.json", "battle_*.json"])
            poll_interval: Intervalle de polling en secondes
        """
        self.watch_dir = watch_dir
        self.patterns = patterns or ["*.json"]
        self.poll_interval = poll_interval

        self._known_files: dict[Path, float] = {}  # path -> mtime
        self._callbacks: list[Callable[[FileEvent], None]] = []
        self._running = False
        self._thread: threading.Thread | None = None

    def on_file(self, callback: Callable[[FileEvent], None]) -> None:
        """
        Enregistre un callback pour les événements de fichier.

        Args:
            callback: Fonction appelée avec FileEvent
        """
        self._callbacks.append(callback)

    def start(self, blocking: bool = False) -> None:
        """
        Démarre la surveillance.

        Args:
            blocking: Si True, bloque le thread courant
        """
        self._running = True
        self._scan_existing()

        if blocking:
            self._watch_loop()
        else:
            self._thread = threading.Thread(target=self._watch_loop, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Arrête la surveillance."""
        self._running = False
        if self._thread:
            self._thread.join(timeout=2.0)

    def _scan_existing(self) -> None:
        """Scanne les fichiers existants."""
        if not self.watch_dir.exists():
            return

        for pattern in self.patterns:
            for file_path in self.watch_dir.glob(pattern):
                if file_path.is_file():
                    self._known_files[file_path] = file_path.stat().st_mtime

    def _watch_loop(self) -> None:
        """Boucle principale de surveillance."""
        while self._running:
            self._check_for_changes()
            time.sleep(self.poll_interval)

    def _check_for_changes(self) -> None:
        """Vérifie les changements de fichiers."""
        if not self.watch_dir.exists():
            return

        current_files: dict[Path, float] = {}

        for pattern in self.patterns:
            for file_path in self.watch_dir.glob(pattern):
                if not file_path.is_file():
                    continue

                try:
                    mtime = file_path.stat().st_mtime
                    size = file_path.stat().st_size
                except OSError:
                    continue

                current_files[file_path] = mtime

                # Nouveau fichier
                if file_path not in self._known_files:
                    self._emit_event(
                        FileEvent(
                            path=file_path,
                            event_type="created",
                            size=size,
                        )
                    )
                # Fichier modifié
                elif mtime > self._known_files[file_path]:
                    self._emit_event(
                        FileEvent(
                            path=file_path,
                            event_type="modified",
                            size=size,
                        )
                    )

        self._known_files = current_files

    def _emit_event(self, event: FileEvent) -> None:
        """Émet un événement aux callbacks."""
        for callback in self._callbacks:
            try:
                callback(event)
            except Exception as e:
                print(f"Erreur dans le callback: {e}")

    def process_pending(self) -> list[FileEvent]:
        """
        Traite les fichiers en attente (mode non-bloquant).

        Returns:
            Liste des événements détectés
        """
        events = []

        if not self.watch_dir.exists():
            return events

        for pattern in self.patterns:
            for file_path in self.watch_dir.glob(pattern):
                if not file_path.is_file():
                    continue

                try:
                    mtime = file_path.stat().st_mtime
                    size = file_path.stat().st_size
                except OSError:
                    continue

                if file_path not in self._known_files:
                    event = FileEvent(
                        path=file_path,
                        event_type="created",
                        size=size,
                    )
                    events.append(event)
                    self._known_files[file_path] = mtime
                elif mtime > self._known_files[file_path]:
                    event = FileEvent(
                        path=file_path,
                        event_type="modified",
                        size=size,
                    )
                    events.append(event)
                    self._known_files[file_path] = mtime

        return events


def classify_json_file(file_path: Path) -> str | None:
    """
    Classifie un fichier JSON selon son type.

    Args:
        file_path: Chemin vers le fichier

    Returns:
        Type de fichier: 'snapshot', 'battle', 'map' ou None
    """
    name = file_path.stem.lower()

    if "snapshot" in name or "campaign" in name:
        return "snapshot"
    elif "battle" in name:
        return "battle"
    elif "map" in name or "region" in name:
        return "map"

    # Essayer de détecter par le contenu
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if "factions" in data and "turn" in data:
            return "snapshot"
        elif "attackers" in data or "battle_id" in data:
            return "battle"
        elif "regions" in data and "provinces" in data:
            return "map"
    except (json.JSONDecodeError, IOError):
        pass

    return None


# ============================================================================
# Multi-Campaign Watcher (Phase 9 - Mlua structure)
# ============================================================================


@dataclass
class ImportResult:
    """Résultat d'import d'un tour."""
    success: bool
    campaign_id: str
    turn: int
    tables_imported: int = 0
    rows_imported: int = 0
    metadata_keys: int = 0
    errors: list[str] = field(default_factory=list)
    db_path: Path | None = None


@dataclass
class BattleImportResult:
    """Résultat d'import de batailles."""
    success: bool
    campaign_id: str
    battles_imported: int = 0
    participants_imported: int = 0
    skipped: int = 0  # Doublons ignorés
    errors: list[str] = field(default_factory=list)
    db_path: Path | None = None


@dataclass
class InjectionResponse:
    """Réponse du mod à une injection."""
    injection_type: str          # ex: "map_ownership"
    status: str                  # "done" ou "fail"
    source_path: Path            # chemin du fichier DONE_*/FAIL_*
    is_global: bool              # True si camp_all, False si campaign-specific
    campaign_id: str | None      # None si global
    response_data: dict | None = None  # contenu _response si présent
    timestamp: datetime = field(default_factory=datetime.now)


@dataclass
class ActiveCampaign:
    """
    Informations sur la campagne active.

    campaign_id: identifiant unique de l'instance (ex: camp_20260119_130628)
    campaign_type: type de campagne (ex: main_warhammer, wh3_main_chaos)
    """
    campaign_id: str
    campaign_type: str
    started_at: str


class CampaignWatcher:
    """
    Surveillant multi-campagne avec détection du marqueur _complete.

    Structure attendue dans exchange/:
        active_campaign.json
        <campaign_id>/
            campaign_info.json
            turn_N/
                *.json
                _complete
    """

    # Interval (seconds) between parent-alive checks for orphan protection
    _PARENT_CHECK_INTERVAL = 10.0

    def __init__(
        self,
        exchange_dir: Path,
        purge: bool = True,
        poll_interval: float = 2.0,
        verbose: bool = False,
        log_file: Path | None = None,
        mode: str = "standard",
        parent_handle=None,
    ):
        """
        Initialise le surveillant multi-campagne.

        Args:
            exchange_dir: Répertoire d'échange (timod/exchange/)
            purge: Si True, supprime les dossiers tour après import réussi
            poll_interval: Intervalle de polling en secondes
            verbose: Affiche les détails de chaque fichier
            log_file: Chemin vers le fichier de log (None = pas de log fichier)
            mode: Pipeline execution mode ("standard" or "custom_campaign")
            parent_handle: Windows process handle for orphan detection (None = disabled)
        """
        self.exchange_dir = exchange_dir
        self.purge = purge
        self.poll_interval = poll_interval
        self.verbose = verbose
        self.log_file = log_file
        self.mode = mode

        self._active_campaign: ActiveCampaign | None = None
        self._processed_turns: set[tuple[str, int]] = set()
        self._blocked_turns: set[tuple[str, int]] = set()  # Turns that failed validation
        self._running = False
        self._callbacks: list[Callable[[ImportResult], None]] = []
        self._injection_callbacks: list[Callable[[InjectionResponse], None]] = []
        self._processed_injections: set[Path] = set()
        self._log_handle = None

        # Orphan protection
        self._parent_handle = parent_handle
        self._last_parent_check: float = time.monotonic()

    def on_import(self, callback: Callable[[ImportResult], None]) -> None:
        """Enregistre un callback appelé après chaque import de tour."""
        self._callbacks.append(callback)

    def _emit_result(self, result: ImportResult) -> None:
        """Émet le résultat aux callbacks."""
        for callback in self._callbacks:
            try:
                callback(result)
            except Exception as e:
                self._log(f"Erreur callback: {e}")

    def _open_log(self) -> None:
        """Ouvre le fichier de log si configuré."""
        if self.log_file and not self._log_handle:
            try:
                self._log_handle = open(self.log_file, "a", encoding="utf-8")
            except IOError as e:
                print(f"Erreur ouverture log file: {e}")

    def _close_log(self) -> None:
        """Ferme le fichier de log."""
        if self._log_handle:
            try:
                self._log_handle.close()
            except IOError:
                pass
            self._log_handle = None

    def _log(self, message: str) -> None:
        """
        Ecrit un message sur stdout et dans le fichier de log.

        Args:
            message: Message à écrire
        """
        print(message)
        if self._log_handle:
            try:
                self._log_handle.write(message + "\n")
                self._log_handle.flush()
            except IOError:
                pass

    def read_active_campaign(self) -> ActiveCampaign | None:
        """
        Lit active_campaign.json et retourne les infos de campagne active.

        Returns:
            ActiveCampaign ou None si fichier absent/invalide
        """
        active_path = self.exchange_dir / "active_campaign.json"
        if not active_path.exists():
            return None

        try:
            with open(active_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            return ActiveCampaign(
                campaign_id=data["campaign_id"],
                campaign_type=data.get("campaign_type") or data.get("campaign_key", "unknown"),
                started_at=data.get("started_at", ""),
            )
        except (json.JSONDecodeError, KeyError, IOError) as e:
            self._log(f"Erreur lecture active_campaign.json: {e}")
            return None

    def find_complete_turns(self, campaign_id: str) -> list[int]:
        """
        Trouve les tours avec marqueur _complete présent.

        Args:
            campaign_id: Identifiant de la campagne

        Returns:
            Liste des numéros de tours complets (triés)
        """
        campaign_dir = self.exchange_dir / campaign_id
        if not campaign_dir.exists():
            return []

        complete_turns = []
        turn_pattern = re.compile(r"^turn_(\d+)$")

        for item in campaign_dir.iterdir():
            if not item.is_dir():
                continue

            match = turn_pattern.match(item.name)
            if not match:
                continue

            turn_num = int(match.group(1))
            complete_marker = item / "_complete"

            if complete_marker.exists():
                complete_turns.append(turn_num)

        return sorted(complete_turns)

    # Tables allowed in custom_campaign mode (contract-driven)
    _CUSTOM_ALLOWED_TABLES = {"region_ownership", "factions"}

    # Required columns per table in custom_campaign mode
    _CUSTOM_REQUIRED_COLUMNS = {
        "region_ownership": {"region_key", "faction_key", "building_key"},
        "factions": {"faction_key", "capital_region_key", "is_dead", "region_count"},
    }

    def import_turn(self, campaign_id: str, turn: int) -> ImportResult:
        """
        Importe tous les JSON d'un tour dans la base de données.

        In custom_campaign mode, applies two-phase contract validation:
        - Phase 1 (pre-import): file allowlist check
        - Phase 2 (post-import): required column validation

        Args:
            campaign_id: Identifiant de la campagne
            turn: Numéro du tour

        Returns:
            ImportResult avec détails de l'import
        """
        # Import différé pour éviter import circulaire
        from tw3_pipeline.json_parser import parse_json_file, is_autodesc_json, AutoDescParserError
        from tw3_pipeline.database import TurnDatabase, TurnDatabaseError
        from tw3_pipeline.config import get_turn_db_path

        is_custom = self.mode == "custom_campaign"

        result = ImportResult(
            success=False,
            campaign_id=campaign_id,
            turn=turn,
        )

        turn_dir = self.exchange_dir / campaign_id / f"turn_{turn}"
        if not turn_dir.exists():
            result.errors.append(f"Dossier turn_{turn} non trouvé")
            return result

        # Collecter les fichiers JSON (sauf _complete)
        json_files = [
            f for f in turn_dir.glob("*.json")
            if f.is_file() and f.name != "_complete"
        ]

        if not json_files:
            result.errors.append("Aucun fichier JSON dans le dossier")
            return result

        # ================================================================
        # Phase 1 (custom_campaign): Pre-import file allowlist validation
        # ================================================================
        if is_custom:
            validation_error = self._validate_custom_allowlist(
                json_files, campaign_id, turn
            )
            if validation_error:
                result.errors.append(validation_error)
                return result

        # Aussi vérifier campaign_info.json à la racine de la campagne
        campaign_dir = self.exchange_dir / campaign_id
        campaign_info_path = campaign_dir / "campaign_info.json"

        # Créer/ouvrir la base de données
        try:
            db = TurnDatabase(campaign_id, turn, mode=self.mode)
            result.db_path = db.db_path
        except Exception as e:
            result.errors.append(f"Erreur création base: {e}")
            return result

        # Importer campaign_info.json si présent et premier tour
        # (identical behavior regardless of mode)
        if campaign_info_path.exists() and turn == self._get_first_turn(campaign_id):
            try:
                if is_autodesc_json(campaign_info_path):
                    parsed = parse_json_file(campaign_info_path)
                    if parsed.is_metadata_file:
                        count = db.import_metadata(parsed)
                        result.metadata_keys += count
                        if self.verbose:
                            self._log(f"    + _metadata: {count} clés")
            except (AutoDescParserError, TurnDatabaseError) as e:
                result.errors.append(f"campaign_info.json: {e}")

        # Importer chaque fichier JSON du tour
        for json_file in json_files:
            try:
                if not is_autodesc_json(json_file):
                    if self.verbose:
                        self._log(f"    - {json_file.name}: ignoré (pas auto-descriptif)")
                    continue

                parsed = parse_json_file(json_file)

                if parsed.is_metadata_file:
                    count = db.import_metadata(parsed)
                    result.metadata_keys += count
                    if self.verbose:
                        self._log(f"    + _metadata: {count} clés ({json_file.name})")
                else:
                    count = db.import_table(parsed)
                    result.tables_imported += 1
                    result.rows_imported += count
                    if self.verbose:
                        self._log(f"    + {parsed.meta.table}: {count} lignes")

            except AutoDescParserError as e:
                error_msg = f"{json_file.name}: parsing error - {e}"
                result.errors.append(error_msg)
                self.move_to_errors(json_file, campaign_id, str(e))

            except TurnDatabaseError as e:
                error_msg = f"{json_file.name}: import error - {e}"
                result.errors.append(error_msg)

        # Succès si au moins une table importée et pas d'erreurs critiques
        result.success = result.tables_imported > 0 and len(result.errors) == 0

        # ================================================================
        # Phase 2 (custom_campaign): Post-import column validation
        # ================================================================
        if is_custom and result.success:
            col_error = self._validate_custom_columns(db)
            if col_error:
                result.success = False
                result.errors.append(col_error)
                # Delete .tmp file to avoid leaving corrupt DB
                if db._tmp_path and db._tmp_path.exists():
                    try:
                        # Close connections before deleting
                        import sqlite3
                        conn = sqlite3.connect(db._tmp_path)
                        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                        conn.close()
                        db._tmp_path.unlink()
                    except OSError:
                        pass
                return result

        # Finaliser la base (renommage atomique .tmp → .db)
        if result.success:
            try:
                db.finalize()
            except TurnDatabaseError as e:
                result.success = False
                result.errors.append(f"Finalisation base: {e}")

        return result

    def _validate_custom_allowlist(
        self, json_files: list[Path], campaign_id: str, turn: int
    ) -> str | None:
        """
        Phase 1: Validate that turn JSON files contain only allowed data tables.

        Metadata files (campaign_info-like) are always allowed.

        Returns:
            Error message string if validation fails, None if OK.
        """
        from tw3_pipeline.json_parser import parse_json_file, is_autodesc_json, AutoDescParserError

        found_tables: set[str] = set()

        for json_file in json_files:
            try:
                if not is_autodesc_json(json_file):
                    continue
                parsed = parse_json_file(json_file)
                if parsed.is_metadata_file:
                    continue  # Metadata files always allowed
                table_name = parsed.meta.table
                if table_name not in self._CUSTOM_ALLOWED_TABLES:
                    return (
                        f"custom_campaign: unexpected table '{table_name}' "
                        f"in turn_{turn}. Allowed: {sorted(self._CUSTOM_ALLOWED_TABLES)}"
                    )
                found_tables.add(table_name)
            except AutoDescParserError as e:
                return f"custom_campaign: cannot parse {json_file.name} for validation - {e}"

        # Check all required tables are present
        missing = self._CUSTOM_ALLOWED_TABLES - found_tables
        if missing:
            return (
                f"custom_campaign: missing required tables in turn_{turn}: "
                f"{sorted(missing)}"
            )

        return None

    def _validate_custom_columns(self, db) -> str | None:
        """
        Phase 2: Validate that required columns exist in imported tables.

        Returns:
            Error message string if validation fails, None if OK.
        """
        import sqlite3

        with db.connection() as conn:
            for table_name, required_cols in self._CUSTOM_REQUIRED_COLUMNS.items():
                try:
                    cursor = conn.execute(f"PRAGMA table_info({table_name})")
                    existing_cols = {row[1] for row in cursor.fetchall()}
                except sqlite3.Error:
                    return f"custom_campaign: table '{table_name}' not found in DB"

                missing_cols = required_cols - existing_cols
                if missing_cols:
                    return (
                        f"custom_campaign: table '{table_name}' missing required "
                        f"columns: {sorted(missing_cols)}"
                    )

        return None

    def _get_first_turn(self, campaign_id: str) -> int:
        """Retourne le premier tour trouvé pour une campagne."""
        turns = self.find_complete_turns(campaign_id)
        return min(turns) if turns else 1

    def purge_turn(self, campaign_id: str, turn: int) -> bool:
        """
        Supprime le dossier d'un tour après import réussi.

        Args:
            campaign_id: Identifiant de la campagne
            turn: Numéro du tour

        Returns:
            True si suppression réussie
        """
        turn_dir = self.exchange_dir / campaign_id / f"turn_{turn}"
        if not turn_dir.exists():
            return True

        try:
            shutil.rmtree(turn_dir)
            return True
        except OSError as e:
            self._log(f"Erreur suppression {turn_dir}: {e}")
            return False

    def move_to_errors(self, file_path: Path, campaign_id: str, error: str) -> None:
        """
        Déplace un fichier JSON malformé vers le dossier errors/.

        Args:
            file_path: Chemin du fichier problématique
            campaign_id: Identifiant de la campagne
            error: Message d'erreur
        """
        errors_dir = self.exchange_dir / campaign_id / "errors"
        errors_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        base_name = file_path.stem

        # Déplacer le fichier avec timestamp
        error_file = errors_dir / f"{base_name}_{timestamp}{file_path.suffix}"
        error_log_file = errors_dir / f"{base_name}_{timestamp}.log"

        try:
            shutil.move(str(file_path), str(error_file))
            with open(error_log_file, "w", encoding="utf-8") as f:
                f.write(f"Fichier: {file_path.name}\n")
                f.write(f"Date: {datetime.now().isoformat()}\n")
                f.write(f"Erreur: {error}\n")
        except OSError as e:
            self._log(f"Erreur déplacement vers errors/: {e}")

    def process_pending_turns(self) -> list[ImportResult]:
        """
        Traite tous les tours complets en attente.

        Returns:
            Liste des résultats d'import
        """
        results = []

        # Lire la campagne active
        active = self.read_active_campaign()
        if not active:
            return results

        # Détecter changement de campagne
        if self._active_campaign and self._active_campaign.campaign_id != active.campaign_id:
            self._log(f"Changement de campagne: {self._active_campaign.campaign_id} -> {active.campaign_id}")
            # Réinitialiser les tours traités pour la nouvelle campagne
            self._processed_turns = {
                (cid, t) for cid, t in self._processed_turns
                if cid != active.campaign_id
            }

        self._active_campaign = active

        # Trouver les tours complets
        complete_turns = self.find_complete_turns(active.campaign_id)

        for turn in complete_turns:
            key = (active.campaign_id, turn)

            # Sauter si déjà traité ou bloqué par validation
            if key in self._processed_turns or key in self._blocked_turns:
                continue

            self._log(f"[{datetime.now().strftime('%H:%M:%S')}] Import: {active.campaign_id}/turn_{turn}")

            result = self.import_turn(active.campaign_id, turn)
            results.append(result)

            if result.success:
                self._log(f"  -> OK: {result.tables_imported} tables, {result.rows_imported} lignes")
                self._processed_turns.add(key)

                if self.purge:
                    if self.purge_turn(active.campaign_id, turn):
                        self._log(f"  -> Dossier turn_{turn} supprimé")
                    else:
                        self._log(f"  -> Erreur suppression turn_{turn}")
            else:
                self._log(f"  -> ÉCHEC: {', '.join(result.errors)}")
                # In custom_campaign mode, block the turn to avoid retry spam
                if self.mode == "custom_campaign":
                    self._blocked_turns.add(key)

            self._emit_result(result)

        return results

    def start(self, blocking: bool = True) -> None:
        """
        Démarre la surveillance.

        Args:
            blocking: Si True, bloque le thread courant
        """
        self._running = True

        if blocking:
            self._watch_loop()
        else:
            thread = threading.Thread(target=self._watch_loop, daemon=True)
            thread.start()

    def stop(self) -> None:
        """Arrête la surveillance."""
        self._running = False

    def _watch_loop(self) -> None:
        """Boucle principale de surveillance."""
        self._open_log()
        try:
            while self._running:
                try:
                    self.process_pending_turns()
                    # Battles and injection responses disabled in custom_campaign
                    if self.mode != "custom_campaign":
                        self.process_pending_battles()
                        self.process_injection_responses()
                except Exception as e:
                    self._log(f"Erreur dans la boucle de surveillance: {e}")

                time.sleep(self.poll_interval)

                # Orphan protection: check if parent process is still alive
                if self._parent_handle is not None:
                    now = time.monotonic()
                    if now - self._last_parent_check >= self._PARENT_CHECK_INTERVAL:
                        self._last_parent_check = now
                        if not _is_parent_alive(self._parent_handle):
                            self._log("Parent process gone, shutting down.")
                            self._running = False
        finally:
            _close_handle(self._parent_handle)
            self._parent_handle = None
            self._close_log()

    # ========================================================================
    # Injection Response Handling
    # ========================================================================

    def on_injection_response(self, callback: Callable[[InjectionResponse], None]) -> None:
        """Enregistre un callback appelé quand une réponse injection est détectée."""
        self._injection_callbacks.append(callback)

    def _emit_injection_response(self, response: InjectionResponse) -> None:
        """Émet la réponse injection aux callbacks."""
        for callback in self._injection_callbacks:
            try:
                callback(response)
            except Exception as e:
                self._log(f"Erreur callback injection: {e}")

    def find_injection_responses(self) -> list[InjectionResponse]:
        """
        Trouve les fichiers de réponse injection (DONE_* et FAIL_*).

        Cherche dans:
        - camp_all/injection/ (global)
        - <campaign_id>/injection/ (ciblé, si campagne active)

        Returns:
            Liste des réponses injection détectées
        """
        responses = []
        response_pattern = re.compile(r"^(DONE|FAIL)_(.+)\.json$")

        # Dossiers à scanner
        dirs_to_scan: list[tuple[Path, bool, str | None]] = []

        # Global: camp_all/injection/
        global_injection_dir = self.exchange_dir / "camp_all" / "injection"
        if global_injection_dir.exists():
            dirs_to_scan.append((global_injection_dir, True, None))

        # Ciblé: <campaign_id>/injection/
        if self._active_campaign:
            campaign_injection_dir = (
                self.exchange_dir / self._active_campaign.campaign_id / "injection"
            )
            if campaign_injection_dir.exists():
                dirs_to_scan.append(
                    (campaign_injection_dir, False, self._active_campaign.campaign_id)
                )

        # Scanner chaque dossier
        for injection_dir, is_global, campaign_id in dirs_to_scan:
            for file_path in injection_dir.glob("*.json"):
                if file_path in self._processed_injections:
                    continue

                match = response_pattern.match(file_path.name)
                if not match:
                    continue

                status = match.group(1).lower()  # "done" ou "fail"
                injection_type = match.group(2)   # ex: "map_ownership"

                # Lire le contenu pour _response si présent
                response_data = None
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        response_data = data.get("_response")
                except (json.JSONDecodeError, IOError):
                    pass

                responses.append(InjectionResponse(
                    injection_type=injection_type,
                    status=status,
                    source_path=file_path,
                    is_global=is_global,
                    campaign_id=campaign_id,
                    response_data=response_data,
                ))

        return responses

    def process_injection_responses(self, archive: bool = True) -> list[InjectionResponse]:
        """
        Traite les réponses injection en attente.

        Args:
            archive: Si True, déplace les fichiers traités vers archive/

        Returns:
            Liste des réponses traitées
        """
        responses = self.find_injection_responses()

        for response in responses:
            location = "global" if response.is_global else response.campaign_id
            status_icon = "OK" if response.status == "done" else "FAIL"

            self._log(
                f"[{datetime.now().strftime('%H:%M:%S')}] "
                f"Injection {status_icon}: {response.injection_type} ({location})"
            )

            if response.response_data:
                if "errors" in response.response_data:
                    for error in response.response_data["errors"]:
                        self._log(f"  -> Erreur: {error}")
                if "status" in response.response_data:
                    self._log(f"  -> Status: {response.response_data['status']}")

            # Archiver ou supprimer
            if archive:
                self._archive_injection_response(response)
            else:
                self._delete_injection_response(response)

            self._processed_injections.add(response.source_path)
            self._emit_injection_response(response)

        return responses

    def _archive_injection_response(self, response: InjectionResponse) -> None:
        """Archive un fichier de réponse injection."""
        archive_dir = response.source_path.parent / "archive"
        archive_dir.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_name = f"{response.source_path.stem}_{timestamp}.json"
        archive_path = archive_dir / archive_name

        try:
            shutil.move(str(response.source_path), str(archive_path))
            if self.verbose:
                self._log(f"  -> Archivé: {archive_path.name}")
        except OSError as e:
            self._log(f"  -> Erreur archivage: {e}")

    def _delete_injection_response(self, response: InjectionResponse) -> None:
        """Supprime un fichier de réponse injection."""
        try:
            response.source_path.unlink()
            if self.verbose:
                self._log(f"  -> Supprimé: {response.source_path.name}")
        except OSError as e:
            self._log(f"  -> Erreur suppression: {e}")

    # ========================================================================
    # Battle Log Handling
    # ========================================================================

    def find_battle_files(self, campaign_id: str) -> list[Path]:
        """
        Trouve les fichiers JSON de bataille pour une campagne.

        Args:
            campaign_id: Identifiant de la campagne

        Returns:
            Liste des chemins vers les fichiers battle JSON
        """
        battles_dir = self.exchange_dir / campaign_id / "battles"
        if not battles_dir.exists():
            return []

        return sorted([
            f for f in battles_dir.glob("*.json")
            if f.is_file()
        ])

    def import_battles(self, campaign_id: str) -> BattleImportResult:
        """
        Importe tous les fichiers battle d'une campagne.

        Args:
            campaign_id: Identifiant de la campagne

        Returns:
            BattleImportResult avec détails de l'import
        """
        from tw3_pipeline.json_parser import parse_json_file, is_autodesc_json, AutoDescParserError
        from tw3_pipeline.database import BattlesDatabase, BattlesDatabaseError

        result = BattleImportResult(
            success=False,
            campaign_id=campaign_id,
        )

        battle_files = self.find_battle_files(campaign_id)
        if not battle_files:
            result.success = True  # Pas d'erreur, juste rien à importer
            return result

        # Créer/ouvrir la base battles
        try:
            db = BattlesDatabase(campaign_id)
            result.db_path = db.db_path
        except Exception as e:
            result.errors.append(f"Erreur création base battles: {e}")
            return result

        # Importer chaque fichier battle
        for battle_file in battle_files:
            try:
                if not is_autodesc_json(battle_file):
                    if self.verbose:
                        self._log(f"    - {battle_file.name}: ignoré (pas auto-descriptif)")
                    continue

                parsed = parse_json_file(battle_file)

                if not parsed.has_nested:
                    result.errors.append(f"{battle_file.name}: pas de _meta.nested")
                    continue

                counts = db.import_nested(parsed)

                if not counts:
                    # Bataille déjà importée (doublon)
                    result.skipped += 1
                    if self.verbose:
                        self._log(f"    - {battle_file.name}: doublon (ignoré)")
                else:
                    result.battles_imported += counts.get("battles", 0)
                    result.participants_imported += counts.get("battle_participants", 0)
                    if self.verbose:
                        self._log(f"    + {battle_file.name}: {counts}")

                # Supprimer le fichier après import réussi
                if self.purge:
                    try:
                        battle_file.unlink()
                    except OSError:
                        pass

            except AutoDescParserError as e:
                error_msg = f"{battle_file.name}: parsing error - {e}"
                result.errors.append(error_msg)
                self.move_to_errors(battle_file, campaign_id, str(e))

            except BattlesDatabaseError as e:
                error_msg = f"{battle_file.name}: import error - {e}"
                result.errors.append(error_msg)

        # Succès si au moins une bataille importée ou skippée, et pas d'erreurs
        result.success = (
            (result.battles_imported > 0 or result.skipped > 0 or len(battle_files) == 0)
            and len(result.errors) == 0
        )

        return result

    def process_pending_battles(self) -> list[BattleImportResult]:
        """
        Traite les batailles en attente pour la campagne active.

        Returns:
            Liste des résultats d'import
        """
        results = []

        # Utiliser la campagne active
        if not self._active_campaign:
            active = self.read_active_campaign()
            if not active:
                return results
            self._active_campaign = active

        campaign_id = self._active_campaign.campaign_id
        battle_files = self.find_battle_files(campaign_id)

        if not battle_files:
            return results

        self._log(f"[{datetime.now().strftime('%H:%M:%S')}] Import battles: {campaign_id} ({len(battle_files)} fichiers)")

        result = self.import_battles(campaign_id)
        results.append(result)

        if result.success:
            imported_info = f"{result.battles_imported} batailles, {result.participants_imported} participants"
            if result.skipped > 0:
                imported_info += f", {result.skipped} doublons ignorés"
            self._log(f"  -> OK: {imported_info}")
        else:
            self._log(f"  -> ÉCHEC: {', '.join(result.errors)}")

        return results
