"""DEPRECATED — replaced by whatif_view.py (2026-02-15).

Custom Campaign view for starting a new custom campaign from a share code.
No longer imported or referenced. Kept for reference only.
"""

import webbrowser

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from ..constants import MODE_DEV
from ..i18n import t
from ..services.custom_campaign_manager import (
    CustomCampaignManager,
    CustomCampaignState,
    CustomCampaignStatus,
    CustomCampaignConfig,
)


class CustomCampaignView(ttk.Frame):
    """Custom Campaign view for downloading and initializing custom campaigns.

    Provides a guided flow: enter code → validate → download → configure → initialize.
    """

    # Text-based spinner animation frames
    _SPINNER_FRAMES = [".", "..", "..."]

    def __init__(
        self,
        parent,
        config,
        mode: str,
        custom_campaign_manager: CustomCampaignManager,
    ):
        """Initialize custom campaign view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (MODE_DEV or MODE_RELEASE).
            custom_campaign_manager: Custom campaign manager instance.
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode
        self.manager = custom_campaign_manager

        # Spinner state
        self._spinner_job: str | None = None
        self._spinner_index: int = 0

        self._create_widgets()
        self._update_view()

        # Subscribe to manager updates
        self.manager.add_callback(self._on_status_change)

    def _get_web_base_url(self) -> str:
        """Get web frontend base URL based on mode."""
        return self.config.web_base_url()

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Header section
        self._create_header()

        # Code input section
        self._create_code_section()

        # Campaign preview section (hidden until validated)
        self._create_preview_section()

        # Configuration section (hidden until downloaded)
        self._create_config_section()

        # Primary action section
        self._create_action_section()

        # Success message section (hidden until done)
        self._create_success_section()

    def _create_header(self) -> None:
        """Create header section."""
        title = ttk.Label(
            self,
            text=t("custom.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 6))

        subtitle = ttk.Label(
            self,
            text=t("custom.subtitle"),
            font=("Helvetica", 11),
        )
        subtitle.pack(anchor=W, pady=(0, 12))

        # Button to web explorer
        explorer_frame = ttk.Frame(self)
        explorer_frame.pack(anchor=W, pady=(0, 20))

        ttk.Label(
            explorer_frame,
            text=t("custom.discover_label"),
            font=("Helvetica", 11),
        ).pack(side=LEFT, padx=(0, 10))

        ttk.Button(
            explorer_frame,
            text=t("custom.browse_btn"),
            command=self._open_web_explorer,
            bootstyle=INFO,
        ).pack(side=LEFT)

    def _create_code_section(self) -> None:
        """Create code input section."""
        code_frame = ttk.LabelFrame(self, text=t("custom.code_frame"))
        code_frame.pack(fill=X, pady=(0, 15), padx=5)
        code_frame.visible = False

        inner = ttk.Frame(code_frame, padding=15)
        inner.pack(fill=X)

        # Code row
        code_row = ttk.Frame(inner)
        code_row.pack(fill=X)

        # Paste button
        self._paste_btn = ttk.Button(
            code_row,
            text=t("custom.paste_code"),
            command=self._on_paste_code,
            bootstyle=PRIMARY,
            width=12,
        )
        self._paste_btn.pack(side=LEFT, padx=(0, 10))

        # Code entry
        ttk.Label(code_row, text=t("custom.or_enter_code")).pack(side=LEFT, padx=(0, 5))

        self._code_var = ttk.StringVar()
        self._code_entry = ttk.Entry(
            code_row,
            textvariable=self._code_var,
            width=20,
            font=("Consolas", 11),
        )
        self._code_entry.pack(side=LEFT, padx=(0, 10))
        self._code_entry.bind("<Return>", lambda e: self._on_validate_code())

        # Validate button
        self._validate_btn = ttk.Button(
            code_row,
            text=t("custom.load_btn"),
            command=self._on_validate_code,
            bootstyle=SUCCESS,
            width=10,
        )
        self._validate_btn.pack(side=LEFT, padx=(0, 10))

        # Random button (disabled)
        self._random_btn = ttk.Button(
            code_row,
            text=t("custom.random_btn"),
            command=self._on_random_code,
            bootstyle=SECONDARY,
            width=10,
            state=DISABLED,
        )
        self._random_btn.pack(side=LEFT)

        # Status/error message
        self._code_status = ttk.Label(
            inner,
            text="",
            wraplength=500,
        )
        self._code_status.pack(anchor=W, pady=(10, 0))

    def _create_preview_section(self) -> None:
        """Create campaign preview section."""
        self._preview_frame = ttk.LabelFrame(self, text=t("custom.preview_frame"))

        inner = ttk.Frame(self._preview_frame, padding=15)
        inner.pack(fill=X)

        # Campaign name
        name_row = ttk.Frame(inner)
        name_row.pack(fill=X, pady=3)
        ttk.Label(name_row, text=t("custom.name_label"), width=12).pack(side=LEFT)
        self._preview_name = ttk.Label(name_row, text="-", font=("Helvetica", 11, "bold"))
        self._preview_name.pack(side=LEFT)

        # Author
        author_row = ttk.Frame(inner)
        author_row.pack(fill=X, pady=3)
        ttk.Label(author_row, text=t("custom.author_label"), width=12).pack(side=LEFT)
        self._preview_author = ttk.Label(author_row, text="-")
        self._preview_author.pack(side=LEFT)

        # Turn count
        turn_row = ttk.Frame(inner)
        turn_row.pack(fill=X, pady=3)
        ttk.Label(turn_row, text=t("custom.turn_label"), width=12).pack(side=LEFT)
        self._preview_turn = ttk.Label(turn_row, text="-")
        self._preview_turn.pack(side=LEFT)

        # Download status
        self._download_status = ttk.Label(
            inner,
            text="",
            bootstyle=INFO,
        )
        self._download_status.pack(anchor=W, pady=(10, 0))

    def _create_config_section(self) -> None:
        """Create configuration parameters section."""
        self._config_frame = ttk.LabelFrame(self, text=t("custom.config_frame"))

        inner = ttk.Frame(self._config_frame, padding=15)
        inner.pack(fill=X)

        # Starting money bonus
        money_row = ttk.Frame(inner)
        money_row.pack(fill=X, pady=3)
        ttk.Label(money_row, text=t("custom.starting_money"), width=22).pack(side=LEFT)
        self._money_var = ttk.IntVar(value=10000)
        self._money_spin = ttk.Spinbox(
            money_row,
            from_=0,
            to=1000000,
            increment=1000,
            textvariable=self._money_var,
            width=10,
        )
        self._money_spin.pack(side=LEFT)

        # Player position
        pos_row = ttk.Frame(inner)
        pos_row.pack(fill=X, pady=3)
        ttk.Label(pos_row, text=t("custom.player_position"), width=22).pack(side=LEFT)
        self._position_var = ttk.StringVar(value="custom")
        self._position_combo = ttk.Combobox(
            pos_row,
            textvariable=self._position_var,
            values=["custom", "classic"],
            state="readonly",
            width=12,
        )
        self._position_combo.pack(side=LEFT)

        # Keep building levels
        building_row = ttk.Frame(inner)
        building_row.pack(fill=X, pady=3)
        self._keep_buildings_var = ttk.BooleanVar(value=True)
        self._keep_buildings_check = ttk.Checkbutton(
            building_row,
            text=t("custom.keep_buildings"),
            variable=self._keep_buildings_var,
            command=self._on_keep_buildings_changed,
            bootstyle="round-toggle",
        )
        self._keep_buildings_check.pack(side=LEFT)

        # Building level options (shown when keep_buildings is False)
        self._building_levels_frame = ttk.Frame(inner)

        level_inner = ttk.Frame(self._building_levels_frame)
        level_inner.pack(fill=X, padx=(22, 0))

        # Minor city level
        minor_row = ttk.Frame(level_inner)
        minor_row.pack(fill=X, pady=2)
        ttk.Label(minor_row, text=t("custom.minor_city_level"), width=20).pack(side=LEFT)
        self._minor_level_var = ttk.IntVar(value=1)
        ttk.Spinbox(
            minor_row,
            from_=1,
            to=3,
            textvariable=self._minor_level_var,
            width=5,
        ).pack(side=LEFT)

        # Major city level
        major_row = ttk.Frame(level_inner)
        major_row.pack(fill=X, pady=2)
        ttk.Label(major_row, text=t("custom.major_city_level"), width=20).pack(side=LEFT)
        self._major_level_var = ttk.IntVar(value=2)
        ttk.Spinbox(
            major_row,
            from_=1,
            to=5,
            textvariable=self._major_level_var,
            width=5,
        ).pack(side=LEFT)

        # Capital level
        capital_row = ttk.Frame(level_inner)
        capital_row.pack(fill=X, pady=2)
        ttk.Label(capital_row, text=t("custom.capital_level"), width=20).pack(side=LEFT)
        self._capital_level_var = ttk.IntVar(value=3)
        ttk.Spinbox(
            capital_row,
            from_=1,
            to=5,
            textvariable=self._capital_level_var,
            width=5,
        ).pack(side=LEFT)

        # Dead factions
        factions_row = ttk.Frame(inner)
        factions_row.pack(fill=X, pady=3)
        ttk.Label(factions_row, text=t("custom.dead_factions"), width=22).pack(side=LEFT)
        self._dead_factions_var = ttk.StringVar(value="stay_dead")
        self._factions_combo = ttk.Combobox(
            factions_row,
            textvariable=self._dead_factions_var,
            values=["stay_dead", "respawn"],
            state="readonly",
            width=12,
        )
        self._factions_combo.pack(side=LEFT)

    def _create_action_section(self) -> None:
        """Create primary action section."""
        self._action_frame = ttk.Frame(self)

        self._init_btn = ttk.Button(
            self._action_frame,
            text=t("custom.initialize_btn"),
            command=self._on_initialize,
            bootstyle=SUCCESS,
            width=25,
        )
        self._init_btn.pack(side=LEFT, padx=(0, 10))

        self._reset_btn = ttk.Button(
            self._action_frame,
            text=t("common.reset"),
            command=self._on_reset,
            bootstyle=SECONDARY,
            width=10,
        )
        self._reset_btn.pack(side=LEFT)

        # Action status
        self._action_status = ttk.Label(
            self._action_frame,
            text="",
        )
        self._action_status.pack(side=LEFT, padx=(15, 0))

    def _create_success_section(self) -> None:
        """Create success message section."""
        self._success_frame = ttk.Frame(self)

        success_card = ttk.Frame(self._success_frame, padding=20)
        success_card.pack(fill=X)

        ttk.Label(
            success_card,
            text=t("custom.ready_title"),
            font=("Helvetica", 14, "bold"),
            bootstyle=SUCCESS,
        ).pack(anchor=W, pady=(0, 10))

        ttk.Label(
            success_card,
            text=t("custom.ready_message"),
            wraplength=500,
            justify=LEFT,
        ).pack(anchor=W, pady=(0, 15))

        btn_row = ttk.Frame(success_card)
        btn_row.pack(anchor=W)

        ttk.Button(
            btn_row,
            text=t("custom.start_another"),
            command=self._on_reset,
            bootstyle=PRIMARY,
        ).pack(side=LEFT)

    def _update_view(self) -> None:
        """Update view based on current state."""
        status = self.manager.get_status()
        self._update_ui_for_state(status)

    def _update_ui_for_state(self, status: CustomCampaignStatus) -> None:
        """Update UI elements based on status.

        Args:
            status: Current status from CustomCampaignManager.
        """
        state = status.state

        # Stop spinner unless we are in a spinning state
        if state not in (CustomCampaignState.INITIALIZING, CustomCampaignState.VALIDATING, CustomCampaignState.DOWNLOADING):
            self._stop_spinner()

        # Hide all conditional sections first
        self._preview_frame.pack_forget()
        self._config_frame.pack_forget()
        self._action_frame.pack_forget()
        self._success_frame.pack_forget()

        # Update code section status
        if state == CustomCampaignState.VALIDATING:
            self._code_status.configure(text=t("custom.validating"), bootstyle=INFO)
            self._set_code_inputs_enabled(False)
        elif state == CustomCampaignState.DOWNLOADING:
            self._code_status.configure(text=t("custom.downloading"), bootstyle=INFO)
            self._set_code_inputs_enabled(False)
        elif state == CustomCampaignState.ERROR:
            self._code_status.configure(
                text=status.error_message or "Error",
                bootstyle=DANGER,
            )
            self._set_code_inputs_enabled(True)
        elif state == CustomCampaignState.INITIALIZING:
            self._code_status.configure(text="", bootstyle=SECONDARY)
            self._set_code_inputs_enabled(False)
        else:
            self._code_status.configure(text="", bootstyle=SECONDARY)
            self._set_code_inputs_enabled(True)

        # Show preview if we have campaign info
        if status.campaign_info:
            self._preview_frame.pack(fill=X, pady=(0, 15), padx=5)
            self._preview_name.configure(text=status.campaign_info.name)
            self._preview_author.configure(text=status.campaign_info.author_email)
            self._preview_turn.configure(text=str(status.campaign_info.turn_count))

            if state == CustomCampaignState.DOWNLOADING:
                self._download_status.configure(text=t("custom.downloading"), bootstyle=INFO)
            elif state in (CustomCampaignState.READY, CustomCampaignState.INITIALIZING, CustomCampaignState.DONE):
                self._download_status.configure(text=t("custom.downloaded"), bootstyle=SUCCESS)
            else:
                self._download_status.configure(text="")

        # Show config and action if ready
        if state == CustomCampaignState.READY:
            self._config_frame.pack(fill=X, pady=(0, 15), padx=5)
            self._action_frame.pack(fill=X, pady=(0, 15), padx=5)
            self._set_config_inputs_enabled(True)
            self._init_btn.configure(state=NORMAL)
            self._action_status.configure(text="")

        # Show initializing state with spinner
        elif state == CustomCampaignState.INITIALIZING:
            self._config_frame.pack(fill=X, pady=(0, 15), padx=5)
            self._action_frame.pack(fill=X, pady=(0, 15), padx=5)
            self._set_config_inputs_enabled(False)
            self._init_btn.configure(state=DISABLED)
            self._reset_btn.configure(state=DISABLED)
            self._start_spinner(t("custom.initializing"))

        # Show error with action context (re-enable controls)
        elif state == CustomCampaignState.ERROR and status.campaign_info:
            # If we had campaign info, we were past download -- show config + action
            self._config_frame.pack(fill=X, pady=(0, 15), padx=5)
            self._action_frame.pack(fill=X, pady=(0, 15), padx=5)
            self._set_config_inputs_enabled(True)
            self._init_btn.configure(state=NORMAL)
            self._reset_btn.configure(state=NORMAL)
            self._action_status.configure(
                text=status.error_message or "Error",
                bootstyle=DANGER,
            )

        # Show success
        elif state == CustomCampaignState.DONE:
            self._success_frame.pack(fill=X, pady=(0, 15), padx=5)

    def _set_code_inputs_enabled(self, enabled: bool) -> None:
        """Enable or disable code input widgets."""
        state = NORMAL if enabled else DISABLED
        self._paste_btn.configure(state=state)
        self._code_entry.configure(state=state)
        self._validate_btn.configure(state=state)

    def _set_config_inputs_enabled(self, enabled: bool) -> None:
        """Enable or disable configuration input widgets."""
        state = NORMAL if enabled else DISABLED
        readonly_state = "readonly" if enabled else DISABLED
        self._money_spin.configure(state=state)
        self._position_combo.configure(state=readonly_state)
        self._keep_buildings_check.configure(state=state)
        self._factions_combo.configure(state=readonly_state)

    # -------------------------------------------------------------------------
    # Spinner animation
    # -------------------------------------------------------------------------

    def _start_spinner(self, prefix: str = "Working") -> None:
        """Start text-based spinner animation on the action status label.

        Args:
            prefix: Text prefix shown before the animated dots.
        """
        self._stop_spinner()
        self._spinner_index = 0
        self._spinner_prefix = prefix
        self._tick_spinner()

    def _tick_spinner(self) -> None:
        """Advance spinner animation by one frame."""
        frame = self._SPINNER_FRAMES[self._spinner_index % len(self._SPINNER_FRAMES)]
        self._action_status.configure(
            text=f"{self._spinner_prefix}{frame}",
            bootstyle=INFO,
        )
        self._spinner_index += 1
        self._spinner_job = self.after(400, self._tick_spinner)

    def _stop_spinner(self) -> None:
        """Stop the spinner animation."""
        if self._spinner_job is not None:
            self.after_cancel(self._spinner_job)
            self._spinner_job = None

    def _on_keep_buildings_changed(self) -> None:
        """Handle keep building levels checkbox change."""
        if self._keep_buildings_var.get():
            self._building_levels_frame.pack_forget()
        else:
            self._building_levels_frame.pack(fill=X, pady=(5, 0))

    def _on_status_change(self, status: CustomCampaignStatus) -> None:
        """Handle status change callback from CustomCampaignManager."""
        self.after(0, lambda: self._update_ui_for_state(status))

    def _on_paste_code(self) -> None:
        """Handle paste code button click."""
        try:
            clipboard = self.clipboard_get()
            if clipboard:
                self._code_var.set(clipboard.strip())
                self._on_validate_code()
        except Exception:
            self._code_status.configure(
                text=t("custom.clipboard_error"),
                bootstyle=WARNING,
            )

    def _on_validate_code(self) -> None:
        """Handle validate/load button click.

        Calls manager.validate_and_download() which now runs in a
        background thread and returns immediately.
        """
        code = self._code_var.get().strip()
        if not code:
            self._code_status.configure(text=t("custom.enter_code_warning"), bootstyle=WARNING)
            return

        # Manager transitions to VALIDATING and spawns a thread
        self.manager.validate_and_download(code)

    def _on_random_code(self) -> None:
        """Handle random code button click (disabled for now)."""
        pass

    def _on_initialize(self) -> None:
        """Handle initialize button click.

        Collects config from UI and calls manager.initialize() which now
        validates, transitions to INITIALIZING, and spawns a background
        thread. Returns immediately so the UI stays responsive.
        """
        # Collect config from UI
        config = CustomCampaignConfig(
            starting_money_bonus=self._money_var.get(),
            player_position=self._position_var.get(),
            keep_building_levels=self._keep_buildings_var.get(),
            minor_city_level=self._minor_level_var.get(),
            major_city_level=self._major_level_var.get(),
            capital_level=self._capital_level_var.get(),
            dead_factions=self._dead_factions_var.get(),
        )

        self.manager.set_config(config)

        # Manager transitions to INITIALIZING and spawns a thread;
        # UI update happens via _on_status_change callback
        self.manager.initialize()

    def _on_reset(self) -> None:
        """Handle reset button click."""
        self._stop_spinner()
        self.manager.reset()
        self._code_var.set("")
        self._money_var.set(10000)
        self._position_var.set("custom")
        self._keep_buildings_var.set(True)
        self._minor_level_var.set(1)
        self._major_level_var.set(2)
        self._capital_level_var.set(3)
        self._dead_factions_var.set("stay_dead")
        self._building_levels_frame.pack_forget()
        self._reset_btn.configure(state=NORMAL)

    def _open_web_explorer(self) -> None:
        """Open web campaign explorer."""
        base_url = self._get_web_base_url()
        webbrowser.open(f"{base_url}/explore")

    def destroy(self) -> None:
        """Clean up when view is destroyed."""
        self._stop_spinner()
        self.manager.remove_callback(self._on_status_change)
        super().destroy()
