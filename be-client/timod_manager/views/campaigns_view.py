"""Campaigns view for snapshot selection and injection export.

Allows users to select a campaign snapshot to initialize a new campaign map.
"""

import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from ttkbootstrap.dialogs import Messagebox

from ..i18n import t
from ..services.cli_wrapper import PipelineCLI
from ..services.db_reader import DatabaseReader


class CampaignsView(ttk.Frame):
    """Campaigns view for snapshot selection.

    Provides interface to:
    - Browse available campaign snapshots (campaign + turn)
    - Export selected snapshot for injection into new campaign
    """

    def __init__(self, parent, config, mode: str):
        """Initialize campaigns view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (DEV or RELEASE).
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode

        self._campaigns = {}

        self._init_services()
        self._create_widgets()

    def _init_services(self) -> None:
        """Initialize services."""
        self.db_reader = DatabaseReader(
            static_dir=self.config.static_database_dir,
            dynamic_dir=self.config.database_dir,
            loc_dir=self.config.static_database_dir,
        )
        self.cli = PipelineCLI(self.config.project_root)

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Title
        title = ttk.Label(
            self,
            text=t("campaigns.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 6))

        subtitle = ttk.Label(
            self,
            text=t("campaigns.subtitle"),
            font=("Helvetica", 11),
        )
        subtitle.pack(anchor=W, pady=(0, 16))

        # Snapshot selection section
        selector_frame = ttk.LabelFrame(self, text=t("campaigns.source_frame"))
        selector_frame.pack(fill=X, pady=(0, 15), padx=5)

        selector_inner = ttk.Frame(selector_frame, padding=10)
        selector_inner.pack(fill=X)

        # Campaign dropdown
        camp_row = ttk.Frame(selector_inner)
        camp_row.pack(fill=X, pady=3)
        ttk.Label(camp_row, text=t("campaigns.source_campaign_label"), width=16).pack(side=LEFT)

        self.campaign_var = ttk.StringVar()
        self.campaign_combo = ttk.Combobox(
            camp_row,
            textvariable=self.campaign_var,
            state="readonly",
            width=40,
        )
        self.campaign_combo.pack(side=LEFT, padx=(0, 10))
        self.campaign_combo.bind("<<ComboboxSelected>>", self._on_campaign_selected)

        ttk.Label(
            selector_inner,
            text=t("campaigns.source_campaign_hint"),
            bootstyle=SECONDARY,
        ).pack(anchor=W, padx=(16, 0), pady=(0, 6))

        # Turn dropdown
        turn_row = ttk.Frame(selector_inner)
        turn_row.pack(fill=X, pady=3)
        ttk.Label(turn_row, text=t("campaigns.turn_label"), width=16).pack(side=LEFT)

        self.turn_var = ttk.StringVar()
        self.turn_combo = ttk.Combobox(
            turn_row,
            textvariable=self.turn_var,
            state="readonly",
            width=10,
        )
        self.turn_combo.pack(side=LEFT, padx=(0, 10))

        ttk.Label(
            selector_inner,
            text=t("campaigns.turn_hint"),
            bootstyle=SECONDARY,
        ).pack(anchor=W, padx=(16, 0), pady=(0, 6))

        # Export button
        btn_row = ttk.Frame(selector_inner)
        btn_row.pack(fill=X, pady=(10, 0))

        self.export_btn = ttk.Button(
            btn_row,
            text=t("campaigns.prepare_btn"),
            command=self._on_export,
            bootstyle=PRIMARY,
        )
        self.export_btn.pack(side=LEFT)

        # Info text
        info_frame = ttk.LabelFrame(self, text=t("campaigns.summary_frame"))
        info_frame.pack(fill=X, pady=(0, 15), padx=5)

        info_inner = ttk.Frame(info_frame, padding=10)
        info_inner.pack(fill=X)

        ttk.Label(
            info_inner,
            text=t("campaigns.summary_text"),
            bootstyle=SECONDARY,
            wraplength=500,
            justify=LEFT,
        ).pack(anchor=W)

        # Status bar
        self.status_label = ttk.Label(
            self,
            text=t("campaigns.status_select"),
            bootstyle=SECONDARY,
        )
        self.status_label.pack(anchor=W, pady=(10, 0))

        # Load campaign list
        self._refresh_campaigns()

    def _refresh_campaigns(self) -> None:
        """Refresh the campaign list."""
        campaigns = self.db_reader.list_campaigns()

        if not campaigns:
            self.campaign_combo["values"] = [t("campaigns.no_campaign_option")]
            self.campaign_combo.set(t("campaigns.no_campaign_option"))
            self.export_btn.configure(state=DISABLED)
            self._set_status(t("campaigns.no_campaign_available"), WARNING)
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

    def _on_export(self) -> None:
        """Handle export button click."""
        camp_id = self.campaign_var.get()
        turn_str = self.turn_var.get()

        if not camp_id or camp_id == t("campaigns.no_campaign_option"):
            self._set_status(t("campaigns.select_campaign_warning"), WARNING)
            return

        if not turn_str:
            self._set_status(t("campaigns.select_turn_warning"), WARNING)
            return

        try:
            turn_num = int(turn_str)
        except ValueError:
            self._set_status(t("campaigns.invalid_turn"), DANGER)
            return

        # Confirmation dialog (localize=False to get consistent "Yes"/"No" return)
        result = Messagebox.yesno(
            title=t("campaigns.confirm_prepare_title"),
            message=t("campaigns.confirm_prepare_message", campaign=camp_id, turn=turn_num),
            parent=self,
            localize=False,
        )

        if result != "Yes":
            return

        # Execute export
        self._set_status(t("campaigns.preparing"), INFO)
        self.update_idletasks()

        success = self.cli.export_injection(camp_id, turn_num)

        if success:
            self._set_status(
                t("campaigns.ready_status"),
                SUCCESS,
            )
            # Show success dialog
            Messagebox.ok(
                title=t("campaigns.ready_title"),
                message=t("campaigns.ready_message"),
                parent=self,
            )
        else:
            error = self.cli.last_error or "Unknown error"
            self._set_status(t("campaigns.error_prepare_status"), DANGER)
            # Show error dialog
            Messagebox.show_error(
                title=t("campaigns.error_prepare_title"),
                message=t("campaigns.error_prepare_message", error=error),
                parent=self,
            )

    def _set_status(self, message: str, style: str = SECONDARY) -> None:
        """Update status label.

        Args:
            message: Status message.
            style: ttkbootstrap style name.
        """
        self.status_label.configure(text=message, bootstyle=style)
