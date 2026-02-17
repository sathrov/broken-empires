"""Account view for login/logout, user info display, and connection diagnostics."""

import os
import subprocess
import time
import ttkbootstrap as ttk
from ttkbootstrap.constants import *
from pathlib import Path

from ..i18n import t
from ..services.session_manager import SessionManager


class AccountView(ttk.Frame):
    """Account management view with login/logout functionality."""

    def __init__(self, parent, config, mode: str, session_manager: SessionManager):
        """Initialize account view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (MODE_DEV or MODE_RELEASE).
            session_manager: Session manager instance.
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode
        self.session_manager = session_manager

        self._create_widgets()
        self._update_view()

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Title
        title = ttk.Label(
            self,
            text=t("account.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 20))

        # Container for login/account content (will be swapped)
        self._content_frame = ttk.Frame(self)
        self._content_frame.pack(fill=BOTH, expand=True)

        # Create both states (only one visible at a time)
        self._create_login_widgets()
        self._create_account_widgets()

    def _create_login_widgets(self) -> None:
        """Create login form widgets."""
        self._login_frame = ttk.LabelFrame(
            self._content_frame,
            text=t("account.login_frame"),
        )

        # Center the login form with padding
        inner = ttk.Frame(self._login_frame, padding=20)
        inner.pack(expand=True)

        # Username
        username_row = ttk.Frame(inner)
        username_row.pack(fill=X, pady=(0, 10))
        ttk.Label(username_row, text=t("account.username_label"), width=12).pack(side=LEFT)
        self._username_entry = ttk.Entry(username_row, width=30)
        self._username_entry.pack(side=LEFT, padx=(10, 0))

        # Password
        password_row = ttk.Frame(inner)
        password_row.pack(fill=X, pady=(0, 10))
        ttk.Label(password_row, text=t("account.password_label"), width=12).pack(side=LEFT)
        self._password_entry = ttk.Entry(password_row, width=30, show="*")
        self._password_entry.pack(side=LEFT, padx=(10, 0))

        # Remember me
        remember_row = ttk.Frame(inner)
        remember_row.pack(fill=X, pady=(0, 15))
        self._remember_var = ttk.BooleanVar(value=True)
        ttk.Checkbutton(
            remember_row,
            text=t("account.remember_me"),
            variable=self._remember_var,
            bootstyle="round-toggle",
        ).pack(side=LEFT, padx=(90, 0))

        # Error message
        self._error_label = ttk.Label(
            inner,
            text="",
            bootstyle=DANGER,
            wraplength=300,
        )
        self._error_label.pack(fill=X, pady=(0, 10))

        # Login button
        btn_row = ttk.Frame(inner)
        btn_row.pack(fill=X)
        self._login_btn = ttk.Button(
            btn_row,
            text=t("account.login_btn"),
            command=self._on_login,
            bootstyle=SUCCESS,
            width=15,
        )
        self._login_btn.pack(side=LEFT, padx=(90, 0))

        # Loading indicator (hidden by default)
        self._loading_label = ttk.Label(
            btn_row,
            text=t("account.connecting"),
            bootstyle=INFO,
        )

        # Bind Enter key to login
        self._username_entry.bind("<Return>", lambda e: self._password_entry.focus())
        self._password_entry.bind("<Return>", lambda e: self._on_login())

    def _create_account_widgets(self) -> None:
        """Create logged-in account display widgets."""
        self._account_frame = ttk.LabelFrame(
            self._content_frame,
            text=t("account.info_frame"),
        )

        inner = ttk.Frame(self._account_frame, padding=20)
        inner.pack(expand=True)

        # Display name (main label, prominent)
        name_row = ttk.Frame(inner)
        name_row.pack(fill=X, pady=(0, 5))
        self._account_display_name = ttk.Label(
            name_row,
            text="-",
            font=("Helvetica", 14, "bold"),
        )
        self._account_display_name.pack(side=LEFT)

        # User email (smaller, muted) — hidden when same as display name
        self._email_info_row = ttk.Frame(inner)
        self._email_info_row.pack(fill=X, pady=(0, 15))
        self._account_email = ttk.Label(
            self._email_info_row,
            text="-",
            font=("Helvetica", 9),
            bootstyle=SECONDARY,
        )
        self._account_email.pack(side=LEFT)

        # Success indicator
        self._success_label = ttk.Label(
            inner,
            text=t("account.success_connected"),
            bootstyle=SUCCESS,
        )
        self._success_label.pack(fill=X, pady=(0, 15))

        # Logout button
        btn_row = ttk.Frame(inner)
        btn_row.pack(fill=X)
        self._logout_btn = ttk.Button(
            btn_row,
            text=t("account.logout_btn"),
            command=self._on_logout,
            bootstyle=DANGER,
            width=15,
        )
        self._logout_btn.pack(side=LEFT)

        # --- Test Connection section ---
        self._diag_separator = ttk.Separator(inner)
        self._diag_separator.pack(fill=X, pady=(20, 15))

        self._test_conn_btn = ttk.Button(
            inner,
            text=t("account.test_connection_btn"),
            command=self._on_test_connection,
            bootstyle=INFO,
            width=20,
        )
        self._test_conn_btn.pack(anchor=W)

        # Diagnostic results frame (hidden until test is run)
        self._diag_frame = ttk.Frame(inner)
        self._diag_frame.pack(fill=X, pady=(10, 0))

        # Pre-create the 4 diagnostic result rows
        self._diag_rows = []
        for i in range(4):
            row = ttk.Frame(self._diag_frame)
            row.pack(fill=X, pady=(2, 2))

            indicator = ttk.Label(row, text="", width=3)
            indicator.pack(side=LEFT)

            label = ttk.Label(row, text="")
            label.pack(side=LEFT, padx=(5, 0))

            detail = ttk.Label(row, text="", bootstyle=SECONDARY, font=("Helvetica", 8))
            detail.pack(side=LEFT, padx=(10, 0))

            self._diag_rows.append({
                "frame": row,
                "indicator": indicator,
                "label": label,
                "detail": detail,
            })

        # Hide all rows initially
        self._clear_diagnostics()

    def _clear_diagnostics(self) -> None:
        """Hide all diagnostic result rows."""
        for row_data in self._diag_rows:
            row_data["indicator"].configure(text="")
            row_data["label"].configure(text="")
            row_data["detail"].configure(text="")

    def _set_diag_result(self, index: int, label: str, ok: bool, detail: str = "") -> None:
        """Set the result for a diagnostic row.

        Args:
            index: Row index (0-3).
            label: Check label text.
            ok: True for pass, False for fail.
            detail: Optional failure detail.
        """
        row = self._diag_rows[index]
        if ok:
            row["indicator"].configure(text=t("account.diag_ok"), bootstyle=SUCCESS)
        else:
            row["indicator"].configure(text=t("account.diag_fail"), bootstyle=DANGER)
        row["label"].configure(text=label)
        row["detail"].configure(text=detail if not ok else "")

    def _set_diag_pending(self, index: int, label: str) -> None:
        """Show a pending/running indicator for a diagnostic row.

        Args:
            index: Row index (0-3).
            label: Check label text.
        """
        row = self._diag_rows[index]
        row["indicator"].configure(text="...", bootstyle=INFO)
        row["label"].configure(text=label)
        row["detail"].configure(text="")

    def _update_view(self) -> None:
        """Update view based on login state."""
        if self.session_manager.is_logged_in():
            self._show_account()
        else:
            self._show_login()

    def _show_login(self) -> None:
        """Show login form."""
        self._account_frame.pack_forget()
        self._login_frame.pack(fill=BOTH, expand=True, padx=50, pady=20)
        self._clear_error()
        self._username_entry.focus()

    def _show_account(self) -> None:
        """Show account info."""
        self._login_frame.pack_forget()
        self._account_frame.pack(fill=BOTH, expand=True, padx=50, pady=20)

        # Update user info
        user = self.session_manager.get_current_user()
        if user:
            self._account_display_name.configure(text=user.display_name)
            if user.email:
                self._account_email.configure(text=user.email)
                self._email_info_row.pack(fill=X, pady=(0, 15))
            else:
                self._account_email.configure(text="")
                self._email_info_row.pack_forget()

        # Clear previous diagnostic results
        self._clear_diagnostics()

    def _clear_error(self) -> None:
        """Clear error message."""
        self._error_label.configure(text="")

    def _show_error(self, message: str) -> None:
        """Show error message."""
        self._error_label.configure(text=message)

    def _set_loading(self, loading: bool) -> None:
        """Set loading state."""
        if loading:
            self._login_btn.configure(state=DISABLED)
            self._loading_label.pack(side=LEFT, padx=(10, 0))
        else:
            self._login_btn.configure(state=NORMAL)
            self._loading_label.pack_forget()

    def _on_login(self) -> None:
        """Handle login button click."""
        username = self._username_entry.get().strip()
        password = self._password_entry.get()
        remember = self._remember_var.get()

        # Validate
        if not username:
            self._show_error(t("account.error_username_required"))
            return
        if not password:
            self._show_error(t("account.error_password_required"))
            return

        self._clear_error()
        self._set_loading(True)

        # Schedule actual login to allow UI update
        self.after(100, lambda: self._do_login(username, password, remember))

    def _do_login(self, display_name: str, password: str, remember: bool) -> None:
        """Perform login request."""
        try:
            success = self.session_manager.login(display_name, password, remember)

            if success:
                self._password_entry.delete(0, END)
                self._update_view()
            else:
                error = self.session_manager.last_error or t("account.error_login_failed")
                self._show_error(error)
        finally:
            self._set_loading(False)

    def _on_logout(self) -> None:
        """Handle logout button click."""
        self.session_manager.logout()
        self._update_view()

    # -------------------------------------------------------------------------
    # Test Connection diagnostics
    # -------------------------------------------------------------------------

    def _on_test_connection(self) -> None:
        """Handle Test Connection button click. Run 4 diagnostics sequentially."""
        self._test_conn_btn.configure(state=DISABLED)
        self._clear_diagnostics()

        # Show all 4 checks as pending
        self._set_diag_pending(0, t("account.diag_online_service"))
        self._set_diag_pending(1, t("account.diag_connector"))
        self._set_diag_pending(2, t("account.diag_mod"))
        self._set_diag_pending(3, t("account.diag_game_active"))

        # Run check 1 after a short delay to let UI update
        self.after(100, self._run_check_1)

    def _run_check_1(self) -> None:
        """Check 1: BE Online Service — API reachable + session/token valid."""
        label = t("account.diag_online_service")
        ok = False
        detail = ""

        try:
            token = self.session_manager.get_access_token()
            if token is None:
                detail = t("account.diag_detail_no_session")
            else:
                # Use get_me to verify both connectivity and token validity
                api = self.session_manager.api_client
                user_info = api.get_me(token)
                if user_info is not None:
                    ok = True
                else:
                    detail = api.last_error or t("account.diag_detail_server_error")
        except Exception:
            detail = t("account.diag_detail_server_unreachable")

        self._set_diag_result(0, label, ok, detail)
        # Schedule check 2
        self.after(50, self._run_check_2)

    def _run_check_2(self) -> None:
        """Check 2: BE Connector up to date and configured — version + config paths."""
        label = t("account.diag_connector")
        ok = False
        detail = ""

        # (a) Check if current Connector version is latest
        try:
            api = self.session_manager.api_client
            version_info = api.get_client_version()
            if version_info is not None:
                installed = self.config.installed_timod_version or 0
                if version_info.latest_version > installed:
                    detail = t("account.diag_detail_update_available")
                    self._set_diag_result(1, label, ok, detail)
                    self.after(50, self._run_check_3)
                    return
        except Exception:
            pass  # Version check failed silently, continue to config checks

        # (b) Check config paths: game_root exists
        game_root = self.config.game_root
        if game_root is None or not game_root.exists():
            detail = t("account.diag_detail_game_path_not_configured")
        else:
            # Check exchange_dir is set
            exchange_dir = self.config.exchange_dir
            if exchange_dir is None:
                detail = t("account.diag_detail_exchange_path_not_configured")
            else:
                ok = True

        self._set_diag_result(1, label, ok, detail)
        # Schedule check 3
        self.after(50, self._run_check_3)

    def _run_check_3(self) -> None:
        """Check 3: BE Mod up to date and configured — game path + pack + exchange writable."""
        label = t("account.diag_mod")
        ok = False
        detail = ""

        game_root = self.config.game_root
        if game_root is None or not game_root.exists():
            detail = t("account.diag_detail_game_not_found")
        else:
            # Check mod pack file
            pack_path = game_root / "data" / "brokenempiresmod.pack"
            if not pack_path.is_file():
                detail = t("account.diag_detail_mod_not_found")
            else:
                # Check exchange directory exists and is writable
                exchange_dir = self.config.exchange_dir
                if exchange_dir is None or not exchange_dir.exists():
                    detail = t("account.diag_detail_exchange_missing")
                else:
                    # Test writability by checking os.access
                    if os.access(str(exchange_dir), os.W_OK):
                        ok = True
                    else:
                        detail = t("account.diag_detail_exchange_not_writable")

        self._set_diag_result(2, label, ok, detail)
        # Schedule check 4
        self.after(50, self._run_check_4)

    def _run_check_4(self) -> None:
        """Check 4: Game running, mod active — process + recent exchange activity."""
        label = t("account.diag_game_active")
        ok = False
        detail = ""

        # Check if game process is running
        game_running = self._is_game_running()
        if not game_running:
            detail = t("account.diag_detail_game_not_running")
        else:
            # Check for recent mod activity in exchange dir
            exchange_dir = self.config.exchange_dir
            if exchange_dir is None or not exchange_dir.exists():
                detail = t("account.diag_detail_no_mod_activity")
            else:
                if self._has_recent_exchange_activity(exchange_dir):
                    ok = True
                else:
                    detail = t("account.diag_detail_no_mod_activity")

        self._set_diag_result(3, label, ok, detail)
        # Re-enable button
        self._test_conn_btn.configure(state=NORMAL)

    def _is_game_running(self) -> bool:
        """Check if Warhammer3.exe process is running.

        Returns:
            True if the game process is found.
        """
        try:
            # Use tasklist on Windows to check for game process
            result = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq Warhammer3.exe", "/NH"],
                capture_output=True,
                text=True,
                timeout=5,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            # tasklist outputs "INFO: No tasks..." when not found
            return "Warhammer3.exe" in result.stdout
        except Exception:
            return False

    def _has_recent_exchange_activity(self, exchange_dir: Path, max_age_seconds: int = 300) -> bool:
        """Check if any file in exchange dir was modified recently.

        Args:
            exchange_dir: Path to exchange directory.
            max_age_seconds: Maximum age in seconds to consider as recent (default 5 min).

        Returns:
            True if recent activity detected.
        """
        now = time.time()
        try:
            for entry in exchange_dir.iterdir():
                if entry.is_file():
                    mtime = entry.stat().st_mtime
                    if (now - mtime) < max_age_seconds:
                        return True
        except OSError:
            pass
        return False
