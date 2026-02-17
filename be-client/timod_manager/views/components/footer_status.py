"""Footer status indicator widget.

Shows persistent login status and live upload status across all views.
"""

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from typing import TYPE_CHECKING

from ...i18n import t

if TYPE_CHECKING:
    from ...services.live_upload_manager import LiveUploadManager, LiveUploadStatus


class FooterStatus(ttk.Frame):
    """Persistent footer bar showing login status and live upload status."""

    def __init__(
        self,
        parent,
        on_logout: callable = None,
        live_upload_manager: "LiveUploadManager" = None,
        on_live_click: callable = None,
    ):
        """Initialize footer status widget.

        Args:
            parent: Parent widget.
            on_logout: Callback when logout button clicked.
            live_upload_manager: Live upload manager for status subscription.
            on_live_click: Callback when live indicator clicked.
        """
        super().__init__(parent)
        self._on_logout = on_logout
        self._on_live_click = on_live_click
        self._live_manager = live_upload_manager
        self._logged_in = False
        self._display_name = None

        self._create_widgets()
        self.update_status(False)

        # Subscribe to live upload manager if provided
        if self._live_manager:
            self._live_manager.add_callback(self._on_live_status_change)

    def _create_widgets(self) -> None:
        """Create footer widgets."""
        # Container with border at top
        self.configure(padding=(10, 5))

        # Separator line
        separator = ttk.Separator(self, orient=HORIZONTAL)
        separator.pack(fill=X, pady=(0, 5))

        # Status row
        status_row = ttk.Frame(self)
        status_row.pack(fill=X)

        # Login status indicator (dot + text)
        self._status_frame = ttk.Frame(status_row)
        self._status_frame.pack(side=LEFT)

        # Canvas for status dot
        self._dot_canvas = ttk.Canvas(
            self._status_frame,
            width=12,
            height=12,
            highlightthickness=0,
        )
        self._dot_canvas.pack(side=LEFT, padx=(0, 5))

        # Status text
        self._status_label = ttk.Label(
            self._status_frame,
            text=t("footer.not_logged_in"),
            font=("TkDefaultFont", 9),
        )
        self._status_label.pack(side=LEFT)

        # Live upload indicator (between login status and logout button)
        self._live_frame = ttk.Frame(status_row)

        # Vertical separator
        self._live_sep = ttk.Separator(self._live_frame, orient=VERTICAL)
        self._live_sep.pack(side=LEFT, fill=Y, padx=10)

        # Live indicator (clickable)
        self._live_dot_canvas = ttk.Canvas(
            self._live_frame,
            width=12,
            height=12,
            highlightthickness=0,
        )
        self._live_dot_canvas.pack(side=LEFT, padx=(0, 5))

        self._live_label = ttk.Label(
            self._live_frame,
            text=t("footer.live_off"),
            font=("TkDefaultFont", 9),
            cursor="hand2",
        )
        self._live_label.pack(side=LEFT)
        self._live_label.bind("<Button-1>", self._handle_live_click)
        self._live_dot_canvas.bind("<Button-1>", self._handle_live_click)

        # Logout button (hidden when not logged in)
        self._logout_btn = ttk.Button(
            status_row,
            text=t("footer.logout_btn"),
            bootstyle="secondary-link",
            command=self._handle_logout,
            padding=(5, 0),
        )

    def _draw_dot(self, color: str) -> None:
        """Draw status dot with given color."""
        self._dot_canvas.delete("all")
        self._dot_canvas.create_oval(2, 2, 10, 10, fill=color, outline="")

    def _handle_logout(self) -> None:
        """Handle logout button click."""
        if self._on_logout:
            self._on_logout()

    def update_status(self, logged_in: bool, display_name: str = None) -> None:
        """Update displayed status.

        Args:
            logged_in: Whether user is logged in.
            display_name: Username to display (when logged in).
        """
        self._logged_in = logged_in
        self._display_name = display_name

        if logged_in and display_name:
            self._draw_dot("#5a7a44")  # Green
            self._status_label.configure(text=t("footer.logged_in_as", name=display_name))
            self._live_frame.pack(side=LEFT, padx=(10, 0))
            self._draw_live_dot("#7b6f66")  # Initialize grey
            self._logout_btn.pack(side=RIGHT)
        else:
            self._draw_dot("#7b6f66")  # Grey
            self._status_label.configure(text=t("footer.not_logged_in"))
            self._live_frame.pack_forget()
            self._logout_btn.pack_forget()

    @property
    def is_logged_in(self) -> bool:
        """Check if currently showing logged in status."""
        return self._logged_in

    def _handle_live_click(self, event=None) -> None:
        """Handle click on live indicator."""
        if self._on_live_click:
            self._on_live_click()

    def _on_live_status_change(self, status: "LiveUploadStatus") -> None:
        """Handle live upload status change callback.

        Args:
            status: New status from LiveUploadManager.
        """
        # Schedule UI update on main thread
        self.after(0, lambda: self._update_live_display(status))

    def _update_live_display(self, status: "LiveUploadStatus") -> None:
        """Update live upload indicator display.

        Args:
            status: Current status from LiveUploadManager.
        """
        from ...services.live_upload_manager import LiveUploadState

        state = status.state
        is_active = state in (
            LiveUploadState.STARTING,
            LiveUploadState.ACTIVE,
            LiveUploadState.UPLOADING,
        )

        if is_active:
            self._draw_live_dot("#5a7a44")  # Green
            if state == LiveUploadState.UPLOADING:
                self._live_label.configure(text=t("footer.live_uploading"))
            else:
                self._live_label.configure(text=t("footer.live_on"))
        elif state == LiveUploadState.ERROR:
            self._draw_live_dot("#dc3545")  # Red
            self._live_label.configure(text=t("footer.live_error"))
        else:
            self._draw_live_dot("#7b6f66")  # Grey
            self._live_label.configure(text=t("footer.live_off"))

    def _draw_live_dot(self, color: str) -> None:
        """Draw live status dot with given color."""
        self._live_dot_canvas.delete("all")
        self._live_dot_canvas.create_oval(2, 2, 10, 10, fill=color, outline="")

    def show_temporary_message(self, text: str, duration_ms: int = 10000, bootstyle=None) -> None:
        """Show a temporary message in the footer that auto-disappears.

        Args:
            text: Message text to display.
            duration_ms: Duration in milliseconds before the message disappears.
            bootstyle: ttkbootstrap style for the label (default SUCCESS).
        """
        if bootstyle is None:
            bootstyle = SUCCESS
        temp_label = ttk.Label(
            self,
            text=text,
            font=("TkDefaultFont", 9),
            bootstyle=bootstyle,
        )
        temp_label.pack(side=LEFT, padx=(15, 0))
        self.after(duration_ms, temp_label.destroy)

    def set_live_upload_manager(self, manager: "LiveUploadManager") -> None:
        """Set or update the live upload manager reference.

        Args:
            manager: Live upload manager instance.
        """
        # Remove old callback if exists
        if self._live_manager:
            self._live_manager.remove_callback(self._on_live_status_change)

        self._live_manager = manager

        if manager:
            manager.add_callback(self._on_live_status_change)
            # Initialize display with current status
            self._update_live_display(manager.get_status())
