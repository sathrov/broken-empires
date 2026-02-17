"""Status view showing pipeline state and watcher controls."""

from datetime import datetime

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from ..constants import MODE_DEV
from ..i18n import t
from ..services.cli_wrapper import DatabaseScanner, PipelineCLI


class StatusView(ttk.Frame):
    """Pipeline status display and watcher control."""

    def __init__(self, parent, config, mode: str):
        """Initialize status view.

        Args:
            parent: Parent widget.
            config: Application config instance.
            mode: Application mode (MODE_DEV or MODE_RELEASE).
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode

        # Initialize services
        self.cli = PipelineCLI(config.project_root)
        self.scanner = DatabaseScanner(config.database_dir)

        self._create_widgets()
        self._refresh()
        self._start_auto_refresh()

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Title
        title = ttk.Label(
            self,
            text=t("status.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 20))

        # Status section
        status_frame = ttk.LabelFrame(self, text=t("status.watcher_frame"))
        status_frame.pack(fill=X, pady=(0, 15), padx=5)

        # Status indicator row
        indicator_row = ttk.Frame(status_frame, padding=10)
        indicator_row.pack(fill=X)

        ttk.Label(indicator_row, text=t("status.status_label"), width=15).pack(side=LEFT)
        self.status_label = ttk.Label(
            indicator_row,
            text=t("status.checking"),
            font=("Helvetica", 11, "bold"),
        )
        self.status_label.pack(side=LEFT)

        # Campaign info section
        info_frame = ttk.LabelFrame(self, text=t("status.campaign_frame"))
        info_frame.pack(fill=X, pady=(0, 15), padx=5)

        # Inner padding frame
        info_inner = ttk.Frame(info_frame, padding=10)
        info_inner.pack(fill=X)

        # Campaign ID
        camp_row = ttk.Frame(info_inner)
        camp_row.pack(fill=X, pady=3)
        ttk.Label(camp_row, text=t("status.campaign_label"), width=15).pack(side=LEFT)
        self.campaign_label = ttk.Label(camp_row, text="-")
        self.campaign_label.pack(side=LEFT)

        # Last turn
        turn_row = ttk.Frame(info_inner)
        turn_row.pack(fill=X, pady=3)
        ttk.Label(turn_row, text=t("status.last_turn_label"), width=15).pack(side=LEFT)
        self.turn_label = ttk.Label(turn_row, text="-")
        self.turn_label.pack(side=LEFT)

        # Total turns
        total_row = ttk.Frame(info_inner)
        total_row.pack(fill=X, pady=3)
        ttk.Label(total_row, text=t("status.total_turns_label"), width=15).pack(side=LEFT)
        self.total_turns_label = ttk.Label(total_row, text="-")
        self.total_turns_label.pack(side=LEFT)

        # Last modified
        modified_row = ttk.Frame(info_inner)
        modified_row.pack(fill=X, pady=3)
        ttk.Label(modified_row, text=t("status.last_import_label"), width=15).pack(side=LEFT)
        self.modified_label = ttk.Label(modified_row, text="-")
        self.modified_label.pack(side=LEFT)

        # Control buttons
        button_frame = ttk.Frame(self)
        button_frame.pack(fill=X, pady=15)

        self.start_btn = ttk.Button(
            button_frame,
            text=t("status.start_watcher"),
            command=self._on_start,
            bootstyle=SUCCESS,
            width=15,
        )
        self.start_btn.pack(side=LEFT, padx=(0, 10))

        self.stop_btn = ttk.Button(
            button_frame,
            text=t("status.stop_watcher"),
            command=self._on_stop,
            bootstyle=DANGER,
            width=15,
        )
        self.stop_btn.pack(side=LEFT, padx=(0, 10))

        self.refresh_btn = ttk.Button(
            button_frame,
            text=t("common.refresh"),
            command=self._refresh,
            bootstyle=INFO,
            width=15,
        )
        self.refresh_btn.pack(side=LEFT)

        # Path validation section
        path_frame = ttk.LabelFrame(self, text=t("status.config_frame"))
        path_frame.pack(fill=X, pady=(0, 15), padx=5)

        # Inner padding frame
        path_inner = ttk.Frame(path_frame, padding=10)
        path_inner.pack(fill=X)

        # Master config status
        master_row = ttk.Frame(path_inner)
        master_row.pack(fill=X, pady=3)
        ttk.Label(master_row, text=t("status.master_config_label"), width=15).pack(side=LEFT)
        self.master_status = ttk.Label(master_row, text="-")
        self.master_status.pack(side=LEFT)

        # Database dir status
        db_row = ttk.Frame(path_inner)
        db_row.pack(fill=X, pady=3)
        ttk.Label(db_row, text=t("status.database_dir_label"), width=15).pack(side=LEFT)
        self.db_status = ttk.Label(db_row, text="-")
        self.db_status.pack(side=LEFT)

        # DEV mode: raw output panel
        if self.mode == MODE_DEV:
            self._create_dev_panel()

    def _create_dev_panel(self) -> None:
        """Create DEV-only output panel."""
        dev_frame = ttk.LabelFrame(self, text=t("status.dev_output_frame"))
        dev_frame.pack(fill=BOTH, expand=True, pady=(0, 10), padx=5)

        # Inner padding frame
        dev_inner = ttk.Frame(dev_frame, padding=10)
        dev_inner.pack(fill=BOTH, expand=True)

        self.output_text = ttk.Text(
            dev_inner,
            height=8,
            font=("Consolas", 9),
        )
        self.output_text.pack(fill=BOTH, expand=True)

        # Stats button
        stats_btn = ttk.Button(
            dev_inner,
            text=t("status.run_stats"),
            command=self._on_stats,
            bootstyle=SECONDARY,
        )
        stats_btn.pack(pady=(10, 0))

    def _refresh(self) -> None:
        """Refresh all status information."""
        # Update watcher status
        if self.cli.is_running():
            self.status_label.configure(
                text=t("status.running"),
                bootstyle=SUCCESS,
            )
            self.start_btn.configure(state=DISABLED)
            self.stop_btn.configure(state=NORMAL)
        else:
            self.status_label.configure(
                text=t("status.stopped"),
                bootstyle=SECONDARY,
            )
            self.start_btn.configure(state=NORMAL)
            self.stop_btn.configure(state=DISABLED)

        # Update campaign info
        self._update_campaign_info()

        # Update path validation
        paths = self.config.validate_paths()

        master_ok, master_path = paths["master_config"]
        if master_ok:
            self.master_status.configure(text=t("common.ok"), bootstyle=SUCCESS)
        else:
            self.master_status.configure(text=t("common.not_found"), bootstyle=DANGER)

        db_ok, db_path = paths["database_dir"]
        if db_ok:
            self.db_status.configure(text=t("common.ok"), bootstyle=SUCCESS)
        else:
            self.db_status.configure(text=t("common.not_found"), bootstyle=DANGER)

    def _on_start(self) -> None:
        """Handle start watcher button click."""
        no_purge = self.mode == MODE_DEV
        verbose = self.mode == MODE_DEV

        if self.cli.start_watcher(no_purge=no_purge, verbose=verbose):
            self._refresh()
            if self.mode == MODE_DEV and hasattr(self, "output_text"):
                self.output_text.insert(END, t("status.watcher_started") + "\n")
        else:
            error_msg = self.cli.last_error or "Unknown error"
            if self.mode == MODE_DEV and hasattr(self, "output_text"):
                self.output_text.insert(END, t("status.watcher_start_failed", error=error_msg) + "\n")
            else:
                # Show error in status label for RELEASE mode
                self.status_label.configure(
                    text=t("status.error_prefix", error=error_msg[:50]),
                    bootstyle=DANGER,
                )

    def _on_stop(self) -> None:
        """Handle stop watcher button click."""
        if self.cli.stop_watcher():
            self._refresh()
            if self.mode == MODE_DEV and hasattr(self, "output_text"):
                self.output_text.insert(END, t("status.watcher_stopped") + "\n")
        else:
            if self.mode == MODE_DEV and hasattr(self, "output_text"):
                self.output_text.insert(END, t("status.watcher_stop_failed") + "\n")

    def _on_stats(self) -> None:
        """Handle stats button click (DEV only)."""
        if not hasattr(self, "output_text"):
            return

        self.output_text.delete(1.0, END)
        stats = self.cli.run_stats()

        if "error" in stats and stats["error"]:
            self.output_text.insert(END, f"Error: {stats['error']}\n")
        else:
            self.output_text.insert(END, f"Static DB: {stats.get('static_db', 'N/A')}\n")
            self.output_text.insert(END, f"Tables: {stats.get('static_tables', 0)}\n")
            self.output_text.insert(END, f"Rows: {stats.get('static_rows', 0)}\n")
            self.output_text.insert(END, f"Dynamic DBs: {stats.get('dynamic_count', 0)}\n")
            for f in stats.get("dynamic_files", []):
                self.output_text.insert(END, f"  - {f}\n")

    def _start_auto_refresh(self) -> None:
        """Start auto-refresh timer."""
        self._refresh_job = None
        self._schedule_refresh()

    def _schedule_refresh(self) -> None:
        """Schedule next refresh."""
        self._auto_refresh()
        # Refresh every 2 seconds
        self._refresh_job = self.after(2000, self._schedule_refresh)

    def _auto_refresh(self) -> None:
        """Auto-refresh: update status and read watcher output."""
        # Update watcher status indicator
        was_running = self.start_btn.cget("state") == "disabled"
        is_running = self.cli.is_running()

        if is_running != was_running:
            # Status changed, do full refresh
            self._refresh()

        # Always check for new output in DEV mode
        if self.mode == MODE_DEV and hasattr(self, "output_text"):
            new_lines = self.cli.get_new_output()
            if new_lines:
                for line in new_lines:
                    self.output_text.insert(END, line + "\n")
                # Auto-scroll to bottom
                self.output_text.see(END)

        # Refresh campaign info periodically (every call, data may have changed)
        self._update_campaign_info()

    def _update_campaign_info(self) -> None:
        """Update campaign information display."""
        latest = self.scanner.get_latest_campaign()
        if latest:
            self.campaign_label.configure(text=latest["id"])
            self.turn_label.configure(text=str(latest["last_turn"]))
            self.total_turns_label.configure(text=str(len(latest["turns"])))

            if latest["last_modified"]:
                dt = datetime.fromtimestamp(latest["last_modified"])
                self.modified_label.configure(text=dt.strftime("%Y-%m-%d %H:%M:%S"))
        else:
            self.campaign_label.configure(text=t("status.no_campaign_found"))
            self.turn_label.configure(text="-")
            self.total_turns_label.configure(text="-")
            self.modified_label.configure(text="-")

    def destroy(self) -> None:
        """Clean up when view is destroyed."""
        # Cancel auto-refresh
        if hasattr(self, "_refresh_job") and self._refresh_job:
            self.after_cancel(self._refresh_job)
        # Stop watcher if running when view closes
        if self.cli.is_running():
            self.cli.stop_watcher()
        super().destroy()
