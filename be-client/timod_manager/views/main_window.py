"""Main window with navigation sidebar."""

from pathlib import Path

import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from PIL import Image, ImageTk

from ..constants import APP_NAME, MODE_DEV, NAV_ITEMS, TIMOD_VERSION
from ..i18n import t
from ..services.api_client import ApiClient
from ..services.cli_wrapper import DatabaseScanner, PipelineCLI
from ..services.custom_campaign_manager import CustomCampaignManager
from ..services.live_upload_manager import LiveUploadManager
from ..services.session_manager import SessionManager
from ..services.sync_manager import SyncManager
from ..services.update_manager import UpdateManager, UpdateState
from .account_view import AccountView
from .campaign_explorer_view import CampaignExplorerView
from .campaigns_view import CampaignsView
from .components.footer_status import FooterStatus
from .components.update_dialogs import UpdateProgressDialog, show_update_available
from .explorer_view import ExplorerView
from .settings_view import SettingsView
from .status_view import StatusView
from .whatif_view import WhatIfView


class MainWindow:
    """Main application window with sidebar navigation."""

    def __init__(self, root: ttk.Window, mode: str, config, post_update: bool = False):
        """Initialize main window.

        Args:
            root: The ttkbootstrap Window instance.
            mode: Application mode (MODE_DEV or MODE_RELEASE).
            config: Application configuration instance.
            post_update: If True, cleanup after auto-update and show message.
        """
        self.root = root
        self.mode = mode
        self.config = config
        self.post_update = post_update
        self.current_view = None
        self.current_view_widget = None

        # Initialize API client and session manager
        self._init_session()

        self._setup_window()
        self._create_layout()
        self._create_sidebar()
        self._create_content_area()
        self._create_footer()

        # Try to restore session
        self._restore_session()

        # Store reference on root for view navigation
        self.root.main_window = self

        # Set tk_root for live upload manager (needed for polling)
        self.live_upload_manager.tk_root = self.root

        # Set tk_root for update manager
        self.update_manager.tk_root = self.root

        # Auto-detect game root if not configured (first-run helper)
        self._detect_game_root_if_needed()

        # Show warning if game exe was not found during config load
        if getattr(self.config, "exe_not_found", False):
            self.footer.show_temporary_message(
                t("app.exe_not_found_warning"),
                duration_ms=15000,
                bootstyle=WARNING,
            )

        # Auto-select first view on launch
        self._on_nav_click("whatif")

        # Post-update handling or deferred update check
        if self.post_update:
            self._handle_post_update()
        else:
            self.root.after(1000, self._check_for_update)

    def _init_session(self) -> None:
        """Initialize API client, session manager, and live upload manager."""
        api_url = self.config.api_base_url()
        preprod_key = self.config.api_preprod_key()
        self.api_client = ApiClient(api_url, timeout=self.config.api_timeout, preprod_key=preprod_key)
        self.session_manager = SessionManager(self.api_client)

        # Set callback for session changes
        self.session_manager.set_session_change_callback(self._on_session_change)

        # Initialize live upload manager (singleton)
        self.cli = PipelineCLI(self.config.project_root)
        self.scanner = DatabaseScanner(self.config.database_dir)
        self.sync_manager = SyncManager()

        self.live_upload_manager = LiveUploadManager(
            api_client=self.api_client,
            session_manager=self.session_manager,
            cli=self.cli,
            scanner=self.scanner,
            sync_manager=self.sync_manager,
            tk_root=None,  # Set after root is available
        )

        # Initialize custom campaign manager (singleton)
        self.custom_campaign_manager = CustomCampaignManager(
            api_client=self.api_client,
            cli=self.cli,
            database_dir=self.config.database_dir,
        )

        # Initialize update manager
        self.update_manager = UpdateManager(
            api_client=self.api_client,
            config=self.config,
            tk_root=None,  # Set after root is available
        )

    def _restore_session(self) -> None:
        """Try to restore session from file."""
        self.session_manager.load_session()

    def _on_session_change(self, logged_in: bool, display_name: str = None) -> None:
        """Handle session state changes.

        Args:
            logged_in: Whether user is now logged in.
            display_name: Username if logged in.
        """
        if hasattr(self, "footer"):
            self.footer.update_status(logged_in, display_name)

    def _setup_window(self) -> None:
        """Configure window title and properties."""
        if TIMOD_VERSION is not None:
            version_part = f" {t('app.version_format', version=TIMOD_VERSION)}"
        else:
            version_part = f" {t('app.version_unknown')}"

        if self.mode == MODE_DEV:
            title = f"{t('app.name')}{version_part} [DEV]"
        else:
            title = f"{t('app.name')}{version_part}"
        self.root.title(title)

        # Set window icon (.ico for reliable Windows support)
        assets_dir = Path(__file__).parent.parent / "assets"
        ico_path = assets_dir / "icon.ico"
        if ico_path.exists():
            self.root.iconbitmap(str(ico_path))

        # Ensure child processes are killed on window close
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _on_close(self) -> None:
        """Handle window close: stop watcher and destroy window."""
        if self.cli.is_running():
            self.cli.stop_watcher()
        self.root.destroy()

    def _create_layout(self) -> None:
        """Create main layout with sidebar, content area, and footer."""
        self.root.columnconfigure(1, weight=1)
        self.root.rowconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=0)  # Footer row

        # Sidebar frame (spans both rows)
        self.sidebar = ttk.Frame(self.root, padding=10, width=200)
        self.sidebar.grid(row=0, column=0, rowspan=2, sticky=NSEW)
        self.sidebar.grid_propagate(False)

        # Content frame
        self.content = ttk.Frame(self.root, padding=0)
        self.content.grid(row=0, column=1, sticky=NSEW)
        self.content.columnconfigure(0, weight=1)
        self.content.rowconfigure(0, weight=1)

        # Footer frame
        self.footer_frame = ttk.Frame(self.root)
        self.footer_frame.grid(row=1, column=1, sticky=EW)

    def _create_sidebar(self) -> None:
        """Create navigation sidebar with buttons."""
        # App banner in sidebar
        assets_dir = Path(__file__).parent.parent / "assets"
        banner_path = assets_dir / "be_banner_transparent.png"
        if banner_path.exists():
            banner_img = Image.open(banner_path)
            # Resize to 180px width, maintain aspect ratio
            aspect_ratio = banner_img.height / banner_img.width
            new_width = 180
            new_height = int(new_width * aspect_ratio)
            banner_img = banner_img.resize((new_width, new_height), Image.Resampling.LANCZOS)
            banner_photo = ImageTk.PhotoImage(banner_img)
            # Keep reference to prevent garbage collection
            self._banner_img = banner_photo
            banner_label = ttk.Label(self.sidebar, image=banner_photo)
            banner_label.pack(pady=(0, 20))
        else:
            # Fallback to text if banner not found
            title_label = ttk.Label(
                self.sidebar,
                text=t("app.name"),
                font=("Helvetica", 14, "bold"),
            )
            title_label.pack(pady=(0, 20))

        # Navigation buttons
        self.nav_buttons = {}
        for label_key, view_name, dev_only in NAV_ITEMS:
            # Hide dev-only items in RELEASE mode
            if dev_only and self.mode != MODE_DEV:
                continue

            btn = ttk.Button(
                self.sidebar,
                text=t(label_key),
                width=20,
                command=lambda v=view_name: self._on_nav_click(v),
                bootstyle=SECONDARY,
            )
            btn.pack(pady=5)
            self.nav_buttons[view_name] = btn

        # Version info at sidebar bottom (always visible)
        if TIMOD_VERSION is not None:
            version_text = t("app.version_format", version=TIMOD_VERSION)
        else:
            version_text = t("app.version_unknown")
        version_label = ttk.Label(
            self.sidebar,
            text=version_text,
            font=("Helvetica", 9),
        )
        version_label.pack(side=BOTTOM, pady=(0, 2))

        game_compat_label = ttk.Label(
            self.sidebar,
            text=t("app.game_compat", version=self.config.game_compat),
            font=("Helvetica", 9),
            bootstyle=SECONDARY,
        )
        game_compat_label.pack(side=BOTTOM, pady=(0, 2))

        # Mode indicator at bottom (DEV mode only)
        if self.mode == MODE_DEV:
            mode_label = ttk.Label(
                self.sidebar,
                text=t("app.mode_label", mode=self.mode),
                font=("Helvetica", 9),
                bootstyle=INFO,
            )
            mode_label.pack(side=BOTTOM, pady=(0, 2))

    def _create_content_area(self) -> None:
        """Create empty content area (views loaded on demand)."""
        pass

    def _create_footer(self) -> None:
        """Create footer with login status and live upload indicator."""
        self.footer = FooterStatus(
            self.footer_frame,
            on_logout=self._on_footer_logout,
            live_upload_manager=self.live_upload_manager,
            on_live_click=self._on_footer_live_click,
        )
        self.footer.pack(fill=X)

    def _on_footer_live_click(self) -> None:
        """Handle click on live indicator in footer."""
        self._on_nav_click("whatif")

    def _on_footer_logout(self) -> None:
        """Handle logout from footer button."""
        self.session_manager.logout()
        # If currently on account view, refresh it
        if self.current_view == "account" and self.current_view_widget:
            self.current_view_widget._update_view()

    # -------------------------------------------------------------------------
    # Auto-Update Methods
    # -------------------------------------------------------------------------

    def _check_for_update(self) -> None:
        """Deferred update check on startup. Silent on failure."""
        self.update_manager.check_for_update()
        status = self.update_manager.get_status()

        if status.state == UpdateState.UPDATE_AVAILABLE:
            current = self.config.installed_timod_version or 0
            wants_update = show_update_available(
                parent=self.root,
                current_version=current,
                server_info=status.server_info,
            )
            if wants_update:
                self._start_update()

    def _start_update(self) -> None:
        """Start the download + apply flow with progress dialog."""
        server_info = self.update_manager._server_info
        if server_info is None:
            return

        # Create progress dialog (non-modal grab to prevent main window interaction)
        self._update_dialog = UpdateProgressDialog(
            self.root, version=server_info.latest_version
        )

        # Register callback for status updates
        self.update_manager.add_callback(self._on_update_status_change)

        # Start download
        self.update_manager.start_download()

        # Wait for dialog to close
        self._update_dialog.wait_window()

        # Cleanup callback
        self.update_manager.remove_callback(self._on_update_status_change)

        # Handle result
        if self._update_dialog.result == "restart":
            self.update_manager.restart_app()

    def _on_update_status_change(self, status) -> None:
        """Handle update status changes from UpdateManager.

        Drives the progress dialog display based on current state.

        Args:
            status: UpdateStatus from UpdateManager.
        """
        if not hasattr(self, "_update_dialog"):
            return

        dialog = self._update_dialog

        try:
            if status.state == UpdateState.DOWNLOADING:
                dialog.update_progress(status.progress_pct, "Downloading...")

            elif status.state == UpdateState.EXTRACTING:
                dialog.disable_cancel()
                dialog.update_progress(95, "Extracting...")

            elif status.state == UpdateState.READY_TO_APPLY:
                # Automatically apply (no user step here)
                dialog.update_progress(97, "Applying update...")
                self.root.after(100, self.update_manager.apply_update)

            elif status.state == UpdateState.APPLYING:
                dialog.update_progress(100, "Applying update...")

            elif status.state == UpdateState.DONE:
                message = "Update complete!"
                if status.error_message:
                    # Non-fatal warning (e.g., game_data PermissionError)
                    message = f"Update complete!\n\nNote: {status.error_message}"
                dialog.set_finished(True, message)

            elif status.state == UpdateState.ERROR:
                dialog.set_error(status.error_message or "Unknown error")

        except Exception:
            pass  # Dialog may have been destroyed

    def _handle_post_update(self) -> None:
        """Handle --post-update flag: cleanup staging, show footer message."""
        self.update_manager.cleanup_staging()

        if TIMOD_VERSION is not None:
            version_str = f"v{TIMOD_VERSION}"
        else:
            version_str = "updated"
        self.footer.show_temporary_message(
            t("app.updated_to", version=version_str), duration_ms=10000
        )

    def _detect_game_root_if_needed(self) -> None:
        """Auto-detect game root on first run if not configured.

        If game_root is missing or invalid and auto-detection finds a path,
        shows a confirmation dialog to the user.
        """
        from .components.dialogs import confirm

        game_root = self.config.game_root
        if game_root and game_root.exists():
            return  # Already configured and valid

        detected = UpdateManager.detect_game_root()
        if detected is None:
            return  # Could not auto-detect

        wants_auto = confirm(
            parent=self.root,
            title=t("app.game_detected_title"),
            message=t("app.game_detected_message", path=detected),
            confirm_text=t("app.game_detected_yes"),
            cancel_text=t("app.game_detected_no"),
        )

        if wants_auto:
            self.config.set_master("paths", "game_root", str(detected))

    def _on_nav_click(self, view_name: str) -> None:
        """Handle navigation button click.

        Args:
            view_name: Name of the view to display.
        """
        # Don't reload if already on this view
        if view_name == self.current_view:
            return

        # Update button styles
        for name, btn in self.nav_buttons.items():
            if name == view_name:
                btn.configure(bootstyle=PRIMARY)
            else:
                btn.configure(bootstyle=SECONDARY)

        # Destroy current view widget
        if self.current_view_widget is not None:
            self.current_view_widget.destroy()
            self.current_view_widget = None

        # Load new view
        self.current_view = view_name
        self.current_view_widget = self._create_view(view_name)

        if self.current_view_widget:
            self.current_view_widget.grid(row=0, column=0, sticky=NSEW)

    def _create_view(self, view_name: str) -> ttk.Frame:
        """Create view widget for given view name.

        Args:
            view_name: Name of the view to create.

        Returns:
            View widget or placeholder frame.
        """
        if view_name == "status":
            return StatusView(self.content, self.config, self.mode)

        if view_name == "whatif":
            return WhatIfView(
                self.content,
                self.config,
                self.mode,
                self.session_manager,
                self.live_upload_manager,
                self.custom_campaign_manager,
            )

        if view_name == "campaigns":
            return CampaignsView(self.content, self.config, self.mode)

        if view_name == "settings":
            return SettingsView(self.content, self.config, self.mode)

        if view_name == "explorer":
            return ExplorerView(self.content, self.config, self.mode)

        if view_name == "account":
            return AccountView(
                self.content, self.config, self.mode, self.session_manager
            )

        if view_name == "campaign_explorer":
            return CampaignExplorerView(
                self.content, self.config, self.mode, self.session_manager
            )

        # Placeholder for unimplemented views
        frame = ttk.Frame(self.content, padding=20)
        label = ttk.Label(
            frame,
            text=f"{view_name.title()} view (not implemented)",
            font=("Helvetica", 12),
        )
        label.pack(expand=True)
        return frame
