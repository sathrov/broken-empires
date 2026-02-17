"""DEPRECATED — replaced by whatif_view.py (2026-02-15).

Share My Live Campaign view for automatic upload control.
No longer imported or referenced. Kept for reference only.
"""

import webbrowser

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from ..services.live_upload_manager import LiveUploadManager, LiveUploadState, LiveUploadStatus
from ..services.session_manager import SessionManager


from ..constants import MODE_DEV
from ..i18n import t


class ShareLiveView(ttk.Frame):
    """Share My Live Campaign view.

    Provides one-click live campaign sharing with status display.
    """

    def __init__(
        self,
        parent,
        config,
        mode: str,
        session_manager: SessionManager,
        live_upload_manager: LiveUploadManager,
    ):
        """Initialize share live view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (MODE_DEV or MODE_RELEASE).
            session_manager: Session manager for auth state.
            live_upload_manager: Live upload manager instance.
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode
        self.session_manager = session_manager
        self.live_manager = live_upload_manager

        self._create_widgets()
        self._update_view()

        # Subscribe to live manager updates
        self.live_manager.add_callback(self._on_status_change)

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Header section
        self._create_header()

        # Auth guard - shown when not logged in
        self._create_auth_guard()

        # Main content - shown when logged in
        self._content_frame = ttk.Frame(self)

        # Status card
        self._create_status_card()

        # Primary actions
        self._create_actions()

        # Info panel
        self._create_info_panel()

    def _create_header(self) -> None:
        """Create header section."""
        title = ttk.Label(
            self,
            text=t("share.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 6))

        subtitle = ttk.Label(
            self,
            text=t("share.subtitle"),
            font=("Helvetica", 11),
        )
        subtitle.pack(anchor=W, pady=(0, 10))

        description = ttk.Label(
            self,
            text=t("share.description"),
            font=("Helvetica", 11),
            wraplength=600,
            justify=LEFT,
        )
        description.pack(anchor=W, pady=(0, 20))

    def _create_auth_guard(self) -> None:
        """Create auth guard panel (shown when not logged in)."""
        self._auth_frame = ttk.Frame(self)

        guard_card = ttk.LabelFrame(self._auth_frame, text=t("share.auth_required_frame"))
        guard_card.pack(fill=X, pady=20, padx=5)

        inner = ttk.Frame(guard_card, padding=20)
        inner.pack(fill=X)

        ttk.Label(
            inner,
            text=t("share.auth_required_message"),
            font=("Helvetica", 11),
        ).pack(pady=(0, 15))

        ttk.Button(
            inner,
            text=t("common.go_to_account"),
            command=self._navigate_to_account,
            bootstyle=PRIMARY,
            width=20,
        ).pack()

    def _create_status_card(self) -> None:
        """Create status card section."""
        status_frame = ttk.LabelFrame(self._content_frame, text=t("share.status_frame"))
        status_frame.pack(fill=X, pady=(0, 15), padx=5)

        inner = ttk.Frame(status_frame, padding=15)
        inner.pack(fill=X)

        # Status row
        status_row = ttk.Frame(inner)
        status_row.pack(fill=X, pady=3)
        ttk.Label(status_row, text=t("share.status_label"), width=15).pack(side=LEFT)
        self._status_label = ttk.Label(
            status_row,
            text=t("share.status_paused"),
            font=("Helvetica", 11, "bold"),
        )
        self._status_label.pack(side=LEFT)

        # Last upload row
        upload_row = ttk.Frame(inner)
        upload_row.pack(fill=X, pady=3)
        ttk.Label(upload_row, text=t("share.last_upload_label"), width=15).pack(side=LEFT)
        self._last_upload_label = ttk.Label(upload_row, text="-")
        self._last_upload_label.pack(side=LEFT)

        # Campaign row
        campaign_row = ttk.Frame(inner)
        campaign_row.pack(fill=X, pady=3)
        ttk.Label(campaign_row, text=t("share.campaign_label"), width=15).pack(side=LEFT)
        self._campaign_label = ttk.Label(campaign_row, text="-")
        self._campaign_label.pack(side=LEFT)

        # Share code row
        share_row = ttk.Frame(inner)
        share_row.pack(fill=X, pady=3)
        ttk.Label(share_row, text=t("share.share_code_label"), width=15).pack(side=LEFT)
        self._share_code_label = ttk.Label(share_row, text="-", font=("Consolas", 10))
        self._share_code_label.pack(side=LEFT, padx=(0, 10))

        self._copy_btn = ttk.Button(
            share_row,
            text=t("common.copy"),
            command=self._copy_share_code,
            bootstyle=SECONDARY,
            width=8,
        )
        self._copy_btn.pack(side=LEFT)

        # Web link row
        link_row = ttk.Frame(inner)
        link_row.pack(fill=X, pady=(10, 0))
        self._web_link_btn = ttk.Button(
            link_row,
            text=t("share.open_on_website"),
            command=self._open_on_website,
            bootstyle=INFO,
        )
        self._web_link_btn.pack(side=LEFT)

        # Error message (hidden by default)
        self._error_label = ttk.Label(
            inner,
            text="",
            bootstyle=DANGER,
            wraplength=500,
        )
        self._error_label.pack(fill=X, pady=(10, 0))

    def _create_actions(self) -> None:
        """Create primary actions section."""
        actions_frame = ttk.Frame(self._content_frame)
        actions_frame.pack(fill=X, pady=(0, 15), padx=5)

        self._start_btn = ttk.Button(
            actions_frame,
            text=t("share.start_sharing"),
            command=self._on_start,
            bootstyle=SUCCESS,
            width=18,
        )
        self._start_btn.pack(side=LEFT, padx=(0, 10))

        self._stop_btn = ttk.Button(
            actions_frame,
            text=t("share.stop_sharing"),
            command=self._on_stop,
            bootstyle=DANGER,
            width=18,
        )
        self._stop_btn.pack(side=LEFT)

    def _create_info_panel(self) -> None:
        """Create info panel section."""
        info_frame = ttk.LabelFrame(self._content_frame, text=t("share.saved_campaigns_frame"))
        info_frame.pack(fill=X, pady=(0, 15), padx=5)

        inner = ttk.Frame(info_frame, padding=15)
        inner.pack(fill=X)

        ttk.Label(
            inner,
            text=t("share.saved_campaigns_hint"),
            bootstyle=SECONDARY,
        ).pack(anchor=W, pady=(0, 10))

        ttk.Button(
            inner,
            text=t("share.open_dashboard"),
            command=self._open_dashboard,
            bootstyle=SECONDARY,
        ).pack(anchor=W)

    def _update_view(self) -> None:
        """Update view based on auth and upload state."""
        if not self.session_manager.is_logged_in():
            self._show_auth_guard()
        else:
            self._show_content()
            self._update_status_display(self.live_manager.get_status())

    def _show_auth_guard(self) -> None:
        """Show auth guard, hide content."""
        self._content_frame.pack_forget()
        self._auth_frame.pack(fill=BOTH, expand=True)

    def _show_content(self) -> None:
        """Show content, hide auth guard."""
        self._auth_frame.pack_forget()
        self._content_frame.pack(fill=BOTH, expand=True)

    def _update_status_display(self, status: LiveUploadStatus) -> None:
        """Update status display from LiveUploadStatus.

        Args:
            status: Current status from LiveUploadManager.
        """
        # Status label
        state = status.state
        if state == LiveUploadState.ACTIVE:
            self._status_label.configure(text=t("share.status_active"), bootstyle=SUCCESS)
        elif state == LiveUploadState.UPLOADING:
            self._status_label.configure(text=t("share.status_uploading"), bootstyle=INFO)
        elif state == LiveUploadState.STARTING:
            self._status_label.configure(text=t("share.status_starting"), bootstyle=INFO)
        elif state == LiveUploadState.ERROR:
            self._status_label.configure(text=t("share.status_error"), bootstyle=DANGER)
        else:
            self._status_label.configure(text=t("share.status_paused"), bootstyle=SECONDARY)

        # Last upload
        if status.last_upload_time and status.last_upload_turn:
            time_str = status.last_upload_time.strftime("%H:%M:%S")
            self._last_upload_label.configure(
                text=t("share.last_upload_turn", turn=status.last_upload_turn, time=time_str)
            )
        else:
            self._last_upload_label.configure(text=t("share.no_upload_yet"))

        # Campaign info
        if status.campaign_name:
            self._campaign_label.configure(text=status.campaign_name)
        else:
            self._campaign_label.configure(text="-")

        # Share code
        if status.share_code:
            self._share_code_label.configure(text=status.share_code)
            self._copy_btn.configure(state=NORMAL)
            self._web_link_btn.configure(state=NORMAL)
        else:
            self._share_code_label.configure(text="-")
            self._copy_btn.configure(state=DISABLED)
            self._web_link_btn.configure(state=DISABLED)

        # Error message
        if status.error_message:
            self._error_label.configure(text=status.error_message)
        else:
            self._error_label.configure(text="")

        # Button states
        is_active = self.live_manager.is_active()
        self._start_btn.configure(state=DISABLED if is_active else NORMAL)
        self._stop_btn.configure(state=NORMAL if is_active else DISABLED)

    def _on_status_change(self, status: LiveUploadStatus) -> None:
        """Handle status change callback from LiveUploadManager.

        Args:
            status: New status.
        """
        # Schedule UI update on main thread
        self.after(0, lambda: self._update_status_display(status))

    def _on_start(self) -> None:
        """Handle start sharing button click."""
        self._error_label.configure(text="")
        self._status_label.configure(text=t("share.status_starting"), bootstyle=INFO)
        self._start_btn.configure(state=DISABLED)
        self.update_idletasks()

        # Start on next tick to allow UI update
        self.after(100, self._do_start)

    def _do_start(self) -> None:
        """Perform start operation."""
        success = self.live_manager.start()
        if not success:
            status = self.live_manager.get_status()
            self._update_status_display(status)

    def _on_stop(self) -> None:
        """Handle stop sharing button click."""
        self.live_manager.stop(stop_watcher=True)

    def _copy_share_code(self) -> None:
        """Copy share code to clipboard."""
        status = self.live_manager.get_status()
        if status.share_code:
            self.clipboard_clear()
            self.clipboard_append(status.share_code)
            # Brief visual feedback
            self._copy_btn.configure(text=t("common.copied"))
            self.after(1500, lambda: self._copy_btn.configure(text=t("common.copy")))

    def _get_web_base_url(self) -> str:
        """Get web frontend base URL based on mode."""
        return self.config.web_base_url()

    def _open_on_website(self) -> None:
        """Open campaign on website."""
        status = self.live_manager.get_status()
        if status.share_code:
            base_url = self._get_web_base_url()
            url = f"{base_url}/share/{status.share_code}"
            webbrowser.open(url)

    def _open_dashboard(self) -> None:
        """Open web dashboard."""
        base_url = self._get_web_base_url()
        webbrowser.open(f"{base_url}/dashboard")

    def _navigate_to_account(self) -> None:
        """Navigate to account view."""
        # Access main window through root
        if hasattr(self.winfo_toplevel(), "main_window"):
            self.winfo_toplevel().main_window._on_nav_click("account")

    def destroy(self) -> None:
        """Clean up when view is destroyed."""
        # Remove callback
        self.live_manager.remove_callback(self._on_status_change)
        super().destroy()
