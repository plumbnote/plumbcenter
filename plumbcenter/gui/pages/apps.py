"""Apps Hub page: card grid for the Plumbnote apps in the registry."""

from __future__ import annotations

import os
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ... import discovery, installer, runner, shortcuts, updater
from ...discovery import AppStatus, find_checkout
from ...nextstep import next_step
from ...providers.catalog import PROVIDERS
from ...registry import REGISTRY, get_app
from plumbnote_common.qt.widgets import Banner, EmptyState, Spinner

from ..tasks import run_in_background
from ..widgets.app_card import AppCard
from ..widgets.badge import Badge
from ..widgets.log_view import LogViewerDialog
from ..widgets.toast import ToastManager

try:
    import shiboken6
except Exception:  # pragma: no cover - optional runtime guard
    shiboken6 = None


def _widget_alive(widget: Any) -> bool:
    """True unless the C++ side of a Qt object has already been deleted."""
    if widget is None:
        return False
    if shiboken6 is None:
        return True
    try:
        return shiboken6.isValid(widget)
    except RuntimeError:
        return False


_INSTALL_NOTE = ("PlumbCenter clones {url} at its latest GitHub release, or at the default branch "
                 "when it has no release. Launch and Set up later run that code on this computer.")
_SETUP_NOTE = ("Set up creates a .venv in {path} and runs pip install there: packages are resolved "
               "from PyPI (not pinned) and their build scripts run. Node apps also get npm ci. "
               "Only continue if you trust this app and its dependencies.")


def confirm_runs_code(parent: QWidget, title: str, text: str, detail: str, ok_label: str) -> bool:
    """Ask before a click downloads third-party code or runs it (clone, pip/npm install)."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setText(text)
    box.setInformativeText(detail)
    ok = box.addButton(ok_label, QMessageBox.ButtonRole.AcceptRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    box.exec()
    return box.clickedButton() is ok


def _try_get_provider_defaults(provider_store=None) -> Dict[str, str]:
    """Read per-app default provider map without hard-failing if providers module is absent."""
    try:
        store = provider_store
        if store is None:
            from ...providers.store import ProviderStore

            store = ProviderStore()
        return dict(store.defaults() or {})
    except Exception:  # noqa: BLE001
        return {}


def _ignored_files_box(parent: QWidget, name: str, ignored: List[str]):
    """Second uninstall dialog. Lists *every* file that will be deleted, in a scrollable area."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(f"Delete your files in {name}?")
    box.setText(f"These {len(ignored)} files exist nowhere else. They will be permanently deleted:")
    listing = QPlainTextEdit("\n".join(ignored), box)
    listing.setReadOnly(True)
    listing.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
    listing.setMinimumSize(460, 160)
    layout = box.layout()   # QMessageBox lays out in a QGridLayout; add the list under the text
    layout.addWidget(listing, layout.rowCount(), 0, 1, layout.columnCount())
    delete_btn = box.addButton("Delete these files too", QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
    return box, delete_btn


class AppsPage(QWidget):
    """Main Apps hub page: one card per installable Plumbnote app."""

    def __init__(
        self,
        workspace_root: Path,
        toast: ToastManager,
        provider_store=None,
        on_open_providers: Optional[Callable[[str], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._workspace_root = Path(workspace_root)
        self._toast = toast
        self._provider_store = provider_store
        self._on_open_providers = on_open_providers

        self._cards: Dict[str, AppCard] = {}
        self._statuses: Dict[str, AppStatus] = {}
        self._health_map: Dict[str, Dict[str, Any]] = {}
        self._running_map: Dict[str, Dict[str, Any]] = {}
        self._provider_defaults: Dict[str, str] = {}
        self._filter_mode = "all"
        self._log_dialogs: Dict[str, LogViewerDialog] = {}
        self._refresh_in_flight = False
        self._poll_in_flight = False
        self._layout_key: Optional[tuple] = None
        self._launches: Dict[int, tuple] = {}   # pid -> (app_id, action, started_at) until it settles

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 16)
        root.setSpacing(14)

        # Header
        header = QHBoxLayout()
        header.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel("Apps", self)
        title.setProperty("role", "pageTitle")
        subtitle = QLabel("Install, update and launch the Plumbnote apps.", self)
        subtitle.setProperty("role", "pageSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col, 1)

        self.spinner = Spinner(parent=self)
        header.addWidget(self.spinner, 0, Qt.AlignmentFlag.AlignVCenter)
        self.summary_badge = Badge("Scanning...", "neutral", parent=self)
        header.addWidget(self.summary_badge, 0, Qt.AlignmentFlag.AlignVCenter)

        self.refresh_btn = QPushButton("Refresh", self)
        self.refresh_btn.setToolTip("Rescan workspace checkouts and running processes")
        self.refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.refresh_btn.clicked.connect(self.refresh)
        header.addWidget(self.refresh_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        root.addLayout(header)

        # Error state: the scan failed (unreadable workspace, git missing...). Cards keep their last state.
        self.error_banner = Banner("danger", "", "Retry", parent=self)
        self.error_banner.action_clicked.connect(self.refresh)
        self.error_banner.hide()
        root.addWidget(self.error_banner)

        # Toolbar: search + filter buttons
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.search_input = QLineEdit(self)
        self.search_input.setAccessibleName("Filter apps")
        self.search_input.setPlaceholderText("Filter apps")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(200)   # its sizeHint clipped the placeholder
        self.search_input.setMaximumWidth(320)
        self.search_input.textChanged.connect(self._apply_filters)
        toolbar.addWidget(self.search_input)

        toolbar.addSpacing(4)

        segmented = QFrame(self)
        segmented.setProperty("segmented", True)
        seg_layout = QHBoxLayout(segmented)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)
        self._filter_buttons: Dict[str, QPushButton] = {}
        for key, label in (
            ("all", "All"),
            ("installed", "Installed"),
            ("available", "Available"),
        ):
            btn = QPushButton(label, segmented)
            btn.setProperty("segment", True)
            btn.setProperty("selected", key == "all")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c=False, k=key: self._set_filter(k))
            seg_layout.addWidget(btn)
            self._filter_buttons[key] = btn
        toolbar.addWidget(segmented)

        toolbar.addStretch(1)
        root.addLayout(toolbar)

        # Scrollable card grid
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.grid_host = QWidget(self.scroll)
        self.grid_layout = QGridLayout(self.grid_host)
        self.grid_layout.setContentsMargins(0, 4, 8, 12)
        self.grid_layout.setHorizontalSpacing(14)
        self.grid_layout.setVerticalSpacing(14)
        self.grid_layout.setColumnStretch(0, 1)
        self.grid_layout.setColumnStretch(1, 1)

        for spec in REGISTRY:
            card = AppCard(spec, self.grid_host)
            card.install_clicked.connect(self._on_install)
            card.update_clicked.connect(self._on_update)
            card.setup_clicked.connect(self._on_setup_venv)
            card.run_clicked.connect(self._on_run_action)
            card.start_clicked.connect(self._on_start_action)
            card.stop_clicked.connect(self._on_stop_action)
            card.logs_clicked.connect(self._on_open_logs)
            card.open_folder_clicked.connect(self._on_open_folder)
            card.uninstall_clicked.connect(self._on_uninstall)
            card.open_running_clicked.connect(self._on_open_running)
            card.provider_chip_clicked.connect(self._on_provider_chip)
            card.start_menu_clicked.connect(self._on_start_menu)
            self._cards[spec.id] = card

        self.empty_label = EmptyState("search", "No apps match", "Try another name, or show all apps.",
                                      "Show all apps", parent=self.grid_host)
        self.empty_label.action_clicked.connect(self._clear_filters)
        self.empty_label.setVisible(False)

        self.scroll.setWidget(self.grid_host)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        root.addWidget(self.scroll, 1)

        self._relayout_cards()

        # Running state comes from the same process table as the Processes page and the tray, polled
        # here so a card never says Running after its window closed, and a crash at launch is reported.
        self._proc_timer = QTimer(self)
        self._proc_timer.setInterval(self.POLL_MS)
        self._proc_timer.timeout.connect(self.poll_processes)
        self._proc_timer.start()

    POLL_MS = 1500

    def apply_tokens(self, tokens) -> None:
        for card in self._cards.values():
            card.apply_tokens(tokens)
        self.empty_label.set_icon_color(tokens.text_muted)
        self.spinner.set_icon_color(tokens.text_muted)

    def _clear_filters(self) -> None:
        self.search_input.clear()
        self._set_filter("all")

    def set_workspace_root(self, new_root: Path) -> None:
        self._workspace_root = Path(new_root)
        self.refresh()

    def on_activated(self) -> None:
        self.refresh()

    def _set_filter(self, mode: str) -> None:
        self._filter_mode = mode
        for key, btn in self._filter_buttons.items():
            btn.setProperty("selected", key == mode)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._apply_filters()

    def _apply_filters(self) -> None:
        self._relayout_cards()

    def _relayout_cards(self) -> None:
        query = self.search_input.text().strip().lower()
        visible_cards: List[AppCard] = []

        for spec in REGISTRY:
            card = self._cards[spec.id]
            st = self._statuses.get(spec.id)
            matches_query = (
                not query
                or query in spec.name.lower()
                or query in spec.tagline.lower()
                or query in spec.id.lower()
            )
            matches_filter = True
            if self._filter_mode == "installed":
                matches_filter = bool(st and st.installed)
            elif self._filter_mode == "available":
                matches_filter = not (st and st.installed)

            show = matches_query and matches_filter
            card.setVisible(show)
            if show:
                visible_cards.append(card)

        # Two columns only when the widest card fits in one at its minimum width (all its buttons
        # unclipped); otherwise one full-width column.
        need = max((c.minimumSizeHint().width() for c in visible_cards), default=0)
        m = self.grid_layout.contentsMargins()
        avail = self.scroll.viewport().width() - m.left() - m.right()
        cols = 2 if self.width() == 0 or avail >= 2 * need + self.grid_layout.horizontalSpacing() else 1
        key = (tuple(c.spec.id for c in visible_cards), cols)
        if key == self._layout_key:
            # Re-adding the cards re-parents and hides them for a moment; a click landing then is lost.
            # The check must come before the grid is emptied: 1.3.1 emptied it first and left every
            # card outside any layout, squashed at a stale size.
            return
        self._layout_key = key
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().setParent(self.grid_host)
        self.grid_layout.setColumnStretch(1, 1 if cols == 2 else 0)
        for idx, card in enumerate(visible_cards):
            self.grid_layout.addWidget(card, idx // cols, idx % cols, Qt.AlignmentFlag.AlignTop)

        self.empty_label.setVisible(len(visible_cards) == 0)
        if not visible_cards:
            self.grid_layout.addWidget(self.empty_label, 0, 0, 1, cols)
        else:
            self.grid_layout.setRowStretch((len(visible_cards) - 1) // cols + 1, 1)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._relayout_cards()

    def refresh(self) -> None:
        """Scan workspace, process statuses, health, and provider defaults off the UI thread."""
        if self._refresh_in_flight:
            return
        self._refresh_in_flight = True
        self.refresh_btn.setEnabled(False)
        self.spinner.start()
        root_path = self._workspace_root
        store = self._provider_store

        def _work() -> dict:
            statuses = discovery.scan(root_path)
            procs = runner.status()
            health_map: Dict[str, Dict[str, Any]] = {}
            for st in statuses:
                try:
                    health_map[st.id] = runner.health(st.id, root=root_path)
                except Exception:  # noqa: BLE001 - one bad checkout must not blank the page
                    pass
            defaults = _try_get_provider_defaults(store)
            provider_names = {p.id: p.name for p in PROVIDERS}
            cached = updater.cached_rows(statuses)
            hints = {st.id: next_step(st.id, st.installed, health_map.get(st.id), cached.get(st.id))["hint"]
                     for st in statuses}
            return {
                "statuses": statuses,
                "procs": procs,
                "health": health_map,
                "defaults": defaults,
                "provider_names": provider_names,
                "hints": hints,
            }

        def _on_ok(data: dict) -> None:
            statuses: List[AppStatus] = data["statuses"]
            procs: List[Dict[str, Any]] = data["procs"]
            self._health_map = data["health"]
            self._provider_defaults = data["defaults"]
            provider_names = data["provider_names"]

            self._statuses = {s.id: s for s in statuses}
            self._running_map = {p["app"]: p for p in procs}
            if _widget_alive(self.error_banner):
                self.error_banner.hide()

            self._update_summary()

            for st in statuses:
                card = self._cards.get(st.id)
                if card is None:
                    continue
                pid = self._provider_defaults.get(st.id)
                plabel = provider_names.get(pid, pid) if pid else None
                card.update_state(
                    st,
                    health=self._health_map.get(st.id),
                    running_proc=self._running_map.get(st.id),
                    provider_label=plabel,
                    next_hint=data["hints"].get(st.id),
                )
            self._relayout_cards()

        def _on_err(msg: str) -> None:
            if _widget_alive(self.error_banner):   # a persistent banner with Retry, not a toast that fades
                self.error_banner.show_message("danger", f"Could not scan {root_path}: {msg}", "Retry")

        def _on_done() -> None:
            self._refresh_in_flight = False
            if _widget_alive(self.refresh_btn):
                self.refresh_btn.setEnabled(True)
                self.spinner.stop()

        run_in_background(
            _work,
            on_success=_on_ok,
            on_error=_on_err,
            on_done=_on_done,
        )

    def _update_summary(self) -> None:
        if not _widget_alive(self.summary_badge) or not self._statuses:
            return
        installed_count = sum(1 for s in self._statuses.values() if s.installed)
        summary = f"{installed_count}/{len(self._statuses)} installed"
        if self._running_map:
            summary += f" · {len(self._running_map)} running"
        self.summary_badge.set_badge(summary, "info" if installed_count else "neutral")

    def poll_processes(self) -> None:
        """Re-read the process table; update Running/Stop and the header, and report launch crashes."""
        if self._poll_in_flight or (not self.isVisible() and not self._launches):
            return
        self._poll_in_flight = True

        def _done() -> None:
            self._poll_in_flight = False

        run_in_background(runner.status, on_success=self._apply_procs, on_done=_done)

    def _apply_procs(self, procs: List[Dict[str, Any]]) -> None:
        self._check_launches()
        running = {p["app"]: p for p in procs}
        old = self._running_map
        if {k: (v.get("pid"), v.get("url")) for k, v in running.items()} != \
                {k: (v.get("pid"), v.get("url")) for k, v in old.items()}:
            self._running_map = running
            for app_id, card in self._cards.items():
                if _widget_alive(card):
                    card.set_running(running.get(app_id))
            self._update_summary()
            self._relayout_cards()   # Stop makes a card wider: it may need a column of its own

    def _check_launches(self) -> None:
        now = time.time()
        for pid, (app_id, action, started) in list(self._launches.items()):
            code = runner.launch_failed(pid, started, now)
            if code is not None:
                del self._launches[pid]
                self._report_launch_failure(app_id, action, code)
            elif runner.exit_code(pid) is not None or now - started > runner.LAUNCH_SETTLE_S:
                del self._launches[pid]   # ended cleanly, or it is up: nothing to report

    def _report_launch_failure(self, app_id: str, action: str, code: int) -> None:
        name = self._cards[app_id].spec.name if app_id in self._cards else app_id
        tail = runner.tail_log(app_id, action, lines=3).strip().splitlines()
        hint = f": {tail[-1][:160]}" if tail else ""
        self._toast.error(f"{name} closed right after it started (exit code {code}){hint}",
                          action=("View log", lambda: self._on_open_logs(app_id, action)))

    def _on_install(self, app_id: str) -> None:
        card = self._cards[app_id]
        if not confirm_runs_code(self, f"Install {card.spec.name}", f"Download {card.spec.name} from GitHub?",
                                 _INSTALL_NOTE.format(url=card.spec.clone_url), "Install"):
            return
        card.set_busy(True, "Cloning repository...")
        root_path = self._workspace_root

        def _on_ok(res: dict) -> None:
            self._toast.success(f"Installed {card.spec.name} ({res.get('ref')} at {res.get('commit')}) "
                                f"into {res.get('path', '')} {res.get('notice') or ''}".strip())
            self._add_start_menu_quietly(app_id)
            self.refresh()

        def _on_err(msg: str) -> None:
            self._toast.error(f"Install failed for {card.spec.name}: {msg}")

        run_in_background(
            updater.apply_update,   # release tag when there is one, else the default branch
            app_id,
            root=root_path,
            on_success=_on_ok,
            on_error=_on_err,
            on_done=lambda: card.set_busy(False),
        )

    def _on_uninstall(self, app_id: str) -> None:
        card = self._cards[app_id]
        st = self._statuses.get(app_id)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(f"Uninstall {card.spec.name}")
        box.setText(f"Delete {card.spec.name} from this computer?")
        box.setInformativeText(
            f"This deletes the folder {st.path if st else ''} including its .venv. "
            "Your provider keys and shared settings are kept. "
            "Nothing is deleted if the folder has uncommitted changes, unpushed commits or stashes, "
            "or was not installed by PlumbCenter."
        )
        delete_btn = box.addButton("Uninstall", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(QMessageBox.StandardButton.Cancel))
        box.exec()
        if box.clickedButton() is not delete_btn:
            return
        # Git-ignored files (.env, local databases) are user data: name them and ask again.
        try:
            ignored = installer.ignored_user_files(app_id, self._workspace_root)
        except installer.InstallError as exc:
            self._toast.error(f"Could not uninstall {card.spec.name}: {exc}")
            return
        if ignored:
            box2, delete_files_btn = _ignored_files_box(self, card.spec.name, ignored)
            box2.exec()
            if box2.clickedButton() is not delete_files_btn:
                return
        card.set_busy(True, "Uninstalling...")

        def _on_ok(res: dict) -> None:
            if shortcuts.supported() and res.get("path"):
                shortcuts.remove_if_inside(card.spec, Path(res["path"]))
            self._toast.success(f"Uninstalled {card.spec.name}")
            self.refresh()

        run_in_background(
            installer.uninstall,
            app_id,
            root=self._workspace_root,
            delete_ignored=bool(ignored),
            confirmed_ignored=ignored,   # files created after the prompt make it refuse
            on_success=_on_ok,
            on_error=lambda msg: self._toast.error(f"Could not uninstall {card.spec.name}: {msg}"),
            on_done=lambda: card.set_busy(False),
        )

    def _on_update(self, app_id: str) -> None:
        card = self._cards[app_id]
        card.set_busy(True, "Fetching & updating...")
        root_path = self._workspace_root

        def _on_ok(res: dict) -> None:
            action = res.get("action", "updated")
            self._toast.success(f"{card.spec.name}: {action} ({res.get('ref')} at {res.get('commit')}) "
                                f"{res.get('notice') or ''}".strip())
            self.refresh()

        def _on_err(msg: str) -> None:
            self._toast.error(f"Update failed for {card.spec.name}: {msg}")

        run_in_background(
            updater.apply_update,   # release tag when there is one, else the default branch
            app_id,
            root=root_path,
            on_success=_on_ok,
            on_error=_on_err,
            on_done=lambda: card.set_busy(False),
        )

    def _start_menu_checkout(self, app_id: str) -> Optional[Path]:
        st = self._statuses.get(app_id)
        return Path(st.path) if st and st.installed and st.path else None

    def _add_start_menu_quietly(self, app_id: str) -> None:
        """After Install or Set up: add the shortcut when there is something to open, else say nothing."""
        spec = self._cards[app_id].spec
        if not shortcuts.supported():
            return
        checkout = find_checkout(spec, Path(self._workspace_root))
        if shortcuts.plan(spec, checkout) is None:
            return

        run_in_background(shortcuts.add, spec, checkout,
                          on_success=lambda _sc: self._toast.success(f"Added {spec.name} to the Start menu"),
                          on_error=lambda msg: self._toast.warning(f"{spec.name}: {msg}"))

    def _on_start_menu(self, app_id: str) -> None:
        spec = self._cards[app_id].spec

        def _on_ok(_sc) -> None:
            self._toast.success(f"Added {spec.name} to the Start menu. Windows search finds it now.")
            self.refresh()

        run_in_background(shortcuts.add, spec, self._start_menu_checkout(app_id),
                          on_success=_on_ok,
                          on_error=lambda msg: self._toast.error(f"Could not add {spec.name} to the Start menu: {msg}"))

    def _on_setup_venv(self, app_id: str) -> None:
        card = self._cards[app_id]
        st = self._statuses.get(app_id)
        if not confirm_runs_code(self, f"Set up {card.spec.name}", f"Install {card.spec.name}'s dependencies?",
                                 _SETUP_NOTE.format(path=st.path if st else card.spec.name), "Set up"):
            return
        card.set_busy(True, "Setting up .venv & dependencies...")
        root_path = self._workspace_root

        def _on_ok(res: dict) -> None:
            msg = res.get("message") or "Virtual environment ready"
            self._toast.success(f"{card.spec.name}: {msg}")
            self._add_start_menu_quietly(app_id)   # the .venv is what the shortcut opens
            self.refresh()

        def _on_err(msg: str) -> None:
            self._toast.error(f"Set up failed for {card.spec.name}: {msg}")

        run_in_background(
            runner.setup_venv,
            app_id,
            root=root_path,
            on_success=_on_ok,
            on_error=_on_err,
            on_done=lambda: card.set_busy(False),
        )

    def _on_run_action(self, app_id: str, action_name: str) -> None:
        card = self._cards[app_id]
        card.set_busy(True, f"Running {action_name}...")
        root_path = self._workspace_root

        def _on_ok(res: dict) -> None:
            ok = res.get("ok", False)
            code = res.get("exit_code", 0)
            dur = res.get("duration_s", 0.0)
            if ok:
                self._toast.success(f"{card.spec.name} {action_name} finished ({dur:.1f}s)")
            else:
                self._toast.warning(f"{card.spec.name} {action_name} exited with code {code}")
            dlg = LogViewerDialog(
                app_id=app_id,
                app_name=card.spec.name,
                action_name=action_name,
                initial_text=res.get("output", "") or "(no output)",
                is_live=False,
                parent=self,
            )
            dlg.show()
            self._log_dialogs[f"{app_id}:{action_name}:static"] = dlg

        def _on_err(msg: str) -> None:
            self._toast.error(f"{card.spec.name} {action_name} failed: {msg}")

        run_in_background(
            runner.run_action,
            app_id,
            action_name,
            root=root_path,
            on_success=_on_ok,
            on_error=_on_err,
            on_done=lambda: card.set_busy(False),
        )

    def _on_start_action(self, app_id: str, action_name: str) -> None:
        card = self._cards[app_id]
        card.set_busy(True, f"Starting {action_name}...")
        root_path = self._workspace_root

        def _on_ok(res: dict) -> None:
            if res.get("pid"):
                self._launches[int(res["pid"])] = (app_id, action_name, res.get("started_at") or time.time())
            self._toast.success(f"Launched {card.spec.name}")
            self.refresh()

        def _on_err(msg: str) -> None:
            self._toast.error(f"Could not start {card.spec.name}: {msg}",
                              action=("View log", lambda: self._on_open_logs(app_id, action_name)))

        run_in_background(
            runner.start,
            app_id,
            action_name,
            root=root_path,
            on_success=_on_ok,
            on_error=_on_err,
            on_done=lambda: card.set_busy(False),
        )

    def _on_stop_action(self, app_id: str, action_name: str) -> None:
        card = self._cards[app_id]
        card.set_busy(True, f"Stopping {action_name}...")

        def _on_ok(_res: dict) -> None:
            self._toast.info(f"Stopped {card.spec.name} ({action_name})")
            self.refresh()

        def _on_err(msg: str) -> None:
            self._toast.error(f"Could not stop {card.spec.name}: {msg}")

        run_in_background(
            runner.stop,
            app_id,
            action_name,
            on_success=_on_ok,
            on_error=_on_err,
            on_done=lambda: card.set_busy(False),
        )

    def _on_open_logs(self, app_id: str, action_name: str) -> None:
        spec = get_app(app_id)
        app_name = spec.name if spec else app_id
        key = f"{app_id}:{action_name}"
        existing = self._log_dialogs.get(key)
        if existing is not None and existing.isVisible():
            existing.raise_()
            existing.activateWindow()
            return
        dlg = LogViewerDialog(
            app_id=app_id,
            app_name=app_name,
            action_name=action_name,
            is_live=True,
            on_stop=lambda: self._on_stop_action(app_id, action_name),
            parent=self,
        )
        self._log_dialogs[key] = dlg
        dlg.show()

    def _on_open_folder(self, app_id: str) -> None:
        st = self._statuses.get(app_id)
        if not st or not st.path:
            self._toast.warning("App is not installed locally.")
            return
        try:
            if os.name == "nt":
                os.startfile(st.path)  # type: ignore[attr-defined]
            else:
                webbrowser.open(f"file://{st.path}")
        except Exception as exc:  # noqa: BLE001
            self._toast.error(f"Could not open folder: {exc}")

    def _on_open_running(self, app_id: str) -> None:
        root_path = self._workspace_root

        def _on_ok(res: dict) -> None:
            opened = res.get("opened")
            if opened:
                self._toast.info(f"Opened {opened}")
            else:
                self._toast.warning("No launch URL or folder available yet.")

        run_in_background(
            runner.open_app,
            app_id,
            root=root_path,
            on_success=_on_ok,
            on_error=lambda msg: self._toast.error(f"Open failed: {msg}"),
        )

    def _on_provider_chip(self, app_id: str) -> None:
        if self._on_open_providers:
            self._on_open_providers(app_id)
