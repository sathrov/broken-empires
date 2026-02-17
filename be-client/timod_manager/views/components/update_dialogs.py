"""Update notification and progress dialogs."""

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from ...services.api_client import VersionInfo
from ...i18n import t


class UpdateAvailableDialog(ttk.Toplevel):
    """Dialog shown when a new TiMod version is available."""

    def __init__(
        self,
        parent,
        current_version: int,
        server_info: VersionInfo,
    ):
        """Create update available dialog.

        Args:
            parent: Parent widget.
            current_version: Currently installed version.
            server_info: Version info from server.
        """
        super().__init__(parent)
        self.title(t("update.available_title"))
        self.result = False

        self._current_version = current_version
        self._server_info = server_info

        # Make modal
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.geometry("+%d+%d" % (
            parent.winfo_rootx() + 50,
            parent.winfo_rooty() + 50
        ))

        # Prevent resize
        self.resizable(False, False)

        self._create_widgets()

        # Handle window close button (X)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        # Bind escape key to cancel
        self.bind("<Escape>", lambda e: self._on_cancel())

        # Bind enter key to confirm
        self.bind("<Return>", lambda e: self._on_confirm())

    def _create_widgets(self) -> None:
        """Create dialog widgets."""
        # Main frame with padding
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)

        # Title
        ttk.Label(
            frame,
            text=t("update.available_title"),
            font=("Helvetica", 14, "bold"),
        ).pack(anchor=W, pady=(0, 15))

        # Info grid
        info_frame = ttk.Frame(frame)
        info_frame.pack(fill=X, pady=(0, 15))

        ttk.Label(
            info_frame, text=t("update.current_version"), font=("Helvetica", 10, "bold")
        ).grid(row=0, column=0, sticky=W, pady=2)
        ttk.Label(
            info_frame, text=f"v{self._current_version}"
        ).grid(row=0, column=1, sticky=W, padx=(10, 0), pady=2)

        ttk.Label(
            info_frame, text=t("update.new_version"), font=("Helvetica", 10, "bold")
        ).grid(row=1, column=0, sticky=W, pady=2)
        ttk.Label(
            info_frame, text=f"v{self._server_info.latest_version}"
        ).grid(row=1, column=1, sticky=W, padx=(10, 0), pady=2)

        if self._server_info.game_compat:
            ttk.Label(
                info_frame,
                text=t("update.game_compat"),
                font=("Helvetica", 10, "bold"),
            ).grid(row=2, column=0, sticky=W, pady=2)
            ttk.Label(
                info_frame,
                text=", ".join(self._server_info.game_compat),
            ).grid(row=2, column=1, sticky=W, padx=(10, 0), pady=2)

        # Release notes (if available)
        if self._server_info.release_notes:
            ttk.Label(
                frame,
                text=t("update.whats_new"),
                font=("Helvetica", 10, "bold"),
            ).pack(anchor=W, pady=(0, 5))

            notes_label = ttk.Label(
                frame,
                text=self._server_info.release_notes,
                wraplength=400,
                justify=LEFT,
            )
            notes_label.pack(anchor=W, pady=(0, 15))

        # Button frame
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=X, pady=(10, 0))

        # Later button
        later_btn = ttk.Button(
            btn_frame,
            text=t("common.later"),
            command=self._on_cancel,
            bootstyle=SECONDARY,
            width=12,
        )
        later_btn.pack(side=RIGHT, padx=(10, 0))

        # Update Now button
        update_btn = ttk.Button(
            btn_frame,
            text=t("update.update_now"),
            command=self._on_confirm,
            bootstyle=SUCCESS,
            width=12,
        )
        update_btn.pack(side=RIGHT)

        # Focus on update button
        update_btn.focus_set()

    def _on_confirm(self) -> None:
        """Handle Update Now click."""
        self.result = True
        self.destroy()

    def _on_cancel(self) -> None:
        """Handle Later / close click."""
        self.result = False
        self.destroy()

    def show(self) -> bool:
        """Show dialog and wait for result.

        Returns:
            True if user wants to update, False otherwise.
        """
        self.wait_window()
        return self.result


def show_update_available(
    parent,
    current_version: int,
    server_info: VersionInfo,
) -> bool:
    """Show update dialog and return True if user wants to update.

    Args:
        parent: Parent widget.
        current_version: Currently installed version.
        server_info: Version info from server.

    Returns:
        True if user clicked Update Now.
    """
    dialog = UpdateAvailableDialog(
        parent=parent,
        current_version=current_version,
        server_info=server_info,
    )
    return dialog.show()


class UpdateProgressDialog(ttk.Toplevel):
    """Dialog showing download/extract/apply progress."""

    def __init__(self, parent, version: int):
        """Create update progress dialog.

        Args:
            parent: Parent widget.
            version: Version being installed.
        """
        super().__init__(parent)
        self.title(t("update.updating_title", version=version))
        self.result = "close"  # Default result

        self._version = version

        # Make modal (grab_set prevents interaction with main window)
        self.transient(parent)
        self.grab_set()

        # Center on parent
        self.geometry("+%d+%d" % (
            parent.winfo_rootx() + 50,
            parent.winfo_rooty() + 50
        ))

        # Prevent resize
        self.resizable(False, False)

        self._create_widgets()

        # Handle window close button (X) -- only during downloading
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Bind escape key
        self.bind("<Escape>", lambda e: self._on_close())

    def _create_widgets(self) -> None:
        """Create dialog widgets."""
        # Main frame with padding
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)

        # Title
        ttk.Label(
            frame,
            text=t("update.updating_title", version=self._version),
            font=("Helvetica", 14, "bold"),
        ).pack(anchor=W, pady=(0, 15))

        # Status label
        self._status_label = ttk.Label(
            frame,
            text=t("update.preparing"),
            font=("Helvetica", 10),
        )
        self._status_label.pack(anchor=W, pady=(0, 10))

        # Progress bar
        self._progressbar = ttk.Progressbar(
            frame,
            mode="determinate",
            length=400,
            maximum=100,
        )
        self._progressbar.pack(fill=X, pady=(0, 5))

        # Percentage label
        self._pct_label = ttk.Label(
            frame,
            text="0%",
            font=("Helvetica", 9),
        )
        self._pct_label.pack(anchor=E, pady=(0, 15))

        # Button frame
        self._btn_frame = ttk.Frame(frame)
        self._btn_frame.pack(fill=X)

        # Cancel button (only active during download)
        self._cancel_btn = ttk.Button(
            self._btn_frame,
            text=t("common.cancel"),
            command=self._on_close,
            bootstyle=SECONDARY,
            width=10,
        )
        self._cancel_btn.pack(side=RIGHT)

    def update_progress(self, pct: float, status_text: str) -> None:
        """Update progress bar and status text. Called from main thread.

        Args:
            pct: Progress percentage (0-100).
            status_text: Status text to display.
        """
        self._progressbar["value"] = pct
        self._pct_label.configure(text=f"{pct:.0f}%")
        self._status_label.configure(text=status_text)

    def set_finished(self, success: bool, message: str = "") -> None:
        """Show completion state. On success: show 'Restart Now' button.

        Args:
            success: Whether the update succeeded.
            message: Optional message to display.
        """
        self._progressbar["value"] = 100
        self._pct_label.configure(text="100%")

        if success:
            self._status_label.configure(text=message or "Update complete!")

            # Replace cancel button with restart button
            self._cancel_btn.pack_forget()

            restart_btn = ttk.Button(
                self._btn_frame,
                text=t("update.restart_now"),
                command=self._on_restart,
                bootstyle=SUCCESS,
                width=12,
            )
            restart_btn.pack(side=RIGHT)

            close_btn = ttk.Button(
                self._btn_frame,
                text=t("common.later"),
                command=self._on_close,
                bootstyle=SECONDARY,
                width=10,
            )
            close_btn.pack(side=RIGHT, padx=(0, 10))

            restart_btn.focus_set()
        else:
            self._status_label.configure(text=message or t("update.update_failed"))
            self._cancel_btn.configure(text=t("common.close"))

    def set_error(self, message: str) -> None:
        """Show error state with close button.

        Args:
            message: Error message to display.
        """
        self._status_label.configure(text=t("update.error_prefix", message=message))
        self._progressbar["value"] = 0
        self._pct_label.configure(text="")
        self._cancel_btn.configure(text=t("common.close"))

    def disable_cancel(self) -> None:
        """Disable cancel button (during extract/apply)."""
        self._cancel_btn.configure(state=DISABLED)

    def _on_restart(self) -> None:
        """Handle Restart Now click."""
        self.result = "restart"
        self.destroy()

    def _on_close(self) -> None:
        """Handle Close / Cancel click."""
        self.result = "close"
        self.destroy()

    def show(self) -> str:
        """Show dialog and wait for result.

        Returns:
            "restart" or "close".
        """
        self.wait_window()
        return self.result
