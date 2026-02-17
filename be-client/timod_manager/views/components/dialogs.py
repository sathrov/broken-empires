"""Custom dialog helpers with locale-independent return values."""

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from ...i18n import t


class ConfirmDialog(ttk.Toplevel):
    """Custom confirmation dialog that returns boolean."""

    def __init__(
        self,
        parent,
        title: str,
        message: str,
        confirm_text: str = "Yes",
        cancel_text: str = "No",
        confirm_style: str = SUCCESS,
        cancel_style: str = SECONDARY,
    ):
        """Create confirmation dialog.

        Args:
            parent: Parent widget.
            title: Dialog title.
            message: Message to display.
            confirm_text: Text for confirm button.
            cancel_text: Text for cancel button.
            confirm_style: ttkbootstrap style for confirm button.
            cancel_style: ttkbootstrap style for cancel button.
        """
        super().__init__(parent)
        self.title(title)
        self.result = False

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

        self._create_widgets(message, confirm_text, cancel_text, confirm_style, cancel_style)

        # Handle window close button (X)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        # Bind escape key to cancel
        self.bind("<Escape>", lambda e: self._on_cancel())

        # Bind enter key to confirm
        self.bind("<Return>", lambda e: self._on_confirm())

    def _create_widgets(
        self,
        message: str,
        confirm_text: str,
        cancel_text: str,
        confirm_style: str,
        cancel_style: str,
    ) -> None:
        """Create dialog widgets."""
        # Main frame with padding
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)

        # Message
        msg_label = ttk.Label(
            frame,
            text=message,
            wraplength=350,
            justify=LEFT,
        )
        msg_label.pack(pady=(0, 20))

        # Button frame
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=X)

        # Cancel button (left)
        cancel_btn = ttk.Button(
            btn_frame,
            text=cancel_text,
            command=self._on_cancel,
            bootstyle=cancel_style,
            width=10,
        )
        cancel_btn.pack(side=RIGHT, padx=(10, 0))

        # Confirm button (right)
        confirm_btn = ttk.Button(
            btn_frame,
            text=confirm_text,
            command=self._on_confirm,
            bootstyle=confirm_style,
            width=10,
        )
        confirm_btn.pack(side=RIGHT)

        # Focus on confirm button
        confirm_btn.focus_set()

    def _on_confirm(self) -> None:
        """Handle confirm button click."""
        self.result = True
        self.destroy()

    def _on_cancel(self) -> None:
        """Handle cancel button click."""
        self.result = False
        self.destroy()

    def show(self) -> bool:
        """Show dialog and wait for result.

        Returns:
            True if confirmed, False otherwise.
        """
        self.wait_window()
        return self.result


def confirm(
    parent,
    title: str,
    message: str,
    confirm_text: str = "Yes",
    cancel_text: str = "No",
) -> bool:
    """Show confirmation dialog and return result.

    Args:
        parent: Parent widget.
        title: Dialog title.
        message: Message to display.
        confirm_text: Text for confirm button (default "Yes").
        cancel_text: Text for cancel button (default "No").

    Returns:
        True if user confirmed, False otherwise.
    """
    dialog = ConfirmDialog(
        parent=parent,
        title=title,
        message=message,
        confirm_text=confirm_text,
        cancel_text=cancel_text,
    )
    return dialog.show()


def confirm_publish(parent, campaign_name: str, turn: int, is_update: bool = False) -> bool:
    """Show publish confirmation dialog.

    Args:
        parent: Parent widget.
        campaign_name: Name of campaign to publish.
        turn: Turn number to upload.
        is_update: True if updating existing, False if first publish.

    Returns:
        True if user confirmed, False otherwise.
    """
    action = "Update" if is_update else "Publish"
    return confirm(
        parent=parent,
        title=t("dialogs.confirm_action_title", action=action),
        message=t("dialogs.confirm_action_message", action=action.lower(), campaign=campaign_name, turn=turn),
        confirm_text=action,
        cancel_text=t("common.cancel"),
    )


class DownloadSnapshotDialog(ttk.Toplevel):
    """Dialog for selecting turn and confirming snapshot download."""

    def __init__(
        self,
        parent,
        campaign_name: str,
        author: str,
        turns: list[int],
        latest_turn: int,
    ):
        """Create download snapshot dialog.

        Args:
            parent: Parent widget.
            campaign_name: Name of campaign.
            author: Campaign author (email).
            turns: List of available turn numbers.
            latest_turn: Default turn to select.
        """
        super().__init__(parent)
        self.title(t("dialogs.download_snapshot_title"))
        self.result = None  # Will be turn number or None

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

        self._turns = turns
        self._latest = latest_turn
        self._create_widgets(campaign_name, author)

        # Handle window close button (X)
        self.protocol("WM_DELETE_WINDOW", self._on_cancel)

        # Bind escape key to cancel
        self.bind("<Escape>", lambda e: self._on_cancel())

        # Bind enter key to confirm
        self.bind("<Return>", lambda e: self._on_download())

    def _create_widgets(self, campaign_name: str, author: str) -> None:
        """Create dialog widgets."""
        # Main frame with padding
        frame = ttk.Frame(self, padding=20)
        frame.pack(fill=BOTH, expand=True)

        # Campaign info
        ttk.Label(
            frame,
            text=t("dialogs.download_snapshot_title"),
            font=("Helvetica", 12, "bold"),
        ).pack(anchor=W, pady=(0, 15))

        info_frame = ttk.Frame(frame)
        info_frame.pack(fill=X, pady=(0, 15))

        ttk.Label(info_frame, text=t("dialogs.campaign_label"), font=("Helvetica", 10, "bold")).grid(
            row=0, column=0, sticky=W, pady=2
        )
        ttk.Label(info_frame, text=campaign_name).grid(
            row=0, column=1, sticky=W, padx=(10, 0), pady=2
        )

        ttk.Label(info_frame, text=t("dialogs.author_label"), font=("Helvetica", 10, "bold")).grid(
            row=1, column=0, sticky=W, pady=2
        )
        ttk.Label(info_frame, text=author).grid(
            row=1, column=1, sticky=W, padx=(10, 0), pady=2
        )

        # Turn selection
        turn_frame = ttk.Frame(frame)
        turn_frame.pack(fill=X, pady=(0, 20))

        ttk.Label(turn_frame, text=t("dialogs.select_turn_label"), font=("Helvetica", 10, "bold")).pack(
            side=LEFT
        )

        self.turn_var = ttk.StringVar()
        self.turn_combo = ttk.Combobox(
            turn_frame,
            textvariable=self.turn_var,
            state="readonly",
            width=10,
            values=[str(t) for t in self._turns],
        )
        self.turn_combo.pack(side=LEFT, padx=(10, 0))

        # Select latest by default
        if self._latest is not None:
            self.turn_combo.set(str(self._latest))
        elif self._turns:
            self.turn_combo.set(str(self._turns[-1]))

        ttk.Label(
            turn_frame,
            text=t("dialogs.latest_label", turn=self._latest) if self._latest else "",
            bootstyle=SECONDARY,
        ).pack(side=LEFT, padx=(10, 0))

        # Button frame
        btn_frame = ttk.Frame(frame)
        btn_frame.pack(fill=X)

        # Cancel button
        cancel_btn = ttk.Button(
            btn_frame,
            text=t("common.cancel"),
            command=self._on_cancel,
            bootstyle=SECONDARY,
            width=10,
        )
        cancel_btn.pack(side=RIGHT, padx=(10, 0))

        # Download button
        download_btn = ttk.Button(
            btn_frame,
            text=t("common.download"),
            command=self._on_download,
            bootstyle=SUCCESS,
            width=10,
        )
        download_btn.pack(side=RIGHT)

        # Focus on download button
        download_btn.focus_set()

    def _on_download(self) -> None:
        """Handle download button click."""
        try:
            self.result = int(self.turn_var.get())
        except ValueError:
            self.result = None
        self.destroy()

    def _on_cancel(self) -> None:
        """Handle cancel button click."""
        self.result = None
        self.destroy()

    def show(self) -> int | None:
        """Show dialog and wait for result.

        Returns:
            Selected turn number or None if cancelled.
        """
        self.wait_window()
        return self.result


def select_download_turn(
    parent,
    campaign_name: str,
    author: str,
    turns: list[int],
    latest_turn: int,
) -> int | None:
    """Show download dialog and return selected turn.

    Args:
        parent: Parent widget.
        campaign_name: Name of campaign.
        author: Campaign author.
        turns: Available turn numbers.
        latest_turn: Default turn to select.

    Returns:
        Selected turn number or None if cancelled.
    """
    dialog = DownloadSnapshotDialog(
        parent=parent,
        campaign_name=campaign_name,
        author=author,
        turns=turns,
        latest_turn=latest_turn,
    )
    return dialog.show()
