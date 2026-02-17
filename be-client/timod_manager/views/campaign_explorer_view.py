"""Campaign Explorer view for managing local and online campaigns.

Provides unified interface to browse, publish, and sync campaigns.
"""

import webbrowser

import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from ttkbootstrap.dialogs import Messagebox

from .components.dialogs import confirm_publish, select_download_turn
from ..i18n import t
from ..services.api_client import ApiClient, CampaignInfo, PublicCampaignInfo
from ..services.campaign_merger import CampaignMerger, MergedCampaign
from ..services.db_reader import DatabaseReader
from ..services.session_manager import SessionManager
from ..services.sync_manager import SyncManager


class CampaignExplorerView(ttk.Frame):
    """Campaign Explorer with merged local/online campaigns."""

    def __init__(self, parent, config, mode: str, session_manager: SessionManager):
        """Initialize campaign explorer view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (DEV or RELEASE).
            session_manager: Session manager instance.
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode
        self.session_manager = session_manager

        self._campaigns: list[MergedCampaign] = []
        self._selected_campaign: MergedCampaign = None

        self._public_campaigns: list[PublicCampaignInfo] = []
        self._selected_public: PublicCampaignInfo = None
        self._public_loaded: bool = False  # Track if public tab was loaded

        self._init_services()
        self._create_widgets()

        # Check auth and load data
        if not self._check_auth():
            return
        self._refresh_campaigns()

    def _init_services(self) -> None:
        """Initialize services."""
        self.db_reader = DatabaseReader(
            static_dir=self.config.static_database_dir,
            dynamic_dir=self.config.database_dir,
            loc_dir=self.config.static_database_dir,
        )
        self.sync_manager = SyncManager()
        self.merger = CampaignMerger(self.db_reader)

    def _check_auth(self) -> bool:
        """Check if user is authenticated.

        Returns:
            True if authenticated, False otherwise.
        """
        if not self.session_manager.is_logged_in():
            self._show_auth_required()
            return False
        return True

    def _show_auth_required(self) -> None:
        """Show authentication required message."""
        # Clear content and show message
        for widget in self.winfo_children():
            widget.destroy()

        frame = ttk.Frame(self, padding=40)
        frame.pack(expand=True)

        ttk.Label(
            frame,
            text=t("campaign_explorer.auth_required_title"),
            font=("Helvetica", 16, "bold"),
        ).pack(pady=(0, 20))

        ttk.Label(
            frame,
            text=t("campaign_explorer.auth_required_message"),
            font=("Helvetica", 11),
        ).pack(pady=(0, 20))

        ttk.Button(
            frame,
            text=t("common.go_to_account"),
            command=self._go_to_account,
            bootstyle=PRIMARY,
        ).pack()

    def _go_to_account(self) -> None:
        """Navigate to account view."""
        # Find main window and switch view
        parent = self.winfo_toplevel()
        if hasattr(parent, "main_window"):
            parent.main_window._on_nav_click("account")

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Title
        title = ttk.Label(
            self,
            text=t("campaign_explorer.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 10))

        # Action bar
        self._create_action_bar()

        # Main content area (tabs + detail panel)
        content = ttk.Frame(self)
        content.pack(fill=BOTH, expand=True, pady=(10, 0))
        content.columnconfigure(0, weight=3)
        content.columnconfigure(1, weight=1)
        content.rowconfigure(0, weight=1)

        # Left: Tabs with campaign table
        self._create_tabs(content)

        # Right: Detail panel
        self._create_detail_panel(content)

        # Status bar
        self._create_status_bar()

    def _create_action_bar(self) -> None:
        """Create action bar with buttons."""
        bar = ttk.Frame(self)
        bar.pack(fill=X, pady=(0, 5))

        # Refresh button
        self.refresh_btn = ttk.Button(
            bar,
            text=t("common.refresh"),
            command=self._on_refresh_click,
            bootstyle=INFO,
            width=10,
        )
        self.refresh_btn.pack(side=LEFT, padx=(0, 5))

        # Publish button (My Campaigns)
        self.publish_btn = ttk.Button(
            bar,
            text=t("campaign_explorer.publish_btn"),
            command=self._on_publish,
            bootstyle=SUCCESS,
            width=10,
        )
        self.publish_btn.pack(side=LEFT, padx=(0, 5))

        # Download button (Public Campaigns)
        self.download_btn = ttk.Button(
            bar,
            text=t("common.download"),
            command=self._on_download_snapshot,
            state=DISABLED,
            bootstyle=SUCCESS,
            width=10,
        )
        self.download_btn.pack(side=LEFT, padx=(0, 5))

        # View Map button (Public Campaigns)
        self.view_map_btn = ttk.Button(
            bar,
            text=t("campaign_explorer.view_map_btn"),
            command=self._on_view_map,
            state=DISABLED,
            bootstyle=INFO,
            width=10,
        )
        self.view_map_btn.pack(side=LEFT, padx=(0, 5))

        # Placeholder buttons
        self.ph_delete_btn = ttk.Button(
            bar,
            text=t("common.delete"),
            state=DISABLED,
            bootstyle=SECONDARY,
            width=10,
        )
        self.ph_delete_btn.pack(side=LEFT, padx=(0, 5))

        self.ph_load_btn = ttk.Button(
            bar,
            text=t("campaign_explorer.load_ingame_btn"),
            command=self._on_load_ingame,
            bootstyle=SECONDARY,
            width=12,
        )
        self.ph_load_btn.pack(side=LEFT, padx=(0, 5))

    def _create_tabs(self, parent) -> None:
        """Create notebook with campaign tabs."""
        self.notebook = ttk.Notebook(parent)
        self.notebook.grid(row=0, column=0, sticky=NSEW, padx=(0, 10))

        # Tab 1: My Campaigns
        my_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(my_tab, text=t("campaign_explorer.my_campaigns_tab"))
        self._create_campaign_table(my_tab)

        # Tab 2: Public Campaigns
        public_tab = ttk.Frame(self.notebook, padding=10)
        self.notebook.add(public_tab, text=t("campaign_explorer.public_campaigns_tab"))
        self._create_public_table(public_tab)

        # Bind tab switch event
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

    def _create_campaign_table(self, parent) -> None:
        """Create campaign treeview table."""
        # Treeview with scrollbar
        tree_frame = ttk.Frame(parent)
        tree_frame.pack(fill=BOTH, expand=True)

        columns = ("name", "turn", "source", "date")
        self.tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )

        # Column headings
        self.tree.heading("name", text=t("campaign_explorer.col_campaign"))
        self.tree.heading("turn", text=t("campaign_explorer.col_turn"))
        self.tree.heading("source", text=t("campaign_explorer.col_source"))
        self.tree.heading("date", text=t("campaign_explorer.col_date"))

        # Column widths
        self.tree.column("name", width=200, minwidth=150)
        self.tree.column("turn", width=60, minwidth=50, anchor=CENTER)
        self.tree.column("source", width=100, minwidth=80, anchor=CENTER)
        self.tree.column("date", width=100, minwidth=80)

        # Scrollbar
        scrollbar = ttk.Scrollbar(tree_frame, orient=VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Bind selection event
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

    def _create_public_table(self, parent) -> None:
        """Create public campaigns treeview table."""
        # Treeview with scrollbar
        tree_frame = ttk.Frame(parent)
        tree_frame.pack(fill=BOTH, expand=True)

        columns = ("name", "author", "turns", "date")
        self.public_tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )

        # Column headings
        self.public_tree.heading("name", text=t("campaign_explorer.col_campaign"))
        self.public_tree.heading("author", text=t("campaign_explorer.col_author"))
        self.public_tree.heading("turns", text=t("campaign_explorer.col_turns"))
        self.public_tree.heading("date", text=t("campaign_explorer.col_updated"))

        # Column widths
        self.public_tree.column("name", width=200, minwidth=150)
        self.public_tree.column("author", width=150, minwidth=100)
        self.public_tree.column("turns", width=60, minwidth=50, anchor=CENTER)
        self.public_tree.column("date", width=100, minwidth=80)

        # Scrollbar
        scrollbar = ttk.Scrollbar(
            tree_frame, orient=VERTICAL, command=self.public_tree.yview
        )
        self.public_tree.configure(yscrollcommand=scrollbar.set)

        self.public_tree.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Bind selection event
        self.public_tree.bind("<<TreeviewSelect>>", self._on_public_select)

    def _create_detail_panel(self, parent) -> None:
        """Create right-side detail panel."""
        panel = ttk.LabelFrame(parent, text=t("campaign_explorer.detail_frame"))
        panel.grid(row=0, column=1, sticky=NSEW)

        inner = ttk.Frame(panel, padding=10)
        inner.pack(fill=BOTH, expand=True)

        # Campaign name
        ttk.Label(inner, text=t("campaign_explorer.detail_campaign"), font=("Helvetica", 10, "bold")).pack(anchor=W)
        self.detail_name = ttk.Label(inner, text="-", wraplength=180)
        self.detail_name.pack(anchor=W, pady=(0, 10))

        # Source
        ttk.Label(inner, text=t("campaign_explorer.detail_source"), font=("Helvetica", 10, "bold")).pack(anchor=W)
        self.detail_source = ttk.Label(inner, text="-")
        self.detail_source.pack(anchor=W, pady=(0, 10))

        # Local turn
        ttk.Label(inner, text=t("campaign_explorer.detail_local_turn"), font=("Helvetica", 10, "bold")).pack(anchor=W)
        self.detail_local_turn = ttk.Label(inner, text="-")
        self.detail_local_turn.pack(anchor=W, pady=(0, 10))

        # Online turn
        ttk.Label(inner, text=t("campaign_explorer.detail_online_turn"), font=("Helvetica", 10, "bold")).pack(anchor=W)
        self.detail_online_turn = ttk.Label(inner, text="-")
        self.detail_online_turn.pack(anchor=W, pady=(0, 10))

        # Server ID
        ttk.Label(inner, text=t("campaign_explorer.detail_server_id"), font=("Helvetica", 10, "bold")).pack(anchor=W)
        self.detail_server_id = ttk.Label(
            inner, text="-", font=("Consolas", 8), wraplength=180
        )
        self.detail_server_id.pack(anchor=W, pady=(0, 10))

        # Public status
        ttk.Label(inner, text=t("campaign_explorer.detail_public"), font=("Helvetica", 10, "bold")).pack(anchor=W)
        self.detail_public = ttk.Label(inner, text="-")
        self.detail_public.pack(anchor=W, pady=(0, 10))

    def _create_status_bar(self) -> None:
        """Create status bar."""
        self.status_label = ttk.Label(
            self,
            text="",
            bootstyle=SECONDARY,
        )
        self.status_label.pack(anchor=W, pady=(10, 0))

    def _set_status(self, message: str, style: str = SECONDARY) -> None:
        """Update status bar message."""
        self.status_label.configure(text=message, bootstyle=style)

    def _refresh_campaigns(self) -> None:
        """Refresh campaign list from local and server."""
        self._set_status(t("campaign_explorer.loading_campaigns"), INFO)
        self.update_idletasks()

        # Get online campaigns
        online_campaigns = []
        token = self.session_manager.get_access_token()

        if token:
            from ..services.api_client import ApiClient
            api_url = self.config.api_base_url()
            api_client = ApiClient(api_url, preprod_key=self.config.api_preprod_key())
            result = api_client.get_campaigns(token)
            if result is not None:
                online_campaigns = result
            else:
                self._set_status(f"Warning: {api_client.last_error}", WARNING)

        # Merge with local
        self._campaigns = self.merger.merge(online_campaigns)

        # Update table
        self._update_table()
        self._update_buttons()

        if not self._campaigns:
            self._set_status(t("campaign_explorer.no_campaigns"), SECONDARY)
        else:
            self._set_status(t("campaign_explorer.campaign_count", count=len(self._campaigns)), SECONDARY)

    def _update_table(self) -> None:
        """Update treeview with campaigns."""
        # Clear existing items
        for item in self.tree.get_children():
            self.tree.delete(item)

        # Add campaigns
        for i, camp in enumerate(self._campaigns):
            turn_display = str(camp.local_turn) if camp.local_turn else "-"
            date_display = camp.updated_at[:10] if camp.updated_at else "-"

            self.tree.insert(
                "",
                END,
                iid=str(i),
                values=(camp.name, turn_display, camp.source, date_display),
            )

    def _on_select(self, event) -> None:
        """Handle campaign selection."""
        selection = self.tree.selection()
        if not selection:
            self._selected_campaign = None
            self._update_detail_panel(None)
            self._update_buttons()
            return

        idx = int(selection[0])
        self._selected_campaign = self._campaigns[idx]
        self._update_detail_panel(self._selected_campaign)
        self._update_buttons()

    def _update_detail_panel(self, camp: MergedCampaign) -> None:
        """Update detail panel with campaign info."""
        if camp is None:
            self.detail_name.configure(text="-")
            self.detail_source.configure(text="-")
            self.detail_local_turn.configure(text="-")
            self.detail_online_turn.configure(text="-")
            self.detail_server_id.configure(text="-")
            self.detail_public.configure(text="-")
            return

        self.detail_name.configure(text=camp.name)
        self.detail_source.configure(text=camp.source)
        self.detail_local_turn.configure(
            text=str(camp.local_turn) if camp.local_turn else "-"
        )
        self.detail_online_turn.configure(
            text=str(camp.online_turn) if camp.online_turn else "-"
        )
        self.detail_server_id.configure(text=camp.server_id or "-")
        self.detail_public.configure(text=t("common.yes") if camp.is_public else t("common.no"))

    def _update_buttons(self) -> None:
        """Update button states based on selection."""
        camp = self._selected_campaign

        # Publish: enabled if local data exists (Local-only or Both)
        if camp and camp.db_path:
            self.publish_btn.configure(state=NORMAL)
        else:
            self.publish_btn.configure(state=DISABLED)

        # Load In-Game: enabled if local data exists
        if camp and camp.db_path:
            self.ph_load_btn.configure(state=NORMAL)
        else:
            self.ph_load_btn.configure(state=DISABLED)

    def _on_publish(self) -> None:
        """Handle publish button click."""
        camp = self._selected_campaign
        if not camp or not camp.db_path:
            self._set_status(t("campaign_explorer.no_selected"), WARNING)
            return

        # Confirmation using custom dialog (returns bool)
        is_update = camp.server_id is not None
        confirmed = confirm_publish(
            parent=self,
            campaign_name=camp.name,
            turn=camp.local_turn,
            is_update=is_update,
        )

        if not confirmed:
            self._set_status(t("campaign_explorer.publish_cancelled"), SECONDARY)
            return

        action = "update" if is_update else "publish"
        self._do_publish(camp, action)

    def _do_publish(self, camp: MergedCampaign, action: str) -> None:
        """Execute publish operation with error handling."""
        try:
            self._set_status(t("campaign_explorer.publishing"), INFO)
            self.update_idletasks()

            # Get API client
            token = self.session_manager.get_access_token()
            if not token:
                self._set_status(t("campaign_explorer.not_authenticated"), DANGER)
                Messagebox.show_error(
                    title=t("campaign_explorer.publish_failed_title"),
                    message=t("campaign_explorer.publish_failed_auth"),
                    parent=self,
                )
                return

            from ..services.api_client import ApiClient
            api_url = self.config.api_base_url()
            api_client = ApiClient(api_url, preprod_key=self.config.api_preprod_key())

            server_id = camp.server_id

            # Create campaign if needed, sync, and handle stale server_id
            server_id, sync_result = self._create_and_sync(
                api_client, token, camp, server_id
            )

            if sync_result is None:
                # Creation failed, error already shown
                return

            # Handle stale server_id: 404 means campaign no longer exists on server
            if not sync_result.success and self._is_not_found_error(sync_result.error):
                if camp.server_id:
                    # Clear stale server_id and retry with new campaign
                    self._set_status(t("campaign_explorer.stale_server_id"), WARNING)
                    self.update_idletasks()
                    self.sync_manager.write_server_id(camp.db_path, "")

                    server_id, sync_result = self._create_and_sync(
                        api_client, token, camp, None  # Force new creation
                    )

                    if sync_result is None:
                        return

            if sync_result.success:
                status_msg = sync_result.status or "success"
                warnings = sync_result.warnings

                if warnings:
                    self._set_status(t("campaign_explorer.published_warnings_status", warnings=", ".join(warnings)), WARNING)
                    Messagebox.show_warning(
                        title=t("campaign_explorer.published_warnings_title"),
                        message=t(
                            "campaign_explorer.published_warnings_message",
                            status=status_msg,
                            warnings="\n".join(f"- {w}" for w in warnings)
                        ),
                        parent=self,
                    )
                else:
                    self._set_status(t("campaign_explorer.published_status", status=status_msg), SUCCESS)
                    Messagebox.ok(
                        title=t("campaign_explorer.published_title"),
                        message=t(
                            "campaign_explorer.published_message",
                            status=status_msg,
                            turn=sync_result.uploaded_turn
                        ),
                        parent=self,
                    )

                # Refresh list
                self._refresh_campaigns()
            else:
                self._set_status(f"Error: {sync_result.error}", DANGER)
                Messagebox.show_error(
                    title=t("campaign_explorer.publish_failed_title"),
                    message=t("campaign_explorer.publish_failed_upload", error=sync_result.error),
                    parent=self,
                )

        except Exception as e:
            self._set_status(f"Error: {str(e)}", DANGER)
            Messagebox.show_error(
                title=t("campaign_explorer.publish_failed_title"),
                message=t("campaign_explorer.publish_failed_unexpected", error=str(e)),
                parent=self,
            )

    def _is_not_found_error(self, error: str) -> bool:
        """Check if error indicates campaign not found (404)."""
        if not error:
            return False
        error_lower = error.lower()
        return "not found" in error_lower or "404" in error_lower

    def _create_and_sync(
        self,
        api_client,
        token: str,
        camp: MergedCampaign,
        server_id: str,
    ):
        """Create campaign if needed and sync snapshot.

        Args:
            api_client: ApiClient instance.
            token: Access token.
            camp: Campaign to publish.
            server_id: Existing server ID or None to create new.

        Returns:
            Tuple of (server_id, SyncResult) or (None, None) on creation failure.
        """
        from ..services.api_client import SyncResult

        # If no server_id, create campaign first
        if not server_id:
            self._set_status(t("campaign_explorer.creating_campaign"), INFO)
            self.update_idletasks()

            campaign_info = api_client.create_campaign(
                token,
                name=camp.local_id,
                game_version="WH3",
            )
            if not campaign_info:
                self._set_status(f"Error: {api_client.last_error}", DANGER)
                Messagebox.show_error(
                    title=t("campaign_explorer.publish_failed_title"),
                    message=t("campaign_explorer.publish_failed_create", error=api_client.last_error),
                    parent=self,
                )
                return None, None

            server_id = campaign_info.id

            # Store server_id in local database
            self._set_status(t("campaign_explorer.saving_server_id"), INFO)
            self.update_idletasks()

            if not self.sync_manager.write_server_id(camp.db_path, server_id):
                self._set_status(f"Warning: {self.sync_manager.last_error}", WARNING)
                Messagebox.show_warning(
                    title=t("campaign_explorer.warning_title"),
                    message=t("campaign_explorer.warning_server_id", error=self.sync_manager.last_error),
                    parent=self,
                )

        # Upload snapshot
        self._set_status(t("campaign_explorer.uploading_snapshot"), INFO)
        self.update_idletasks()

        content_hash = self.db_reader.compute_content_hash(camp.db_path)
        sync_result = api_client.sync_campaign(
            token, server_id, camp.db_path, content_hash
        )

        return server_id, sync_result

    def _on_load_ingame(self) -> None:
        """Handle Load In-Game button - redirect to Campaigns view."""
        # Navigate to Campaigns view
        parent = self.winfo_toplevel()
        if hasattr(parent, "main_window"):
            parent.main_window._on_nav_click("campaigns")

    # -------------------------------------------------------------------------
    # Public Campaigns Methods
    # -------------------------------------------------------------------------

    def _on_tab_changed(self, event) -> None:
        """Handle tab switch - refresh public campaigns when selected."""
        selected_idx = self.notebook.index("current")
        if selected_idx == 1:  # Public Campaigns tab
            if not self._public_loaded:
                self._refresh_public_campaigns()
            self._update_buttons_for_tab()
        else:
            self._update_buttons_for_tab()

    def _on_refresh_click(self) -> None:
        """Handle refresh button - refresh current tab's data."""
        selected_idx = self.notebook.index("current")
        if selected_idx == 0:
            self._refresh_campaigns()
        else:
            self._refresh_public_campaigns()

    def _update_buttons_for_tab(self) -> None:
        """Update button visibility based on current tab."""
        selected_idx = self.notebook.index("current")
        is_public_tab = selected_idx == 1

        # Show/hide buttons based on tab
        if is_public_tab:
            self.publish_btn.pack_forget()
            self.ph_load_btn.pack_forget()
            self.download_btn.pack(side=LEFT, padx=(0, 5), after=self.refresh_btn)
            self.view_map_btn.pack(side=LEFT, padx=(0, 5), after=self.download_btn)
            self._update_public_buttons()
        else:
            self.download_btn.pack_forget()
            self.view_map_btn.pack_forget()
            self.publish_btn.pack(side=LEFT, padx=(0, 5), after=self.refresh_btn)
            self.ph_load_btn.pack(side=LEFT, padx=(0, 5))
            self._update_buttons()

    def _refresh_public_campaigns(self) -> None:
        """Refresh public campaigns list from server."""
        self._set_status(t("campaign_explorer.loading_public"), INFO)
        self.update_idletasks()

        api_url = self.config.api_base_url()
        api_client = ApiClient(api_url, preprod_key=self.config.api_preprod_key())

        result = api_client.get_public_campaigns()
        if result is not None:
            self._public_campaigns = result
            self._public_loaded = True
            self._update_public_table()

            if not self._public_campaigns:
                self._set_status(t("campaign_explorer.no_public"), SECONDARY)
            else:
                self._set_status(
                    t("campaign_explorer.public_count", count=len(self._public_campaigns)), SECONDARY
                )
        else:
            self._set_status(f"Error: {api_client.last_error}", DANGER)

    def _update_public_table(self) -> None:
        """Update public campaigns treeview."""
        # Clear existing items
        for item in self.public_tree.get_children():
            self.public_tree.delete(item)

        # Add campaigns
        for i, camp in enumerate(self._public_campaigns):
            date_display = camp.updated_at[:10] if camp.updated_at else "-"
            # Simplify author email display
            author_display = camp.author_email.split("@")[0] if camp.author_email else "-"

            self.public_tree.insert(
                "",
                END,
                iid=str(i),
                values=(camp.name, author_display, camp.turn_count, date_display),
            )

    def _on_public_select(self, event) -> None:
        """Handle public campaign selection."""
        selection = self.public_tree.selection()
        if not selection:
            self._selected_public = None
            self._update_public_detail_panel(None)
            self._update_public_buttons()
            return

        idx = int(selection[0])
        self._selected_public = self._public_campaigns[idx]
        self._update_public_detail_panel(self._selected_public)
        self._update_public_buttons()

    def _update_public_detail_panel(self, camp: PublicCampaignInfo) -> None:
        """Update detail panel for public campaign."""
        if camp is None:
            self.detail_name.configure(text="-")
            self.detail_source.configure(text="-")
            self.detail_local_turn.configure(text="-")
            self.detail_online_turn.configure(text="-")
            self.detail_server_id.configure(text="-")
            self.detail_public.configure(text="-")
            return

        self.detail_name.configure(text=camp.name)
        self.detail_source.configure(text=t("campaign_explorer.source_public"))
        self.detail_local_turn.configure(text="-")
        self.detail_online_turn.configure(text=str(camp.turn_count))
        self.detail_server_id.configure(text=camp.share_code)
        self.detail_public.configure(text=t("common.yes"))

    def _update_public_buttons(self) -> None:
        """Update button states for public campaigns."""
        camp = self._selected_public

        # Download: enabled if public campaign selected
        if camp:
            self.download_btn.configure(state=NORMAL)
        else:
            self.download_btn.configure(state=DISABLED)

        # View Map: enabled if campaign has map_url
        if camp and camp.map_url:
            self.view_map_btn.configure(state=NORMAL)
        else:
            self.view_map_btn.configure(state=DISABLED)

    def _on_view_map(self) -> None:
        """Open campaign map URL in browser."""
        camp = self._selected_public
        if not camp or not camp.map_url:
            self._set_status(t("campaign_explorer.no_map_url"), WARNING)
            return

        try:
            webbrowser.open(camp.map_url)
            self._set_status(t("campaign_explorer.opening_map"), INFO)
        except Exception as e:
            self._set_status(f"Error: {str(e)}", DANGER)

    def _on_download_snapshot(self) -> None:
        """Handle download snapshot button click."""
        camp = self._selected_public
        if not camp:
            self._set_status(t("campaign_explorer.no_selected"), WARNING)
            return

        # Get available turns
        self._set_status(t("campaign_explorer.fetching_turns"), INFO)
        self.update_idletasks()

        api_url = self.config.api_base_url()
        api_client = ApiClient(api_url, preprod_key=self.config.api_preprod_key())

        turns_data = api_client.get_public_turns(camp.share_code)
        if turns_data is None:
            self._set_status(f"Error: {api_client.last_error}", DANGER)
            Messagebox.show_error(
                title=t("campaign_explorer.download_failed_title"),
                message=t("campaign_explorer.download_failed_turns", error=api_client.last_error),
                parent=self,
            )
            return

        turns = turns_data.get("turns", [])
        latest = turns_data.get("latest")

        if not turns:
            self._set_status(t("campaign_explorer.no_snapshots_status"), WARNING)
            Messagebox.show_warning(
                title=t("campaign_explorer.no_snapshots_title"),
                message=t("campaign_explorer.no_snapshots_message"),
                parent=self,
            )
            return

        # Show download dialog
        selected_turn = select_download_turn(
            parent=self,
            campaign_name=camp.name,
            author=camp.author_email,
            turns=turns,
            latest_turn=latest,
        )

        if selected_turn is None:
            self._set_status(t("campaign_explorer.download_cancelled"), SECONDARY)
            return

        # Execute download
        self._do_download(camp, selected_turn, api_client)

    def _do_download(
        self, camp: PublicCampaignInfo, turn: int, api_client: ApiClient
    ) -> None:
        """Execute snapshot download."""
        self._set_status(t("campaign_explorer.downloading_turn", turn=turn), INFO)
        self.update_idletasks()

        # Build filename: {author}_{name}_turn{N}.db
        author_part = camp.author_email.split("@")[0] if camp.author_email else "unknown"
        # Sanitize for filename
        author_part = "".join(c if c.isalnum() or c in "-_" else "_" for c in author_part)
        name_part = "".join(c if c.isalnum() or c in "-_" else "_" for c in camp.name)
        filename = f"{author_part}_{name_part}_turn{turn}.db"

        dest_path = self.config.database_dir / filename

        result = api_client.download_public_snapshot(camp.share_code, turn, dest_path)

        if result.success:
            self._set_status(t("campaign_explorer.downloaded_status", filename=filename), SUCCESS)
            Messagebox.ok(
                title=t("campaign_explorer.download_complete_title"),
                message=t(
                    "campaign_explorer.download_complete_message",
                    filename=filename,
                    location=str(dest_path.parent)
                ),
                parent=self,
            )
        elif "rate limit" in (result.error or "").lower():
            self._set_status(t("campaign_explorer.rate_limited_status"), WARNING)
            Messagebox.show_warning(
                title=t("campaign_explorer.rate_limited_title"),
                message=t("campaign_explorer.rate_limited_message"),
                parent=self,
            )
        else:
            self._set_status(f"Error: {result.error}", DANGER)
            Messagebox.show_error(
                title=t("campaign_explorer.download_failed_title"),
                message=t("campaign_explorer.download_failed_snapshot", error=result.error),
                parent=self,
            )
