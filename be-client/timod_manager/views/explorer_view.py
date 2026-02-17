"""Data Explorer view for cross-database queries (DEV mode only).

Proof of concept: Display player faction info with localized strings.
"""

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from ..i18n import t
from ..services.db_reader import DatabaseReader
from ..services.localisation import LocalisationService


class ExplorerView(ttk.Frame):
    """DEV-only data exploration view.

    Demonstrates cross-database queries:
    - Dynamic DB: Player faction, armies
    - Static DB: Region → Province mapping
    - Localisation DB: Display strings
    """

    def __init__(self, parent, config, mode: str):
        """Initialize explorer view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (should be DEV).
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode

        # Initialize services
        self._init_services()
        self._create_widgets()

    def _init_services(self) -> None:
        """Initialize database and localisation services."""
        self.db_reader = DatabaseReader(
            static_dir=self.config.static_database_dir,
            dynamic_dir=self.config.database_dir,
            loc_dir=self.config.static_database_dir,
        )

        # Get language from master config
        language = self.config.get_master("localisation", "language", "french")
        self.loc_service = LocalisationService(self.db_reader, language)

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Title
        title = ttk.Label(
            self,
            text=t("explorer.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 20))

        # Campaign selector section
        selector_frame = ttk.LabelFrame(self, text=t("explorer.selection_frame"))
        selector_frame.pack(fill=X, pady=(0, 15), padx=5)

        selector_inner = ttk.Frame(selector_frame, padding=10)
        selector_inner.pack(fill=X)

        # Campaign dropdown
        camp_row = ttk.Frame(selector_inner)
        camp_row.pack(fill=X, pady=3)
        ttk.Label(camp_row, text=t("explorer.campaign_label"), width=12).pack(side=LEFT)

        self.campaign_var = ttk.StringVar()
        self.campaign_combo = ttk.Combobox(
            camp_row,
            textvariable=self.campaign_var,
            state="readonly",
            width=40,
        )
        self.campaign_combo.pack(side=LEFT, padx=(0, 10))
        self.campaign_combo.bind("<<ComboboxSelected>>", self._on_campaign_selected)

        # Turn dropdown
        turn_row = ttk.Frame(selector_inner)
        turn_row.pack(fill=X, pady=3)
        ttk.Label(turn_row, text=t("explorer.turn_label"), width=12).pack(side=LEFT)

        self.turn_var = ttk.StringVar()
        self.turn_combo = ttk.Combobox(
            turn_row,
            textvariable=self.turn_var,
            state="readonly",
            width=10,
        )
        self.turn_combo.pack(side=LEFT, padx=(0, 10))

        # Load button
        self.load_btn = ttk.Button(
            turn_row,
            text=t("explorer.load_data"),
            command=self._on_load,
            bootstyle=PRIMARY,
        )
        self.load_btn.pack(side=LEFT)

        # Results section
        results_frame = ttk.LabelFrame(self, text=t("explorer.results_frame"))
        results_frame.pack(fill=BOTH, expand=True, pady=(0, 15), padx=5)

        results_inner = ttk.Frame(results_frame, padding=10)
        results_inner.pack(fill=BOTH, expand=True)

        # Results display (key-value pairs)
        self.results_tree = ttk.Treeview(
            results_inner,
            columns=("field", "value"),
            show="headings",
            height=10,
        )
        self.results_tree.heading("field", text=t("explorer.field_heading"))
        self.results_tree.heading("value", text=t("explorer.value_heading"))
        self.results_tree.column("field", width=200)
        self.results_tree.column("value", width=400)
        self.results_tree.pack(fill=BOTH, expand=True)

        # Debug info section
        debug_frame = ttk.LabelFrame(self, text=t("explorer.debug_frame"))
        debug_frame.pack(fill=X, pady=(0, 10), padx=5)

        debug_inner = ttk.Frame(debug_frame, padding=10)
        debug_inner.pack(fill=X)

        # Show paths and status
        loc_status = self.loc_service.get_status()
        static_db = self.db_reader.find_static_db()

        # Get directory info
        static_dir = self.db_reader.static_dir
        loc_dir = self.db_reader.loc_dir
        dynamic_dir = self.db_reader.dynamic_dir

        static_dir_exists = static_dir.exists() if static_dir else False
        loc_dir_exists = loc_dir.exists() if loc_dir else False
        dynamic_dir_exists = dynamic_dir.exists() if dynamic_dir else False

        # List actual .db files in static_dir (to see naming patterns)
        db_files = []
        if static_dir and static_dir_exists:
            db_files = [f.name for f in static_dir.glob("*.db")][:10]  # Limit to 10

        debug_text = (
            f"Config Paths:\n"
            f"  static_dir: {static_dir} (exists: {static_dir_exists})\n"
            f"  loc_dir: {loc_dir} (exists: {loc_dir_exists})\n"
            f"  dynamic_dir: {dynamic_dir} (exists: {dynamic_dir_exists})\n"
            f"\nDatabase Files Found:\n"
            f"  Static DB: {static_db}\n"
            f"  Loc DB: {loc_status['loc_db_path']} (exists: {loc_status['loc_db_exists']})\n"
            f"\nLocalisation:\n"
            f"  Language: {loc_status['language']}\n"
            f"\nActual .db files in directory:\n"
            f"  {chr(10).join(db_files) if db_files else '(none found)'}"
        )

        # Use Text widget for selectable text
        self.debug_text = ttk.Text(
            debug_inner,
            font=("Consolas", 9),
            height=12,
            width=80,
            wrap="none",
        )
        self.debug_text.insert("1.0", debug_text)
        self.debug_text.configure(state="disabled")  # Read-only but selectable
        self.debug_text.pack(anchor=W, fill=X)

        # Status bar
        self.status_label = ttk.Label(
            self,
            text=t("explorer.status_select"),
            bootstyle=SECONDARY,
        )
        self.status_label.pack(anchor=W, pady=(10, 0))

        # Load campaign list
        self._refresh_campaigns()

    def _refresh_campaigns(self) -> None:
        """Refresh the campaign list."""
        campaigns = self.db_reader.list_campaigns()

        if not campaigns:
            self.campaign_combo["values"] = [t("explorer.no_campaigns")]
            self.campaign_combo.set(t("explorer.no_campaigns"))
            self.load_btn.configure(state=DISABLED)
            return

        self._campaigns = {c["id"]: c for c in campaigns}
        self.campaign_combo["values"] = list(self._campaigns.keys())

        # Select first (most recent) campaign
        first_id = campaigns[0]["id"]
        self.campaign_combo.set(first_id)
        self._on_campaign_selected(None)

    def _on_campaign_selected(self, event) -> None:
        """Handle campaign selection change."""
        camp_id = self.campaign_var.get()
        if camp_id not in self._campaigns:
            return

        camp = self._campaigns[camp_id]
        turns = [str(t) for t in camp["turns"]]

        self.turn_combo["values"] = turns
        # Select latest turn
        if turns:
            self.turn_combo.set(turns[-1])

    def _on_load(self) -> None:
        """Load and display player faction data."""
        camp_id = self.campaign_var.get()
        turn_str = self.turn_var.get()

        if not camp_id or not turn_str:
            self._set_status(t("explorer.select_warning"), WARNING)
            return

        try:
            turn_num = int(turn_str)
        except ValueError:
            self._set_status(t("explorer.invalid_turn"), DANGER)
            return

        # Clear previous results
        self.results_tree.delete(*self.results_tree.get_children())

        # Find turn database
        turn_db = self._find_turn_db(camp_id, turn_num)
        if not turn_db:
            self._set_status(t("explorer.db_not_found", turn=turn_num), DANGER)
            return

        # Load player faction info
        self._load_player_faction_info(turn_db)

    def _find_turn_db(self, campaign_id: str, turn: int):
        """Find the database file for a specific turn.

        Args:
            campaign_id: Campaign ID.
            turn: Turn number.

        Returns:
            Path to database or None.
        """
        if not self.config.database_dir:
            return None

        expected_name = f"timod_{campaign_id}_turn_{turn}.db"
        db_path = self.config.database_dir / expected_name

        return db_path if db_path.exists() else None

    def _load_player_faction_info(self, turn_db) -> None:
        """Load and display player faction information.

        Args:
            turn_db: Path to turn database.
        """
        # Get player faction
        faction = self.db_reader.get_player_faction(turn_db)
        if not faction:
            self._set_status(t("explorer.no_faction"), WARNING)
            return

        faction_key = faction["faction_key"]
        capital_key = faction.get("capital_region_key", "")

        # Get army count (excluding garrisons)
        army_count = self.db_reader.get_army_count_excluding_garrisons(
            turn_db, faction_key
        )

        # Get province from static DB
        static_db = self.db_reader.find_static_db()
        province_key = None
        if static_db and capital_key:
            province_key = self.db_reader.get_province_for_region(
                static_db, capital_key
            )

        # Resolve localized names
        faction_name = self.loc_service.get_faction_name(faction_key)
        capital_name = self.loc_service.get_region_name(capital_key) if capital_key else "-"
        province_name = self.loc_service.get_province_name(province_key) if province_key else "-"

        # Display results
        results = [
            ("Faction Key", faction_key),
            ("Faction Name", faction_name),
            ("Capital Region Key", capital_key or "-"),
            ("Capital Region Name", capital_name),
            ("Province Key", province_key or "-"),
            ("Province Name", province_name),
            ("Army Count (excl. garrisons)", str(army_count)),
            ("Treasury", str(faction.get("treasury", "-"))),
            ("Income", str(faction.get("income", "-"))),
            ("Region Count", str(faction.get("region_count", "-"))),
        ]

        for field, value in results:
            self.results_tree.insert("", END, values=(field, value))

        self._set_status(t("explorer.loaded_data", name=faction_name), SUCCESS)

    def _set_status(self, message: str, style: str = SECONDARY) -> None:
        """Update status label.

        Args:
            message: Status message.
            style: ttkbootstrap style name.
        """
        self.status_label.configure(text=message, bootstyle=style)
