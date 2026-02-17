"""
Point d'entree CLI du pipeline TW3.

Commandes disponibles:
- init: Initialise les repertoires et bases de donnees
- import-json: Importe les fichiers JSON du mod
- watch: Surveille les nouveaux fichiers JSON
- stats: Affiche les statistiques des bases
- query: Execute une requete SQL
- generate-injection: Genere un fichier d'injection pour le mod
- prepare-custom-campaign: Prepare une campagne custom depuis un snapshot
"""

import argparse
import os
import sys
from pathlib import Path

from . import config
from .mode import STANDARD, CUSTOM_CAMPAIGN, validate_mode, emit_conf_timod
from .json_parser import (
    parse_json_file,
    is_autodesc_json,
    AutoDescParserError,
)
from .database import TurnDatabase, TurnDatabaseError, StaticDatabase
from .exporter import InjectionExporter, InjectionExporterError
from .utils import CampaignWatcher


def cmd_init(args: argparse.Namespace) -> int:
    """Initialise les répertoires et bases de données."""
    print("Initialisation du pipeline TW3...")
    print(f"  Version: {config.PIPELINE_VERSION}")

    # Créer les répertoires locaux
    config.ensure_directories()
    print(f"\n  Répertoires locaux créés:")
    print(f"    - {config.DATA_DIR}")
    print(f"    - {config.STATIC_TSV_DIR}")
    print(f"    - Static DB: {config.STATIC_DB_DIR}")
    print(f"    - Dynamic DB: {config.DYNAMIC_DB_DIR}")
    print(f"    - Localisation DB: {config.LOCALISATION_DB_DIR}")

    # Vérifier le chemin d'échange
    print(f"\n  Chemin d'échange (config.master.ini):")
    print(f"    - Game root: {config.GAME_ROOT}")
    print(f"    - Exchange: {config.EXCHANGE_DIR}")
    if config.EXCHANGE_DIR.exists():
        print(f"    - Status: OK")
    else:
        print(f"    - Status: NON TROUVÉ (vérifiez config.master.ini)")

    # Initialiser la base statique
    static_db = StaticDatabase(config.STATIC_DB_PATH)
    print(f"\n  Base statique créée: {config.STATIC_DB_PATH.name}")

    # Note: les bases dynamiques sont créées à la demande (1 par tour)
    print(f"\n  Bases dynamiques: créées automatiquement par tour")
    print(f"    Convention: timod_<campaign>_turn_<n>.db")

    print("\nInitialisation terminée.")
    return 0


def cmd_import_json(args: argparse.Namespace) -> int:
    """Importe les fichiers JSON auto-descriptifs du mod."""
    # Déterminer le répertoire source
    if args.source:
        source_dir = Path(args.source)
    elif args.test:
        source_dir = config.MOD_OUTPUT_DIR
        print("Mode test: utilisation des fichiers sample")
    else:
        source_dir = config.EXCHANGE_DIR

    print(f"Import des fichiers JSON depuis {source_dir}...")

    if not source_dir.exists():
        print(f"  Répertoire non trouvé: {source_dir}")
        return 1

    # Collecter tous les fichiers JSON (racine + sous-dossiers)
    json_files = list(source_dir.glob("*.json"))
    for subdir in ["factions", "battles", "modtobdd"]:
        subdir_path = source_dir / subdir
        if subdir_path.exists():
            json_files.extend(subdir_path.glob("*.json"))

    if not json_files:
        print("  Aucun fichier JSON trouvé.")
        return 1

    print(f"  {len(json_files)} fichiers JSON trouvés.")

    # Filtrer les fichiers auto-descriptifs valides
    autodesc_files = [f for f in json_files if is_autodesc_json(f)]
    if not autodesc_files:
        print("  Aucun fichier JSON auto-descriptif trouvé.")
        print("  (Les fichiers doivent contenir _meta, _context et data)")
        return 1

    print(f"  {len(autodesc_files)} fichiers auto-descriptifs.")

    # Parser tous les fichiers et grouper par (campaign_type, turn)
    parsed_files = []
    errors = []

    for json_file in autodesc_files:
        try:
            parsed = parse_json_file(json_file)
            parsed_files.append(parsed)
        except AutoDescParserError as e:
            errors.append((json_file.name, str(e)))

    if errors:
        print(f"\n  Erreurs de parsing ({len(errors)}):")
        for filename, error in errors:
            print(f"    - {filename}: {error}")

    if not parsed_files:
        print("  Aucun fichier valide à importer.")
        return 1

    # Grouper par (campaign_type, turn)
    from collections import defaultdict
    groups = defaultdict(list)
    for parsed in parsed_files:
        key = (parsed.context.campaign_type, parsed.context.turn)
        groups[key].append(parsed)

    print(f"  {len(groups)} base(s) à créer/mettre à jour.")

    # Importer chaque groupe dans sa base
    total_metadata = 0
    total_tables = 0
    total_rows = 0

    for (campaign_type, turn), files in sorted(groups.items()):
        print(f"\n  [{campaign_type} - Tour {turn}]")

        db = TurnDatabase(campaign_type, turn)
        print(f"    Base: {db.db_path.name}")

        has_error = False
        for parsed in files:
            try:
                if parsed.is_metadata_file:
                    count = db.import_metadata(parsed)
                    print(f"    + _metadata: {count} clés ({parsed.source_file.name})")
                    total_metadata += count
                else:
                    count = db.import_table(parsed)
                    print(f"    + {parsed.meta.table}: {count} lignes ({parsed.source_file.name})")
                    total_tables += 1
                    total_rows += count
            except TurnDatabaseError as e:
                print(f"    ! Erreur {parsed.source_file.name}: {e}")
                has_error = True

        # Finaliser la base (renommage atomique .tmp → .db)
        if not has_error:
            try:
                db.finalize()
            except TurnDatabaseError as e:
                print(f"    ! Erreur finalisation: {e}")

    print(f"\nImport terminé:")
    print(f"  - Bases créées/mises à jour: {len(groups)}")
    print(f"  - Métadonnées: {total_metadata} clés")
    print(f"  - Tables: {total_tables}")
    print(f"  - Lignes: {total_rows}")

    return 0


def cmd_watch(args: argparse.Namespace) -> int:
    """
    Surveille les tours complets et importe les JSON auto-descriptifs.

    Mode multi-campagne avec détection du marqueur _complete.
    """
    # Validate mode
    mode = validate_mode(args.mode)

    # Déterminer le répertoire d'échange
    exchange_dir = config.EXCHANGE_DIR

    # Options
    purge = not args.no_purge
    interval = args.interval
    verbose = args.verbose
    forced_campaign = args.campaign
    log_file = Path(args.log_file) if args.log_file else None

    print("=" * 60)
    print("TW3 Pipeline - Watcher Multi-Campagne")
    print("=" * 60)
    print(f"  Mode: {mode}")
    print(f"  Répertoire: {exchange_dir}")
    print(f"  Purge après import: {'Non' if args.no_purge else 'Oui'}")
    print(f"  Intervalle polling: {interval}s")
    if forced_campaign:
        print(f"  Campagne forcée: {forced_campaign}")
    if log_file:
        print(f"  Fichier log: {log_file}")
    print("=" * 60)
    print("Appuyez sur Ctrl+C pour arrêter.\n")

    if not exchange_dir.exists():
        print(f"  Répertoire non trouvé: {exchange_dir}")
        print(f"  Vérifiez config.master.ini [paths] game_root")
        return 1

    # Emit mode switch file for Mod_lua
    conf_path = emit_conf_timod(exchange_dir, mode, game_compat=config.GAME_COMPAT)
    print(f"  conf_timod.json: {conf_path}")

    # Orphan protection: open handle to parent process
    from .utils.file_watcher import _open_parent_handle
    parent_handle = _open_parent_handle()
    if parent_handle:
        print(f"  Orphan protection: active (parent PID: {os.getppid()})")
    else:
        print(f"  Orphan protection: disabled")

    # Créer le watcher
    watcher = CampaignWatcher(
        exchange_dir=exchange_dir,
        purge=purge,
        poll_interval=interval,
        verbose=verbose,
        log_file=log_file,
        mode=mode,
        parent_handle=parent_handle,
    )

    # Si campagne forcée, injecter dans le watcher
    if forced_campaign:
        from .utils.file_watcher import ActiveCampaign
        watcher._active_campaign = ActiveCampaign(
            campaign_id=forced_campaign,
            campaign_type="forced",  # Non utilisé
            started_at="",
        )
        print(f"Mode campagne forcée: {forced_campaign}")

        # Vérifier que le dossier existe
        campaign_dir = exchange_dir / forced_campaign
        if not campaign_dir.exists():
            print(f"  Dossier campagne non trouvé: {campaign_dir}")
            print(f"  Campagnes disponibles:")
            for d in exchange_dir.iterdir():
                if d.is_dir() and d.name.startswith("camp_"):
                    print(f"    - {d.name}")
            return 1
    else:
        # Vérifier active_campaign.json
        active_path = exchange_dir / "active_campaign.json"
        if not active_path.exists():
            print(f"  Fichier non trouvé: active_campaign.json")
            print(f"  En attente de la première session de jeu...")

    try:
        watcher.start(blocking=True)
    except KeyboardInterrupt:
        print("\nSurveillance arrêtée.")
        watcher.stop()

    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    """Affiche les statistiques des bases."""
    print("Statistiques du pipeline TW3\n")

    # Base statique
    static_db_path = config.get_static_db_path()
    if static_db_path.exists():
        static_db = StaticDatabase(static_db_path)
        stats = static_db.get_database_stats()
        print(f"Base statique ({static_db_path.name}):")
        print(f"  Tables: {stats['table_count']}")
        print(f"  Lignes totales: {stats['total_rows']}")
        if args.verbose and stats["tables"]:
            for table, count in sorted(stats["tables"].items()):
                print(f"    - {table}: {count}")
    else:
        print("Base statique: non initialisée")

    print()

    # Bases dynamiques (par tour)
    # TODO: Implémenter listing des bases par campagne/tour (Priorité 1)
    turn_dbs = list(config.DYNAMIC_DB_DIR.glob("timod_*_turn_*.db"))
    if turn_dbs:
        print(f"Bases dynamiques: {len(turn_dbs)} fichier(s)")
        for db_path in sorted(turn_dbs):
            print(f"  - {db_path.name}")
    else:
        print("Bases dynamiques: aucune")

    return 0


def cmd_query(args: argparse.Namespace) -> int:
    """Exécute une requête SQL."""
    db_type = args.db
    sql = args.sql

    if db_type == "static":
        static_db_path = config.get_static_db_path()
        if not static_db_path.exists():
            print("Base statique non initialisée. Exécutez 'import-static' d'abord.")
            return 1
        db = StaticDatabase(static_db_path)
    else:
        # TODO: Implémenter --campaign et --turn pour bases dynamiques (Priorité 1)
        print("Query sur base dynamique: utilisez --db static pour l'instant.")
        print("Support --campaign et --turn à venir (Priorité 1).")
        return 1

    try:
        results = db.query(sql)
        if not results:
            print("Aucun résultat.")
            return 0

        # Afficher les en-têtes
        headers = list(results[0].keys())
        print(" | ".join(headers))
        print("-" * (len(" | ".join(headers))))

        # Afficher les lignes
        for row in results[: args.limit]:
            values = [str(row.get(h, ""))[:50] for h in headers]
            print(" | ".join(values))

        if len(results) > args.limit:
            print(f"\n... et {len(results) - args.limit} lignes supplémentaires")

    except Exception as e:
        print(f"Erreur SQL: {e}")
        return 1

    return 0


def cmd_generate_injection(args: argparse.Namespace) -> int:
    """Génère un fichier d'injection pour le mod."""
    # Determine database path
    if args.db:
        db_path = Path(args.db)
    elif args.campaign and args.turn is not None:
        db_path = config.get_turn_db_path(args.campaign, args.turn)
    else:
        print("Erreur: Spécifiez --db OU (--campaign et --turn)")
        return 1

    # Determine output directory (global by default for map_ownership)
    if args.output:
        output_dir = Path(args.output)
    elif args.target_campaign:
        output_dir = config.get_injection_dir(args.target_campaign)
    else:
        # Global injection (default for map_ownership)
        output_dir = config.get_injection_dir(None)

    injection_type = args.type

    print(f"Génération injection: {injection_type}")
    print(f"  Source: {db_path}")
    print(f"  Destination: {output_dir}")

    if not db_path.exists():
        print(f"\n  Base non trouvée: {db_path}")
        return 1

    try:
        exporter = InjectionExporter(db_path)

        if injection_type == "map_ownership":
            output_path = exporter.export_map_ownership(output_dir)
        else:
            print(f"\n  Type non supporté: {injection_type}")
            print(f"  Types disponibles: map_ownership")
            return 1

        print(f"\n  Généré: {output_path}")
        print(f"  OK - En attente de traitement par le mod")
        return 0

    except InjectionExporterError as e:
        print(f"\n  Erreur: {e}")
        return 1


def cmd_prepare_custom_campaign(args: argparse.Namespace) -> int:
    """Prepare a custom campaign from a downloaded snapshot and config file."""
    import json
    import shutil

    # This command is inherently custom_campaign mode
    mode = CUSTOM_CAMPAIGN

    db_path = Path(args.db)
    config_path = Path(args.config)

    # Determine output directory
    if args.output:
        output_dir = Path(args.output)
    else:
        output_dir = config.get_injection_dir(None)  # Default: camp_all/injection/

    # Validate database file
    if not db_path.exists():
        print(f"Error: Database file not found: {db_path}", file=sys.stderr)
        return 1

    # Validate config file
    if not config_path.exists():
        print(f"Error: Config file not found: {config_path}", file=sys.stderr)
        return 1

    # Validate config file is valid JSON (MVP: content ignored)
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            json.load(f)
    except json.JSONDecodeError as e:
        print(f"Error: Invalid config file: {config_path} ({e})", file=sys.stderr)
        return 1

    # Emit mode switch file for Mod_lua
    conf_path = emit_conf_timod(config.EXCHANGE_DIR, mode, game_compat=config.GAME_COMPAT)
    print(f"  conf_timod.json: {conf_path}")

    # Generate injection files
    try:
        exporter = InjectionExporter(db_path)

        # Export region_ownership as map_ownership.json
        map_path = exporter.export_map_ownership(output_dir)
        print(f"  + {map_path.name}")

        # Export factions as factions.json
        factions_path = exporter.export_factions(output_dir)
        print(f"  + {factions_path.name}")

        # Copy config file to output directory for mod consumption
        output_dir.mkdir(parents=True, exist_ok=True)
        config_output_path = output_dir / "next_custom_start_config.json"
        shutil.copy(config_path, config_output_path)
        print(f"  + {config_output_path.name}")

        print("Custom campaign prepared successfully.")
        print(f"Output: {output_dir}")
        return 0

    except InjectionExporterError as e:
        print(f"Error: Failed to generate injection files: {e}", file=sys.stderr)
        return 1


def main():
    """Point d'entrée principal."""
    parser = argparse.ArgumentParser(
        description="Pipeline TW3 - Extraction et exploitation des données Total War: Warhammer III",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="command", help="Commandes disponibles")

    # init
    parser_init = subparsers.add_parser("init", help="Initialise le pipeline")

    # import-json
    parser_json = subparsers.add_parser(
        "import-json", help="Importe les fichiers JSON auto-descriptifs du mod"
    )
    parser_json.add_argument(
        "--source", "-s", help="Répertoire source des fichiers JSON"
    )
    parser_json.add_argument(
        "--test", "-t", action="store_true",
        help="Mode test: utilise les fichiers sample de mod_lua/output/"
    )

    # watch
    parser_watch = subparsers.add_parser(
        "watch", help="Surveille les tours complets (multi-campagne avec _complete)"
    )
    parser_watch.add_argument(
        "--campaign", "-c",
        help="Force une campagne spécifique (ignore active_campaign.json)"
    )
    parser_watch.add_argument(
        "--no-purge", action="store_true",
        help="Mode debug: ne supprime pas les dossiers tour après import"
    )
    parser_watch.add_argument(
        "--interval", "-i", type=float, default=config.WATCHER_POLL_INTERVAL,
        help=f"Intervalle de polling en secondes (défaut: {config.WATCHER_POLL_INTERVAL})"
    )
    parser_watch.add_argument(
        "--verbose", "-v", action="store_true",
        help="Affiche les détails de chaque fichier importé"
    )
    parser_watch.add_argument(
        "--log-file", "-l",
        help="Ecrit la sortie dans le fichier spécifié (en plus de stdout)"
    )
    parser_watch.add_argument(
        "--mode", "-m",
        choices=[STANDARD, CUSTOM_CAMPAIGN],
        default=STANDARD,
        help=f"Pipeline execution mode (default: {STANDARD})"
    )

    # stats
    parser_stats = subparsers.add_parser(
        "stats", help="Affiche les statistiques"
    )
    parser_stats.add_argument(
        "--verbose", "-v", action="store_true", help="Affiche les détails par table"
    )

    # query
    parser_query = subparsers.add_parser("query", help="Exécute une requête SQL")
    parser_query.add_argument(
        "--db",
        choices=["static", "dynamic"],
        default="dynamic",
        help="Base de données cible",
    )
    parser_query.add_argument("sql", help="Requête SQL à exécuter")
    parser_query.add_argument(
        "--limit", "-l", type=int, default=20, help="Nombre max de résultats"
    )

    # generate-injection
    parser_gen_inj = subparsers.add_parser(
        "generate-injection", help="Génère un fichier d'injection pour le mod"
    )
    parser_gen_inj.add_argument(
        "--campaign", "-c", help="ID de campagne source (ex: camp_20260119_130628)"
    )
    parser_gen_inj.add_argument(
        "--turn", "-t", type=int, help="Numéro du tour source"
    )
    parser_gen_inj.add_argument(
        "--db", "-d", help="Chemin direct vers la base de données source"
    )
    parser_gen_inj.add_argument(
        "--type", default="map_ownership",
        choices=["map_ownership"],
        help="Type d'injection (défaut: map_ownership)"
    )
    parser_gen_inj.add_argument(
        "--target-campaign",
        help="ID campagne cible pour injection ciblée (défaut: global camp_all)"
    )
    parser_gen_inj.add_argument(
        "--output", "-o", help="Répertoire de sortie (override)"
    )

    # prepare-custom-campaign
    parser_prep_custom = subparsers.add_parser(
        "prepare-custom-campaign",
        help="Prepare a custom campaign from a downloaded snapshot"
    )
    parser_prep_custom.add_argument(
        "--db", "-d", required=True,
        help="Path to source .db file (e.g., next_custom_campaign.db)"
    )
    parser_prep_custom.add_argument(
        "--config", "-c", required=True,
        help="Path to JSON configuration file"
    )
    parser_prep_custom.add_argument(
        "--output", "-o",
        help="Output directory (default: timod/exchange/camp_all/injection/)"
    )

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return 0

    commands = {
        "init": cmd_init,
        "import-json": cmd_import_json,
        "watch": cmd_watch,
        "stats": cmd_stats,
        "query": cmd_query,
        "generate-injection": cmd_generate_injection,
        "prepare-custom-campaign": cmd_prepare_custom_campaign,
    }

    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
