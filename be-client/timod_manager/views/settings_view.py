"""Settings view for configuring all project settings."""

import json
from pathlib import Path
from tkinter import filedialog, messagebox

import ttkbootstrap as ttk
from ttkbootstrap.constants import *

from ..constants import MODE_DEV
from ..i18n import t
from ..services.config_manager import ConfigManager, SettingDef


class PathEntry(ttk.Frame):
    """Entry widget with Browse button for file/folder selection."""

    def __init__(self, parent, setting_type: str = "folder", **kwargs):
        """Initialize path entry.

        Args:
            parent: Parent widget.
            setting_type: 'folder' or 'file'
        """
        super().__init__(parent)
        self.setting_type = setting_type

        # Entry field
        self.entry = ttk.Entry(self)
        self.entry.pack(side=LEFT, fill=X, expand=True)

        # Browse button
        self.browse_btn = ttk.Button(
            self,
            text=t("common.browse"),
            command=self._on_browse,
            width=10,
        )
        self.browse_btn.pack(side=LEFT, padx=(5, 0))

    def _on_browse(self) -> None:
        """Handle browse button click."""
        current = self.entry.get()
        initial_dir = None
        if current:
            path = Path(current)
            if path.exists():
                initial_dir = str(path if path.is_dir() else path.parent)

        if self.setting_type == "folder":
            result = filedialog.askdirectory(
                initialdir=initial_dir,
                title=t("settings.select_folder")
            )
        else:
            result = filedialog.askopenfilename(
                initialdir=initial_dir,
                title=t("settings.select_file")
            )

        if result:
            self.entry.delete(0, END)
            self.entry.insert(0, result)

    def get(self) -> str:
        """Get current value."""
        return self.entry.get()

    def set(self, value: str) -> None:
        """Set value."""
        self.entry.delete(0, END)
        self.entry.insert(0, value)


class SettingsView(ttk.Frame):
    """Settings screen with tabs for each config file."""

    def __init__(self, parent, config, mode: str):
        """Initialize settings view.

        Args:
            parent: Parent widget.
            config: Application config instance (legacy, will use ConfigManager).
            mode: Application mode (MODE_DEV or MODE_RELEASE).
        """
        super().__init__(parent, padding=20)
        self.config = config
        self.mode = mode

        # Initialize ConfigManager
        self.config_manager = ConfigManager(config.project_root)

        # Store widget references for each setting
        self._widgets = {}  # key: (config_name, section, key) -> widget

        self._create_widgets()
        self._load_values()

    def _create_widgets(self) -> None:
        """Create all view widgets."""
        # Title
        title = ttk.Label(
            self,
            text=t("settings.title"),
            font=("Helvetica", 20, "bold"),
        )
        title.pack(anchor=W, pady=(0, 20))

        # Tab notebook
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=BOTH, expand=True, pady=(0, 15))

        # Create tabs
        self._create_config_tab()
        if self.mode == MODE_DEV:
            self._create_dev_tools_tab()

        # Footer with buttons
        self._create_footer()

    def _create_scrollable_tab(self, tab_text: str) -> ttk.Frame:
        """Create a scrollable tab in the notebook.

        Args:
            tab_text: Text label for the tab.

        Returns:
            The inner scrollable frame to add widgets to.
        """
        outer_frame = ttk.Frame(self.notebook, padding=15)
        self.notebook.add(outer_frame, text=tab_text)

        canvas = ttk.Canvas(outer_frame)
        scrollbar = ttk.Scrollbar(outer_frame, orient=VERTICAL, command=canvas.yview)
        scroll_frame = ttk.Frame(canvas)

        scroll_frame.bind(
            "<Configure>",
            lambda e: canvas.configure(scrollregion=canvas.bbox("all"))
        )

        canvas.create_window((0, 0), window=scroll_frame, anchor=NW)
        canvas.configure(yscrollcommand=scrollbar.set)

        canvas.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar.pack(side=RIGHT, fill=Y)

        # Mousewheel: bind per-canvas on enter/leave (not bind_all globally)
        def _on_enter(e):
            canvas.bind_all("<MouseWheel>",
                            lambda ev: canvas.yview_scroll(int(-1 * (ev.delta / 120)), "units"))

        def _on_leave(e):
            canvas.unbind_all("<MouseWheel>")

        canvas.bind("<Enter>", _on_enter)
        canvas.bind("<Leave>", _on_leave)

        return scroll_frame

    def _create_config_tab(self) -> None:
        """Create unified Configuration tab (Game + Interface sections)."""
        scroll_frame = self._create_scrollable_tab(t("settings.tab_config"))

        # --- Section: Game ---
        game_frame = ttk.LabelFrame(scroll_frame, text="Game")
        game_frame.pack(fill=X, pady=(0, 10), padx=5)
        game_inner = ttk.Frame(game_frame, padding=10)
        game_inner.pack(fill=X)

        for setting in self.config_manager.master_settings:
            self._create_setting_row(game_inner, "master", setting)

        # --- Section: Interface ---
        ui_frame = ttk.LabelFrame(scroll_frame, text="Interface")
        ui_frame.pack(fill=X, pady=(0, 10), padx=5)
        ui_inner = ttk.Frame(ui_frame, padding=10)
        ui_inner.pack(fill=X)

        for setting in self.config_manager.ui_settings:
            self._create_setting_row(ui_inner, "ui", setting)

        # Info label
        info = ttk.Label(
            scroll_frame,
            text=t("settings.ui_note"),
            font=("Helvetica", 9, "italic"),
            bootstyle="secondary",
        )
        info.pack(anchor=W, pady=(10, 0))

    def _create_dev_tools_tab(self) -> None:
        """Create Dev Tools tab (DEV mode only)."""
        scroll_frame = self._create_scrollable_tab("Dev Tools")

        # --- Section: Databases ---
        db_frame = ttk.LabelFrame(scroll_frame, text="Databases")
        db_frame.pack(fill=X, pady=(0, 15), padx=5)
        db_inner = ttk.Frame(db_frame, padding=10)
        db_inner.pack(fill=X)

        for setting in self.config_manager.dev_settings:
            if setting.section == "databases":
                self._create_setting_row(db_inner, "master", setting)

        # --- Section: Pipeline ---
        pipe_frame = ttk.LabelFrame(scroll_frame, text="Pipeline")
        pipe_frame.pack(fill=X, pady=(0, 15), padx=5)
        pipe_inner = ttk.Frame(pipe_frame, padding=10)
        pipe_inner.pack(fill=X)

        for setting in self.config_manager.dev_settings:
            if setting.section in ("pipeline", "watcher"):
                self._create_setting_row(pipe_inner, "pipeline", setting)

        # --- Section: Mod Tools ---
        mod_frame = ttk.LabelFrame(scroll_frame, text="Mod Tools")
        mod_frame.pack(fill=X, pady=(0, 15), padx=5)
        mod_inner = ttk.Frame(mod_frame, padding=10)
        mod_inner.pack(fill=X)

        exchange_dir = self.config.exchange_dir
        conf_timod_path = self.config.conf_timod_path
        test_flag_path = self.config.test_flag_path

        # Debug Mode checkbox
        debug_row = ttk.Frame(mod_inner)
        debug_row.pack(fill=X, pady=5)

        self._debug_var = ttk.BooleanVar(value=False)
        debug_enabled = False

        if conf_timod_path and conf_timod_path.is_file():
            try:
                with open(conf_timod_path, "r", encoding="utf-8") as f:
                    conf_data = json.load(f)
                self._debug_var.set(conf_data.get("debug", False))
                debug_enabled = True
            except (json.JSONDecodeError, OSError):
                debug_enabled = False

        self._debug_check = ttk.Checkbutton(
            debug_row,
            text="Debug Mode (conf_timod.json)",
            variable=self._debug_var,
            command=self._on_debug_toggle,
            state=NORMAL if debug_enabled else DISABLED,
        )
        self._debug_check.pack(side=LEFT)

        if not debug_enabled:
            warn_label = ttk.Label(
                debug_row,
                text="Start the watcher first to enable",
                bootstyle="warning",
                font=("Helvetica", 9, "italic"),
            )
            warn_label.pack(side=LEFT, padx=(10, 0))

        # Run Tests button
        test_row = ttk.Frame(mod_inner)
        test_row.pack(fill=X, pady=5)

        test_enabled = exchange_dir is not None and exchange_dir.is_dir()
        self._test_btn = ttk.Button(
            test_row,
            text="Run Tests",
            command=self._on_run_tests,
            bootstyle=INFO,
            width=16,
            state=NORMAL if test_enabled else DISABLED,
        )
        self._test_btn.pack(side=LEFT)

        if not test_enabled:
            test_warn = ttk.Label(
                test_row,
                text="Exchange dir not available",
                bootstyle="warning",
                font=("Helvetica", 9, "italic"),
            )
            test_warn.pack(side=LEFT, padx=(10, 0))

        # --- Section 2: Environment ---
        env_frame = ttk.LabelFrame(scroll_frame, text="Environment")
        env_frame.pack(fill=X, pady=(0, 10), padx=5)
        env_inner = ttk.Frame(env_frame, padding=10)
        env_inner.pack(fill=X)

        # Environment combobox
        env_row = ttk.Frame(env_inner)
        env_row.pack(fill=X, pady=5)

        ttk.Label(env_row, text="Environment", width=16, anchor=W).pack(side=LEFT)
        current_env = self.config.get_local("api", "environment", "prod") or "prod"
        self._env_var = ttk.StringVar(value=current_env)
        self._env_combo = ttk.Combobox(
            env_row,
            textvariable=self._env_var,
            values=["local", "preprod", "prod"],
            state="readonly",
            width=20,
        )
        self._env_combo.pack(side=LEFT, padx=(5, 0))
        self._env_combo.bind("<<ComboboxSelected>>", self._on_env_change)

        # Preprod Key entry (visible only when env == preprod)
        self._preprod_row = ttk.Frame(env_inner)

        ttk.Label(self._preprod_row, text="Preprod Key", width=16, anchor=W).pack(side=LEFT)
        self._preprod_entry = ttk.Entry(self._preprod_row, width=25)
        self._preprod_entry.pack(side=LEFT, padx=(5, 0))
        preprod_key = self.config.api_preprod_key() or ""
        if preprod_key:
            self._preprod_entry.insert(0, preprod_key)
        self._preprod_entry.bind("<FocusOut>", self._on_preprod_key_change)

        if current_env == "preprod":
            self._preprod_row.pack(fill=X, pady=5)

        # URL preview
        preview_row = ttk.Frame(env_inner)
        preview_row.pack(fill=X, pady=(10, 5))

        ttk.Label(preview_row, text="URL Preview", width=16, anchor=W).pack(side=LEFT, anchor=N)

        preview_text_frame = ttk.Frame(preview_row)
        preview_text_frame.pack(side=LEFT, fill=X, expand=True)

        api_url = self.config.api_base_url()
        web_url = self.config.web_base_url()

        self._api_url_label = ttk.Label(
            preview_text_frame,
            text=f"API: {api_url}",
            font=("Consolas", 9),
            bootstyle="secondary",
        )
        self._api_url_label.pack(anchor=W)

        self._web_url_label = ttk.Label(
            preview_text_frame,
            text=f"Web: {web_url}",
            font=("Consolas", 9),
            bootstyle="secondary",
        )
        self._web_url_label.pack(anchor=W)

        # Restart note
        self._restart_label = ttk.Label(
            env_inner,
            text="",
            bootstyle="warning",
            font=("Helvetica", 9, "italic"),
        )
        self._restart_label.pack(anchor=W, pady=(5, 0))

        # --- Section 3: Dev Settings ---
        dev_frame = ttk.LabelFrame(scroll_frame, text="Dev Settings")
        dev_frame.pack(fill=X, pady=(0, 10), padx=5)
        dev_inner = ttk.Frame(dev_frame, padding=10)
        dev_inner.pack(fill=X)

        for setting in self.config_manager.dev_settings:
            self._create_setting_row(dev_inner, "ui", setting)

    def _on_debug_toggle(self) -> None:
        """Toggle debug mode in conf_timod.json."""
        conf_path = self.config.conf_timod_path
        if not conf_path or not conf_path.is_file():
            return

        try:
            with open(conf_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            data["debug"] = self._debug_var.get()
            with open(conf_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except (json.JSONDecodeError, OSError):
            pass

    def _on_run_tests(self) -> None:
        """Write run_test.flag to exchange dir."""
        flag_path = self.config.test_flag_path
        if not flag_path:
            return

        if flag_path.is_file():
            self._test_btn.configure(text="Test already pending")
            self.after(2000, lambda: self._test_btn.configure(text="Run Tests"))
            return

        try:
            flag_path.parent.mkdir(parents=True, exist_ok=True)
            # Clean up previous test artifacts
            done_path = flag_path.with_suffix(".done")
            report_path = flag_path.parent / "test_report.json"
            for old_file in (done_path, report_path):
                if old_file.is_file():
                    old_file.unlink()
            flag_path.write_text("")
            self._test_btn.configure(text="Flag sent!")
            self.after(2000, lambda: self._test_btn.configure(text="Run Tests"))
        except OSError:
            pass

    def _on_env_change(self, event=None) -> None:
        """Handle environment combobox change."""
        env = self._env_var.get()
        self.config.set_local("api", "environment", env)

        # Show/hide preprod key
        if env == "preprod":
            self._preprod_row.pack(fill=X, pady=5)
        else:
            self._preprod_row.pack_forget()

        # Update URL preview
        self._update_url_preview()

        # Show restart note
        self._restart_label.configure(text="Restart required to apply environment change")

    def _on_preprod_key_change(self, event=None) -> None:
        """Save preprod key on focus out."""
        value = self._preprod_entry.get()
        self.config.set_local("api", "preprod_key", value)

    def _update_url_preview(self) -> None:
        """Update the URL preview labels based on current environment."""
        api_url = self.config.api_base_url()
        web_url = self.config.web_base_url()
        self._api_url_label.configure(text=f"API: {api_url}")
        self._web_url_label.configure(text=f"Web: {web_url}")

    def _create_setting_row(self, parent, config_name: str, setting: SettingDef) -> None:
        """Create a row for a single setting.

        Args:
            parent: Parent frame.
            config_name: 'master', 'pipeline', or 'ui'
            setting: Setting definition.
        """
        row = ttk.Frame(parent)
        row.pack(fill=X, pady=5)

        # Label
        label_text = setting.label
        if setting.restart_required:
            label_text += " *"

        label = ttk.Label(row, text=label_text, width=18, anchor=W)
        label.pack(side=LEFT)

        # Create appropriate widget based on type
        widget = self._create_widget_for_type(row, setting)
        widget.pack(side=LEFT, fill=X, expand=True)

        # Store reference
        key = (config_name, setting.section, setting.key)
        self._widgets[key] = widget

        # Description tooltip (if any)
        if setting.description:
            desc = ttk.Label(
                row,
                text="(?)",
                bootstyle="secondary",
                cursor="question_arrow",
            )
            desc.pack(side=LEFT, padx=(5, 0))
            # Simple tooltip using binding
            desc.bind("<Enter>", lambda e, d=setting.description: self._show_tooltip(e, d))
            desc.bind("<Leave>", self._hide_tooltip)

    def _create_widget_for_type(self, parent, setting: SettingDef):
        """Create appropriate widget for setting type.

        Args:
            parent: Parent frame.
            setting: Setting definition.

        Returns:
            Widget instance.
        """
        if setting.setting_type in ("folder", "file"):
            return PathEntry(parent, setting_type=setting.setting_type)

        elif setting.setting_type == "choice":
            combo = ttk.Combobox(
                parent,
                values=setting.choices or [],
                state="readonly",
                width=20,
            )
            return combo

        elif setting.setting_type == "bool":
            var = ttk.BooleanVar()
            check = ttk.Checkbutton(parent, variable=var)
            check.var = var  # Store reference
            return check

        else:  # string, int, float
            entry = ttk.Entry(parent, width=25)
            return entry

    def _create_footer(self) -> None:
        """Create footer with Save/Reset buttons."""
        footer = ttk.Frame(self)
        footer.pack(fill=X, pady=(10, 0))

        # Status message
        self.status_label = ttk.Label(footer, text="")
        self.status_label.pack(side=LEFT)

        # Buttons (right-aligned)
        btn_frame = ttk.Frame(footer)
        btn_frame.pack(side=RIGHT)

        self.reset_btn = ttk.Button(
            btn_frame,
            text=t("common.reset"),
            command=self._on_reset,
            bootstyle=SECONDARY,
            width=12,
        )
        self.reset_btn.pack(side=LEFT, padx=(0, 10))

        self.save_btn = ttk.Button(
            btn_frame,
            text=t("common.save"),
            command=self._on_save,
            bootstyle=SUCCESS,
            width=12,
        )
        self.save_btn.pack(side=LEFT)

    def _load_values(self) -> None:
        """Load current values into all widgets."""
        for (config_name, section, key), widget in self._widgets.items():
            value = self.config_manager.get(config_name, section, key, "")
            self._set_widget_value(widget, value)

    def _set_widget_value(self, widget, value: str) -> None:
        """Set value on a widget.

        Args:
            widget: Widget instance.
            value: Value to set.
        """
        if isinstance(widget, PathEntry):
            widget.set(value)
        elif isinstance(widget, ttk.Combobox):
            widget.set(value)
        elif isinstance(widget, ttk.Checkbutton):
            widget.var.set(value.lower() in ("true", "1", "yes"))
        elif isinstance(widget, ttk.Entry):
            widget.delete(0, END)
            widget.insert(0, value)

    def _get_widget_value(self, widget) -> str:
        """Get value from a widget.

        Args:
            widget: Widget instance.

        Returns:
            Value as string.
        """
        if isinstance(widget, PathEntry):
            return widget.get()
        elif isinstance(widget, ttk.Combobox):
            return widget.get()
        elif isinstance(widget, ttk.Checkbutton):
            return "true" if widget.var.get() else "false"
        elif isinstance(widget, ttk.Entry):
            return widget.get()
        return ""

    def _on_save(self) -> None:
        """Handle save button click."""
        # Collect all values
        restart_needed = False

        for (config_name, section, key), widget in self._widgets.items():
            new_value = self._get_widget_value(widget)
            old_value = self.config_manager.get(config_name, section, key, "")

            if new_value != old_value:
                self.config_manager.set(config_name, section, key, new_value)

                # Check if restart needed
                setting = self._find_setting(config_name, section, key)
                if setting and setting.restart_required:
                    restart_needed = True

        # Validate before saving
        all_errors = []
        for config_name in ["master", "pipeline", "ui"]:
            errors = self.config_manager.validate_all(config_name)
            all_errors.extend(errors)

        if all_errors:
            error_msg = t("settings.validation_errors_prefix")
            for setting, result in all_errors:
                error_msg += t("settings.validation_error_line", label=setting.label, message=result.message)
            messagebox.showerror(t("settings.validation_errors_title"), error_msg)
            return

        # Save all modified configs
        if self.config_manager.has_changes():
            results = self.config_manager.save_all()
            failed = [k for k, v in results.items() if not v]

            if failed:
                messagebox.showerror(t("settings.save_error_title"), t("settings.save_error_message", configs=", ".join(failed)))
                return

            self.status_label.configure(text=t("settings.saved"), bootstyle=SUCCESS)

            if restart_needed:
                messagebox.showinfo(
                    t("settings.restart_required_title"),
                    t("settings.restart_required_message")
                )
        else:
            self.status_label.configure(text=t("settings.no_changes"), bootstyle=SECONDARY)

    def _on_reset(self) -> None:
        """Handle reset button click."""
        if self.config_manager.has_changes():
            if not messagebox.askyesno(t("settings.confirm_reset_title"), t("settings.confirm_reset_message")):
                return

        self.config_manager.reload()
        self._load_values()
        self.status_label.configure(text=t("settings.reloaded"), bootstyle=INFO)

    def _find_setting(self, config_name: str, section: str, key: str) -> SettingDef:
        """Find setting definition by config/section/key.

        Args:
            config_name: 'master', 'pipeline', or 'ui'
            section: Config section
            key: Config key

        Returns:
            SettingDef or None.
        """
        # Search across all setting lists
        all_settings = (
            self.config_manager.master_settings
            + self.config_manager.pipeline_settings
            + self.config_manager.ui_settings
            + self.config_manager.dev_settings
        )

        for setting in all_settings:
            if setting.section == section and setting.key == key:
                return setting
        return None

    # Tooltip helpers
    _tooltip = None

    def _show_tooltip(self, event, text: str) -> None:
        """Show tooltip near widget."""
        if self._tooltip:
            self._tooltip.destroy()

        x = event.widget.winfo_rootx() + 20
        y = event.widget.winfo_rooty() + 20

        self._tooltip = ttk.Toplevel(self)
        self._tooltip.wm_overrideredirect(True)
        self._tooltip.wm_geometry(f"+{x}+{y}")

        label = ttk.Label(
            self._tooltip,
            text=text,
            background="#ffffe0",
            relief=SOLID,
            borderwidth=1,
            padding=5,
        )
        label.pack()

    def _hide_tooltip(self, event) -> None:
        """Hide tooltip."""
        if self._tooltip:
            self._tooltip.destroy()
            self._tooltip = None
