"""'What if...?' Mode view — unified Live World sharing + Custom World Start."""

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
from ..services.live_upload_manager import LiveUploadManager, LiveUploadState, LiveUploadStatus
from ..services.session_manager import SessionManager


class WhatIfView(ttk.Frame):
    """Unified 'What if...?' Mode view.

    Combines Live World sharing (Start/Stop button, minimal status) and
    Custom World Start (enter code, preview, configure, initialize)
    in a single view with two card sections.
    """

    # Text-based spinner animation frames
    _SPINNER_FRAMES = [".", "..", "..."]

    def __init__(
        self,
        parent,
        config,
        mode: str,
        session_manager: SessionManager,
        live_upload_manager: LiveUploadManager,
        custom_campaign_manager: CustomCampaignManager,
    ):
        """Initialize the What If view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (MODE_DEV or MODE_RELEASE).
            session_manager: Session manager for auth state.
            live_upload_manager: Live upload manager instance.
            custom_campaign_manager: Custom campaign manager instance.
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode
        self.session_manager = session_manager
        self.live_manager = live_upload_manager
        self.custom_manager = custom_campaign_manager

        # Spinner state (for custom campaign section)
        self._spinner_job: str | None = None
        self._spinner_index: int = 0

        self._create_widgets()
        self._update_live_section()
        self._update_custom_section()

        # Subscribe to manager updates
        self.live_manager.add_callback(self._on_live_status_change)
        self.custom_manager.add_callback(self._on_custom_status_change)

    # =========================================================================
    # Widget creation
    # =========================================================================

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Scrollable container
        self._canvas = ttk.Canvas(self, highlightthickness=0)
        self._scrollbar = ttk.Scrollbar(self, orient=VERTICAL, command=self._canvas.yview)
        self._scroll_frame = ttk.Frame(self._canvas)

        self._scroll_frame.bind(
            "<Configure>",
            lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all")),
        )
        self._canvas_window = self._canvas.create_window(
            (0, 0), window=self._scroll_frame, anchor=NW
        )
        self._canvas.configure(yscrollcommand=self._scrollbar.set)

        # Resize inner frame width to match canvas
        self._canvas.bind(
            "<Configure>",
            lambda e: self._canvas.itemconfig(self._canvas_window, width=e.width),
        )

        self._canvas.pack(side=LEFT, fill=BOTH, expand=True)
        self._scrollbar.pack(side=RIGHT, fill=Y)

        # Mousewheel: bind per-canvas on enter/leave (not bind_all globally)
        def _on_enter(e):
            self._canvas.bind_all("<MouseWheel>",
                lambda ev: self._canvas.yview_scroll(int(-1 * (ev.delta / 120)), "units"))
        def _on_leave(e):
            self._canvas.unbind_all("<MouseWheel>")
        self._canvas.bind("<Enter>", _on_enter)
        self._canvas.bind("<Leave>", _on_leave)

        # --- Header ---
        self._create_header(self._scroll_frame)

        # --- Start from a World section ---
        self._create_custom_section(self._scroll_frame)

        # --- Live World section ---
        self._create_live_section(self._scroll_frame)

    def _create_header(self, parent: ttk.Frame) -> None:
        """Create view header."""
        title = ttk.Label(
            parent,
            text=t("whatif.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 6))

        subtitle = ttk.Label(
            parent,
            text=t("whatif.subtitle"),
            font=("Helvetica", 10),
            justify=LEFT,
            wraplength=600,
        )
        subtitle.pack(anchor=W, pady=(0, 20))

    # -------------------------------------------------------------------------
    # Live World section
    # -------------------------------------------------------------------------

    def _create_live_section(self, parent: ttk.Frame) -> None:
        """Create the Live World card section."""
        # Container frame with border (replaces LabelFrame)
        self._live_card = ttk.Frame(parent, relief=GROOVE, borderwidth=2)
        self._live_card.pack(fill=X, pady=(0, 20), padx=5)

        # Header label (replaces LabelFrame title)
        header = ttk.Label(
            self._live_card,
            text=t("whatif.live_frame"),
            font=("Helvetica", 12, "bold"),
            padding=(10, 5),
        )
        header.pack(fill=X, anchor=W)

        # Subtitle
        live_subtitle = ttk.Label(
            self._live_card,
            text=t("whatif.live_subtitle"),
            font=("Helvetica", 10),
            padding=(10, 0, 10, 5),
            wraplength=550,
        )
        live_subtitle.pack(fill=X, anchor=W)

        # Auth guard (shown when not logged in)
        self._live_auth_frame = ttk.Frame(self._live_card, padding=15)

        ttk.Label(
            self._live_auth_frame,
            text=t("whatif.live_auth_message"),
            font=("Helvetica", 10),
        ).pack(side=LEFT, padx=(0, 15))

        ttk.Button(
            self._live_auth_frame,
            text=t("common.go_to_account"),
            command=self._navigate_to_account,
            bootstyle=PRIMARY,
            width=16,
        ).pack(side=LEFT)

        # Content (shown when logged in)
        self._live_content = ttk.Frame(self._live_card, padding=15)

        # Row 1: Start/Stop button
        row1 = ttk.Frame(self._live_content)
        row1.pack(fill=X, pady=(0, 8))

        self._live_start_stop_btn = ttk.Button(
            row1,
            text=t("whatif.live_start_btn"),
            command=self._on_live_start_stop,
            bootstyle=SUCCESS,
            width=33,
            padding=(20, 12),
        )
        self._live_start_stop_btn.pack(side=LEFT)

        # Row 2: status line (last upload info + share code in a single line)
        self._live_status_row = ttk.Frame(self._live_content)

        self._live_status_label = ttk.Label(
            self._live_status_row,
            text="",
            font=("Helvetica", 10),
        )
        self._live_status_label.pack(side=LEFT, padx=(0, 5))

        # Readonly Entry for share code (selectable by mouse)
        self._live_code_var = ttk.StringVar(value="")
        self._live_code_entry = ttk.Entry(
            self._live_status_row,
            textvariable=self._live_code_var,
            state="readonly",
            font=("Consolas", 10, "bold"),
            width=14,
        )
        # Will be packed/unpacked dynamically

        # Closing parenthesis after the code entry
        self._live_code_close = ttk.Label(
            self._live_status_row,
            text=")",
            font=("Helvetica", 10),
        )
        # Will be packed/unpacked alongside the entry

        # Error message (hidden by default)
        self._live_error = ttk.Label(
            self._live_content,
            text="",
            font=("Helvetica", 10, "bold"),
            bootstyle=DANGER,
            wraplength=500,
        )

    # -------------------------------------------------------------------------
    # Start from a World section
    # -------------------------------------------------------------------------

    def _create_custom_section(self, parent: ttk.Frame) -> None:
        """Create the Start from a World card section."""
        # Container frame with border (replaces LabelFrame)
        custom_card = ttk.Frame(parent, relief=GROOVE, borderwidth=2)
        custom_card.pack(fill=X, pady=(0, 15), padx=5)

        # Header label (replaces LabelFrame title)
        header = ttk.Label(
            custom_card,
            text=t("whatif.custom_frame"),
            font=("Helvetica", 12, "bold"),
            padding=(10, 5),
        )
        header.pack(fill=X, anchor=W)

        self._custom_inner = ttk.Frame(custom_card, padding=15)
        self._custom_inner.pack(fill=X)

        # Line 1: Discover text on its own row, buttons below
        discover_text_row = ttk.Frame(self._custom_inner)
        discover_text_row.pack(fill=X, pady=(0, 4))
        ttk.Label(
            discover_text_row,
            text=t("whatif.custom_discover"),
            font=("Helvetica", 10),
        ).pack(anchor=W)

        discover_btn_row = ttk.Frame(self._custom_inner)
        discover_btn_row.pack(fill=X, pady=(0, 20))

        ttk.Button(
            discover_btn_row,
            text=t("whatif.custom_browse_btn"),
            command=self._open_web_explorer,
            bootstyle=INFO,
            width=15,
        ).pack(side=LEFT, padx=(0, 8))

        self._random_btn = ttk.Button(
            discover_btn_row,
            text=t("whatif.custom_random_btn"),
            command=self._on_random_code,
            bootstyle=SECONDARY,
            width=15,
            state=DISABLED,
        )
        self._random_btn.pack(side=LEFT)

        # Line 2: Enter code text on its own row, input + buttons below
        code_text_row = ttk.Frame(self._custom_inner)
        code_text_row.pack(fill=X, pady=(0, 4))
        ttk.Label(
            code_text_row,
            text=t("whatif.custom_enter_code_label"),
            font=("Helvetica", 10),
        ).pack(anchor=W)

        code_input_row = ttk.Frame(self._custom_inner)
        code_input_row.pack(fill=X)

        self._code_var = ttk.StringVar()
        self._code_entry = ttk.Entry(
            code_input_row,
            textvariable=self._code_var,
            width=23,
            font=("Consolas", 11),
        )
        self._code_entry.pack(side=LEFT, padx=(0, 8))
        self._code_entry.bind("<Return>", lambda e: self._on_validate_code())

        self._paste_btn = ttk.Button(
            code_input_row,
            text=t("whatif.custom_paste"),
            command=self._on_paste_code,
            bootstyle=SECONDARY,
            width=3,
        )
        self._paste_btn.pack(side=LEFT)

        # Load World button on its own row
        load_row = ttk.Frame(self._custom_inner)
        load_row.pack(fill=X, pady=(8, 0))

        self._validate_btn = ttk.Button(
            load_row,
            text=t("whatif.custom_load_btn"),
            command=self._on_validate_code,
            bootstyle=SUCCESS,
            width=33,
        )
        self._validate_btn.pack(side=LEFT)

        # Code status/error
        self._code_status = ttk.Label(self._custom_inner, text="", font=("Helvetica", 10, "bold"), wraplength=500)
        self._code_status.pack(anchor=W, pady=(10, 0))

        # Line 3: World info (always visible)
        self._world_info_frame = ttk.Frame(self._custom_inner)
        self._world_info_frame.pack(fill=X, pady=(10, 0))

        # Line 3a: World name + author label
        self._world_info_label = ttk.Label(
            self._world_info_frame,
            text="",
            font=("Helvetica", 10, "bold"),
            wraplength=500,
        )
        self._world_info_label.pack(anchor=W)

        # Line 3b: "Configure below and when ready:" text on its own row
        self._configure_text_row = ttk.Frame(self._world_info_frame)
        self._configure_text_row.pack(fill=X, pady=(4, 0))

        self._configure_label = ttk.Label(
            self._configure_text_row,
            text=t("whatif.custom_configure_ready"),
            font=("Helvetica", 10),
        )
        self._configure_label.pack(anchor=W)

        # Initialize button + spinner on next row
        self._configure_btn_row = ttk.Frame(self._world_info_frame)
        self._configure_btn_row.pack(fill=X, pady=(4, 0))

        self._init_btn = ttk.Button(
            self._configure_btn_row,
            text=t("whatif.custom_initialize_btn"),
            command=self._on_initialize,
            bootstyle=SUCCESS,
            width=33,
        )
        self._init_btn.pack(side=LEFT)

        self._action_status = ttk.Label(self._configure_btn_row, text="", font=("Helvetica", 10, "bold"))
        self._action_status.pack(side=LEFT, padx=(15, 0))

        # Line 4: "Custom start ready." (hidden at init, shown by state)
        self._ready_line = ttk.Label(
            self._custom_inner,
            text="",
            font=("Helvetica", 10, "bold"),
        )
        self._ready_line.pack(anchor=W, pady=(10, 0))

        # Line 5: Launch message (hidden at init, shown by state)
        self._launch_message = ttk.Label(
            self._custom_inner,
            text="",
            font=("Helvetica", 10, "bold"),
            justify=LEFT,
            wraplength=500,
        )
        self._launch_message.pack(anchor=W, pady=(4, 0))

        # Config section (LabelFrame, always visible, inputs enabled/disabled by state)
        self._config_frame = ttk.LabelFrame(self._custom_inner, text=t("whatif.custom_config_frame"))
        self._config_frame.pack(fill=X, pady=(10, 0))

        config_inner = ttk.Frame(self._config_frame, padding=10)
        config_inner.pack(fill=X)

        # Starting money bonus
        money_row = ttk.Frame(config_inner)
        money_row.pack(fill=X, pady=3)
        ttk.Label(money_row, text=t("whatif.custom_starting_money"), width=22).pack(side=LEFT)
        self._money_var = ttk.IntVar(value=10000)
        self._money_spin = ttk.Spinbox(
            money_row, from_=0, to=1000000, increment=1000,
            textvariable=self._money_var, width=10,
        )
        self._money_spin.pack(side=LEFT)

        # Player position
        pos_row = ttk.Frame(config_inner)
        pos_row.pack(fill=X, pady=3)
        ttk.Label(pos_row, text=t("whatif.custom_player_position"), width=22).pack(side=LEFT)
        self._position_var = ttk.StringVar(value="custom")
        self._position_combo = ttk.Combobox(
            pos_row, textvariable=self._position_var,
            values=["custom", "classic"], state="readonly", width=12,
        )
        self._position_combo.pack(side=LEFT)

        # Keep building levels
        building_row = ttk.Frame(config_inner)
        building_row.pack(fill=X, pady=3)
        self._keep_buildings_var = ttk.BooleanVar(value=True)
        self._keep_buildings_check = ttk.Checkbutton(
            building_row, text=t("whatif.custom_keep_buildings"),
            variable=self._keep_buildings_var,
            command=self._on_keep_buildings_changed,
            bootstyle="round-toggle",
        )
        self._keep_buildings_check.pack(side=LEFT)

        # Building level options (shown when keep_buildings is False)
        self._building_levels_frame = ttk.Frame(config_inner)

        level_inner = ttk.Frame(self._building_levels_frame)
        level_inner.pack(fill=X, padx=(22, 0))

        minor_row = ttk.Frame(level_inner)
        minor_row.pack(fill=X, pady=2)
        ttk.Label(minor_row, text=t("whatif.custom_minor_city"), width=20).pack(side=LEFT)
        self._minor_level_var = ttk.IntVar(value=1)
        ttk.Spinbox(minor_row, from_=1, to=3, textvariable=self._minor_level_var, width=5).pack(side=LEFT)

        major_row = ttk.Frame(level_inner)
        major_row.pack(fill=X, pady=2)
        ttk.Label(major_row, text=t("whatif.custom_major_city"), width=20).pack(side=LEFT)
        self._major_level_var = ttk.IntVar(value=2)
        ttk.Spinbox(major_row, from_=1, to=5, textvariable=self._major_level_var, width=5).pack(side=LEFT)

        capital_row = ttk.Frame(level_inner)
        capital_row.pack(fill=X, pady=2)
        ttk.Label(capital_row, text=t("whatif.custom_capital"), width=20).pack(side=LEFT)
        self._capital_level_var = ttk.IntVar(value=3)
        ttk.Spinbox(capital_row, from_=1, to=5, textvariable=self._capital_level_var, width=5).pack(side=LEFT)

        # Dead factions
        factions_row = ttk.Frame(config_inner)
        factions_row.pack(fill=X, pady=3)
        ttk.Label(factions_row, text=t("whatif.custom_dead_factions"), width=22).pack(side=LEFT)
        self._dead_factions_var = ttk.StringVar(value="stay_dead")
        self._factions_combo = ttk.Combobox(
            factions_row, textvariable=self._dead_factions_var,
            values=["stay_dead", "respawn"], state="readonly", width=12,
        )
        self._factions_combo.pack(side=LEFT)

    # =========================================================================
    # Live World section logic
    # =========================================================================

    def _update_live_section(self) -> None:
        """Update Live World section based on auth and upload state."""
        if not self.session_manager.is_logged_in():
            self._live_content.pack_forget()
            self._live_auth_frame.pack(fill=X)
        else:
            self._live_auth_frame.pack_forget()
            self._live_content.pack(fill=X)
            self._refresh_live_display(self.live_manager.get_status())

    def _refresh_live_display(self, status: LiveUploadStatus) -> None:
        """Refresh the Live World display from status.

        Args:
            status: Current status from LiveUploadManager.
        """
        is_active = self.live_manager.is_active()
        state = status.state

        # Update Start/Stop button appearance and state
        if state == LiveUploadState.STARTING:
            self._live_start_stop_btn.configure(
                text=t("whatif.live_starting"), state=DISABLED,
                bootstyle=SECONDARY, padding=(20, 12),
            )
        elif is_active:
            self._live_start_stop_btn.configure(
                text=t("whatif.live_stop_btn"), bootstyle=DANGER,
                state=NORMAL, padding=(20, 12),
            )
        else:
            self._live_start_stop_btn.configure(
                text=t("whatif.live_start_btn"), bootstyle=SUCCESS,
                state=NORMAL, padding=(20, 12),
            )

        # Status line: "Last Upload -- Turn {turn} at {time} (code: {share_code})"
        if status.last_upload_time and status.last_upload_turn:
            time_str = status.last_upload_time.strftime("%H:%M")
            if status.share_code:
                status_text = t(
                    "whatif.live_last_upload_full",
                    turn=status.last_upload_turn,
                    time=time_str,
                )
                self._live_status_label.configure(text=status_text)
                self._live_code_var.set(status.share_code)
                self._live_code_entry.pack(side=LEFT)
                self._live_code_close.pack(side=LEFT)
            else:
                status_text = t(
                    "whatif.live_last_upload",
                    turn=status.last_upload_turn,
                    time=time_str,
                )
                self._live_status_label.configure(text=status_text)
                self._live_code_entry.pack_forget()
                self._live_code_close.pack_forget()
            self._live_status_row.pack(fill=X, pady=(0, 4))
        else:
            self._live_status_label.configure(text=t("whatif.live_no_upload"), bootstyle=SECONDARY)
            self._live_code_entry.pack_forget()
            self._live_code_close.pack_forget()
            self._live_status_row.pack(fill=X, pady=(0, 4))

        # Error message
        if status.error_message:
            self._live_error.configure(text=status.error_message)
            self._live_error.pack(fill=X, pady=(8, 0))
        else:
            self._live_error.configure(text="")
            self._live_error.pack_forget()

    def _on_live_start_stop(self) -> None:
        """Handle the live Start/Stop button click."""
        if self.live_manager.is_active():
            # Stop
            self.live_manager.stop(stop_watcher=True)
        else:
            # Start
            self._live_start_stop_btn.configure(
                text=t("whatif.live_starting"), state=DISABLED,
                padding=(20, 12),
            )
            self.update_idletasks()
            self.after(100, self._do_live_start)

    def _do_live_start(self) -> None:
        """Perform live start operation."""
        success = self.live_manager.start()
        if not success:
            status = self.live_manager.get_status()
            self._refresh_live_display(status)

    def _on_live_status_change(self, status: LiveUploadStatus) -> None:
        """Handle status change callback from LiveUploadManager."""
        self.after(0, lambda: self._refresh_live_display(status))

    def _navigate_to_account(self) -> None:
        """Navigate to account view."""
        if hasattr(self.winfo_toplevel(), "main_window"):
            self.winfo_toplevel().main_window._on_nav_click("account")

    # =========================================================================
    # Start from a World section logic
    # =========================================================================

    def _update_custom_section(self) -> None:
        """Update custom campaign section based on current state."""
        status = self.custom_manager.get_status()
        self._update_custom_ui(status)

    def _update_custom_ui(self, status: CustomCampaignStatus) -> None:
        """Update custom campaign UI elements based on status.

        All sections are always visible (packed at creation). This method only
        changes text, styles, and enabled/disabled state -- no pack_forget().

        Args:
            status: Current status from CustomCampaignManager.
        """
        state = status.state

        # Stop spinner unless in a spinning state
        if state not in (CustomCampaignState.INITIALIZING, CustomCampaignState.VALIDATING, CustomCampaignState.DOWNLOADING):
            self._stop_spinner()

        # Code section status
        if state == CustomCampaignState.VALIDATING:
            self._code_status.configure(text=t("whatif.custom_validating"), bootstyle=INFO)
            self._set_code_inputs_enabled(False)
        elif state == CustomCampaignState.DOWNLOADING:
            self._code_status.configure(text=t("whatif.custom_downloading"), bootstyle=INFO)
            self._set_code_inputs_enabled(False)
        elif state == CustomCampaignState.ERROR:
            # Show user-friendly error on code_status only if no campaign_info
            # (load error). Init errors go to _action_status below.
            if not status.campaign_info:
                self._code_status.configure(
                    text=t("whatif.custom_load_error"), bootstyle=DANGER,
                )
            else:
                info_text = t(
                    "whatif.custom_world_info",
                    name=status.campaign_info.name,
                    author=status.campaign_info.author_email,
                )
                self._code_status.configure(text=info_text, bootstyle=SUCCESS)
            self._set_code_inputs_enabled(True)
        elif state == CustomCampaignState.INITIALIZING:
            self._code_status.configure(text="", bootstyle=SECONDARY)
            self._set_code_inputs_enabled(False)
        elif state in (CustomCampaignState.DONE, CustomCampaignState.READY):
            if status.campaign_info:
                info_text = t(
                    "whatif.custom_world_info",
                    name=status.campaign_info.name,
                    author=status.campaign_info.author_email,
                )
                self._code_status.configure(text=info_text, bootstyle=SUCCESS)
            else:
                self._code_status.configure(text="", bootstyle=SECONDARY)
            self._set_code_inputs_enabled(True)
        elif state == CustomCampaignState.IDLE:
            self._code_status.configure(text="", bootstyle=SECONDARY)
            self._set_code_inputs_enabled(True)
        else:
            self._code_status.configure(text="", bootstyle=SECONDARY)
            self._set_code_inputs_enabled(True)

        # Line 3a: World info label (no longer shows world info, moved to _code_status)
        has_info = status.campaign_info is not None
        self._world_info_label.configure(text="")

        # Line 3b: Configure label + Initialize button
        if state == CustomCampaignState.READY:
            self._configure_label.configure(bootstyle=DEFAULT)
            self._init_btn.configure(state=NORMAL)
            self._action_status.configure(text="")
        elif state == CustomCampaignState.INITIALIZING:
            self._configure_label.configure(bootstyle=DEFAULT)
            self._init_btn.configure(state=DISABLED)
            self._start_spinner(t("whatif.custom_initializing"))
        elif state == CustomCampaignState.DONE:
            self._configure_label.configure(bootstyle=SECONDARY)
            self._init_btn.configure(state=DISABLED)
            self._action_status.configure(text="")
        elif state == CustomCampaignState.ERROR and has_info:
            self._configure_label.configure(bootstyle=DEFAULT)
            self._init_btn.configure(state=NORMAL)
            self._action_status.configure(
                text=status.error_message or "Error", bootstyle=DANGER,
            )
        else:
            # IDLE, VALIDATING, DOWNLOADING
            self._configure_label.configure(bootstyle=SECONDARY)
            self._init_btn.configure(state=DISABLED)
            self._action_status.configure(text="")

        # Lines 4-5: Ready line + launch message (shown only when DONE)
        if state == CustomCampaignState.DONE:
            self._ready_line.configure(
                text=t("whatif.custom_ready_line"),
                bootstyle=SUCCESS,
            )
            self._launch_message.configure(
                text=t("whatif.custom_launch_message"),
                bootstyle=SUCCESS,
            )
        else:
            self._ready_line.configure(text="")
            self._launch_message.configure(text="")

        # Config section: always visible, enable/disable inputs by state
        if state == CustomCampaignState.READY:
            self._set_config_inputs_enabled(True)
        elif state == CustomCampaignState.ERROR and has_info:
            self._set_config_inputs_enabled(True)
        elif state == CustomCampaignState.DONE:
            self._set_config_inputs_enabled(False)
        else:
            # IDLE, VALIDATING, DOWNLOADING, INITIALIZING
            self._set_config_inputs_enabled(False)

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
        """Start text-based spinner animation on the action status label."""
        self._stop_spinner()
        self._spinner_index = 0
        self._spinner_prefix = prefix
        self._tick_spinner()

    def _tick_spinner(self) -> None:
        """Advance spinner animation by one frame."""
        frame = self._SPINNER_FRAMES[self._spinner_index % len(self._SPINNER_FRAMES)]
        self._action_status.configure(
            text=f"{self._spinner_prefix}{frame}", bootstyle=INFO,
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

    def _on_custom_status_change(self, status: CustomCampaignStatus) -> None:
        """Handle status change callback from CustomCampaignManager."""
        self.after(0, lambda: self._update_custom_ui(status))

    def _on_paste_code(self) -> None:
        """Handle paste code button click. Pastes clipboard into entry but does NOT auto-load."""
        try:
            clipboard = self.clipboard_get()
            if clipboard:
                self._code_var.set(clipboard.strip())
        except Exception:
            self._code_status.configure(
                text=t("whatif.custom_clipboard_error"), bootstyle=WARNING,
            )

    def _on_validate_code(self) -> None:
        """Handle validate/load button click."""
        code = self._code_var.get().strip()
        if not code:
            self._code_status.configure(text=t("whatif.custom_enter_code"), bootstyle=WARNING)
            return
        # Reset previous state before loading a new world
        self.custom_manager.reset()
        self._action_status.configure(text="")
        self.custom_manager.validate_and_download(code)

    def _on_random_code(self) -> None:
        """Handle random code button click (disabled for now)."""
        pass

    def _on_initialize(self) -> None:
        """Handle initialize button click."""
        config = CustomCampaignConfig(
            starting_money_bonus=self._money_var.get(),
            player_position=self._position_var.get(),
            keep_building_levels=self._keep_buildings_var.get(),
            minor_city_level=self._minor_level_var.get(),
            major_city_level=self._major_level_var.get(),
            capital_level=self._capital_level_var.get(),
            dead_factions=self._dead_factions_var.get(),
        )
        self.custom_manager.set_config(config)
        self.custom_manager.initialize()

    def _on_reset(self) -> None:
        """Handle reset — clear all form state."""
        self._stop_spinner()
        self.custom_manager.reset()
        self._code_var.set("")
        self._money_var.set(10000)
        self._position_var.set("custom")
        self._keep_buildings_var.set(True)
        self._minor_level_var.set(1)
        self._major_level_var.set(2)
        self._capital_level_var.set(3)
        self._dead_factions_var.set("stay_dead")
        self._building_levels_frame.pack_forget()

    # =========================================================================
    # Shared helpers
    # =========================================================================

    def _get_web_base_url(self) -> str:
        """Get web frontend base URL based on mode."""
        return self.config.web_base_url()

    def _open_web_explorer(self) -> None:
        """Open web campaign explorer."""
        base_url = self._get_web_base_url()
        webbrowser.open(f"{base_url}/explore")

    def destroy(self) -> None:
        """Clean up when view is destroyed."""
        self._stop_spinner()
        self.live_manager.remove_callback(self._on_live_status_change)
        self.custom_manager.remove_callback(self._on_custom_status_change)
        # Unbind mousewheel to avoid errors after destroy
        try:
            self._canvas.unbind_all("<MouseWheel>")
        except Exception:
            pass
        super().destroy()
