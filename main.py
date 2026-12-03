"""
Main application - GUI for launching local scripts.
"""
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

# Shared UI kit lives in the libs/tkinter-ui-kit git submodule. Make it importable
# even when it was not pip-installed (pip install -e "libs/tkinter-ui-kit[qt]").
_UI_KIT_DIR = Path(__file__).resolve().parent / "libs" / "tkinter-ui-kit"
if _UI_KIT_DIR.is_dir() and str(_UI_KIT_DIR) not in sys.path:
    sys.path.insert(0, str(_UI_KIT_DIR))

from PyQt6 import sip
from PyQt6.QtCore import QEvent, QObject, Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QTabWidget,
    QWidget,
)

from qt_ui_kit import (
    LogView,
    ScrollableFrame,
    accent_label,
    apply_theme,
    call_in_ui,
    dim_label,
    font,
    hbox,
    mono_label,
    set_role,
    set_variant,
    title_label,
    vbox,
)
from qt_ui_kit.theme import FONT_MONO, SPACE_LG, SPACE_MD, SPACE_SM, SPACE_XL, SPACE_XS

from config import DEFAULT_TAB, Config
from script_runner import ScriptRunner


def _separator() -> QFrame:
    """Horizontal separator line (ttk.Separator)."""
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    return line


def _clipping(label: QLabel) -> QLabel:
    """Let a label be narrower than its text so long text is clipped, not the card."""
    label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    label.setMinimumWidth(0)
    return label


class ScriptLauncherApp(QMainWindow):
    """Main GUI application for launching scripts."""

    def __init__(self, config_path: Optional[Path] = None, parent: Optional[QWidget] = None):
        """
        Initialize the application.

        Args:
            config_path: Path to config.json file
            parent: Optional parent widget
        """
        super().__init__(parent)
        self.runner = ScriptRunner()
        self.last_status = {}
        self.logs_widget = None
        self._wheel_router = None
        self.config_ok = False

        # Load configuration
        try:
            self.config = Config(config_path)
        except Exception as e:
            QMessageBox.critical(self, "Configuration Error", f"Failed to load config: {e}")
            return
        self.config_ok = True

        # Configure window
        self.setWindowTitle(self.config.app_title)
        self.resize(self.config.window_width, self.config.window_height)
        self.setMinimumSize(600, 400)

        # Set icon if provided
        if self.config.app_icon and self.config.app_icon.exists():
            try:
                self.setWindowIcon(QIcon(str(self.config.app_icon)))
            except Exception:
                pass

        # Build UI
        self._build_ui()
        self._load_scripts()

    @property
    def root(self) -> "ScriptLauncherApp":
        """The window itself (the Tk version exposed its root window as `root`)."""
        return self

    def _build_ui(self):
        """Build the user interface."""
        main_widget = QWidget()
        self.setCentralWidget(main_widget)
        main_layout = vbox(spacing=0, parent=main_widget)

        # Header
        main_layout.addLayout(self._build_header())

        # Separator
        main_layout.addSpacing(SPACE_MD)
        main_layout.addWidget(_separator())
        main_layout.addSpacing(SPACE_MD)

        # Content area: scripts on left, logs on right (equal shares, like two expanding packs)
        content = hbox(spacing=SPACE_XL, margins=(SPACE_XL, SPACE_MD, SPACE_XL, SPACE_MD))
        self._build_scripts_area(content)
        self._build_logs_area(content)
        main_layout.addLayout(content, 1)

        # Status bar
        main_layout.addLayout(self._build_status_bar())

    def _build_header(self):
        """Build the header section."""
        title = title_label(self.config.app_title)
        desc = dim_label("Click any button below to launch a script")
        return vbox(title, desc, spacing=0, margins=(SPACE_XL, SPACE_LG, SPACE_XL, SPACE_XS))

    def _build_scripts_area(self, parent_layout):
        """Build the tabbed scripts area on the left (one scrollable list per tab)."""
        # Notebook holding one tab per theme
        self.notebook = QTabWidget()
        parent_layout.addWidget(self.notebook, 1)

        # Scroll area of each tab, keyed by tab name
        self.tab_scroll_areas: Dict[str, ScrollableFrame] = {}

        # Mouse wheel scrolls the list of the selected tab from anywhere in the window
        self._wheel_router = _TabWheelRouter(self)
        QApplication.instance().installEventFilter(self._wheel_router)

    def _create_scrollable_tab(self, tab_name: str):
        """
        Add a tab with a scrollable area to the notebook.

        Args:
            tab_name: Label shown on the tab

        Returns:
            The layout to add script cards to
        """
        scroll = ScrollableFrame(padding=0, spacing=SPACE_SM)
        scroll.get_layout().setContentsMargins(0, SPACE_MD, 0, 0)
        # "&" marks a mnemonic in Qt tab titles: double it so it is shown as typed
        self.notebook.addTab(scroll, tab_name.replace("&", "&&"))
        self.tab_scroll_areas[tab_name] = scroll
        return scroll.get_layout()

    def current_scroll_area(self) -> Optional[ScrollableFrame]:
        """Scroll area of the selected tab."""
        widget = self.notebook.currentWidget()
        return widget if isinstance(widget, ScrollableFrame) else None

    def _build_logs_area(self, parent_layout):
        """Build the logs/output textarea on the right."""
        logs_title = accent_label("Execution Logs")

        # Kit LogView (read-only, word-wrapped). 24 lines like the Tk version's default height.
        self.logs_widget = LogView(height=24, wrap=True)
        self.logs_widget.text.setFont(font(FONT_MONO))

        clear_btn = QPushButton("Clear Logs")
        clear_btn.clicked.connect(lambda _checked=False: self._clear_logs())

        logs_container = vbox(spacing=SPACE_XS)
        logs_container.addWidget(logs_title)
        logs_container.addWidget(self.logs_widget, 1)
        logs_container.addWidget(clear_btn, 0, Qt.AlignmentFlag.AlignHCenter)
        parent_layout.addLayout(logs_container, 1)

    def _build_status_bar(self):
        """Build the status bar."""
        self.status_label = dim_label("Ready")
        return vbox(
            _separator(),
            self.status_label,
            spacing=SPACE_MD,
            margins=(SPACE_XL, SPACE_XS, SPACE_XL, SPACE_LG),
        )

    def _load_scripts(self):
        """Load scripts from configuration and create buttons."""
        tabs = self.config.get_tabs()
        script_paths = self.config.get_script_paths()

        if not tabs:
            layout = self._create_scrollable_tab(DEFAULT_TAB)
            layout.addSpacing(SPACE_XL)
            layout.addWidget(dim_label("No scripts configured"), 0, Qt.AlignmentFlag.AlignHCenter)
            return

        for tab_name, scripts in tabs.items():
            tab_layout = self._create_scrollable_tab(tab_name)

            for i, script in enumerate(scripts):
                link_name = script["link_name"]
                script_path = script_paths[link_name]
                description = script.get("description", "No description")

                # Check if script can run
                can_run = self.runner.can_run(script_path)

                self._create_script_button(
                    tab_layout,
                    link_name,
                    script_path,
                    description,
                    can_run,
                    i == 0  # Is first item
                )

    def _create_script_button(
        self,
        parent,
        link_name: str,
        script_path: Path,
        description: str,
        can_run: bool,
        is_first: bool
    ):
        """
        Create a script button.

        Args:
            parent: Layout of the tab the card is added to
            link_name: Name/label for the button
            script_path: Path to the script
            description: Description of what the script does
            can_run: Whether the script can be run on this system
            is_first: Whether this is the first button (spacing comes from the layout)

        Returns:
            The launch button
        """
        card = QFrame()
        set_role(card, "card")

        # Left side - script name, description and path (clipped when too long,
        # so the button always stays visible)
        name_label = _clipping(accent_label(link_name))
        desc_label = _clipping(dim_label(description))
        path_label = _clipping(mono_label(f"📁 {script_path.name}"))
        left = vbox(name_label, 2, desc_label, SPACE_SM, path_label, spacing=0)

        # Right side - button
        if can_run:
            variant = "accent"
            btn_text = "▶ Launch"
            btn_command = lambda: self._on_script_launch(link_name, script_path)
        else:
            variant = "danger"
            btn_text = "⊘ Unavailable"
            btn_command = lambda: self._on_script_unavailable(script_path)

        button = QPushButton(btn_text)
        set_variant(button, variant)
        button.clicked.connect(lambda _checked=False: btn_command())
        # ttk width=15: at least 15 average characters wide
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance("0") * 15 + 2 * SPACE_MD)

        row = hbox(spacing=SPACE_MD * 2, margins=SPACE_MD, parent=card)
        row.addLayout(left, 1)
        row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
        parent.addWidget(card)
        return button

    def _on_script_launch(self, link_name: str, script_path: Path):
        """Handle script launch button click."""
        self._update_status(f"Launching: {link_name}...")
        self._append_log(f"\n{'='*60}")
        self._append_log(f"[{self._get_timestamp()}] Starting: {link_name}")
        self._append_log(f"Script: {script_path}")
        self._append_log(f"{'='*60}\n")

        # Run in a thread to keep UI responsive
        def run_script():
            success, message = self.runner.run(script_path)
            self.last_status[link_name] = (success, message)

            # Log the result
            status_icon = "✓" if success else "✗"

            # Update status in main thread
            call_in_ui(self._on_script_complete, link_name, success, message, status_icon)

        thread = threading.Thread(target=run_script, daemon=True)
        thread.start()

    def _on_script_complete(self, link_name: str, success: bool, message: str, status_icon: str):
        """Handle script completion."""
        self._update_status(message, is_error=not success)

        # Log completion
        self._append_log(f"[{self._get_timestamp()}] {status_icon} {message}")

        if success:
            print(f"✓ {message}")
        else:
            print(f"✗ {message}")
            QMessageBox.critical(self, link_name, message)

    def _on_script_unavailable(self, script_path: Path):
        """Handle click on unavailable script."""
        supported = self.runner.get_supported_extensions()
        suffix = script_path.suffix.lower()

        message = f"Cannot run {script_path.name}\n\n"
        message += f"File type: {suffix if suffix else '(no extension)'}\n"
        message += "Supported file types on this system:\n"

        for ext, available in supported.items():
            status = "✓ Available" if available else "✗ Not available"
            message += f"  {ext}: {status}\n"

        QMessageBox.warning(self, "Script Unavailable", message)

    def _append_log(self, message: str):
        """Append message to the logs textarea (auto-scrolls to the bottom)."""
        if self.logs_widget:
            self.logs_widget.append(message)

    def _clear_logs(self):
        """Clear the logs textarea."""
        if self.logs_widget:
            self.logs_widget.clear()

    @staticmethod
    def _get_timestamp() -> str:
        """Get current timestamp string."""
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _update_status(self, message: str, is_error: bool = False):
        """Update the status bar."""
        self.status_label.setText(message)
        set_role(self.status_label, "danger" if is_error else "success")


class _TabWheelRouter(QObject):
    """Application event filter: the mouse wheel scrolls the selected tab's list
    from anywhere in the launcher window (Tk version: bind_all("<MouseWheel>")).

    Wheel events over the selected list or over the logs pane keep their normal
    behaviour (they scroll that widget).
    """

    def __init__(self, app_window: ScriptLauncherApp):
        super().__init__(app_window)
        self._window = app_window

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if event.type() != QEvent.Type.Wheel or not isinstance(obj, QWidget):
            return False
        if obj.window() is not self._window:
            return False
        scroll = self._window.current_scroll_area()
        if scroll is None:
            return False
        logs = self._window.logs_widget
        if obj is scroll or scroll.isAncestorOf(obj) or (logs is not None and logs.isAncestorOf(obj)):
            return False
        QApplication.sendEvent(scroll.verticalScrollBar(), event)
        return True


def main():
    """Main entry point."""
    app = QApplication(sys.argv)
    apply_theme(app)
    window = ScriptLauncherApp()
    if not window.config_ok:
        return
    window.show()
    exit_code = app.exec()
    # Destroy the window while the QApplication still exists: the launch-button
    # callbacks keep a reference to it, so Python would otherwise free it only at
    # interpreter shutdown, after the QApplication, which crashes on exit.
    sip.delete(window)
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
