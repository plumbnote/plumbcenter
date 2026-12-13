"""Updates page: GitHub Releases check for PlumbCenter and every Plumbnote app, with one-click update."""

from __future__ import annotations

import os
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ... import selfupdate, updater
from ...registry import get_app
from . import apps as _apps
from ..tasks import run_in_background
from ..widgets.badge import Badge
from ..widgets.toast import ToastManager

_TONES = {"update": "warning", "up-to-date": "success", "error": "danger", "ahead": "info",
          "no-release": "neutral", "unknown": "info"}
_LABELS = {"update": "Update available", "up-to-date": "Up to date", "error": "Check failed",
           "ahead": "Not a release",
           "no-release": "No release", "unknown": "Latest known"}


class UpdateRow(QFrame):
    def __init__(self, status: "updater.UpdateStatus", on_update: Callable[[str], None],
                 on_notes: Callable[[str], None], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.status = status
        self.setProperty("panel", True)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(12)

        col = QVBoxLayout()
        col.setSpacing(2)
        name = QLabel(status.name, self)
        name.setStyleSheet("font-weight: 600;")
        detail = QLabel(status.message or "", self)
        detail.setProperty("role", "muted")
        detail.setWordWrap(True)
        col.addWidget(name)
        col.addWidget(detail)
        lay.addLayout(col, 1)

        inst = f"Installed {status.current}" if status.current else ("Installed" if status.installed else "Not installed")
        ver = QLabel(f"{inst}  ·  Latest {status.latest or '-'}", self)
        ver.setProperty("role", "muted")
        if status.release is not None:
            meta = []
            if status.release.published_at:
                meta.append(str(status.release.published_at)[:10])
            asset = updater.pick_asset(status.release)
            if asset is not None:
                meta.append(asset.name)
            if meta:
                ver.setText(f"{ver.text()}  ·  {'  ·  '.join(meta)}")
                ver.setToolTip("\n".join(meta))
        lay.addWidget(ver)

        self.badge = Badge(_LABELS.get(status.state, status.state), _TONES.get(status.state, "neutral"), parent=self)
        self.badge.setToolTip(status.message)
        lay.addWidget(self.badge)

        self.notes_btn = QPushButton("Release notes", self)
        self.notes_btn.setProperty("variant", "ghost")
        self.notes_btn.setEnabled(bool(status.release_url))
        self.notes_btn.clicked.connect(lambda: on_notes(status.release_url or ""))
        lay.addWidget(self.notes_btn)

        is_hub = status.app_id == updater.HUB_ID
        # The installed PlumbCenter.exe replaces itself and restarts; a pip/source hub downloads the zip.
        self_update = is_hub and selfupdate.hub_install_dir() is not None
        label = ("Update PlumbCenter" if self_update else "Download") if is_hub else \
            ("Update" if status.installed else "Install")
        self.action_btn = QPushButton(label, self)
        self.action_btn.setProperty("variant", "primary")
        self.action_btn.setAccessibleName(f"{label} {status.name}")
        # Hub: only when a newer release exists (Windows build). Apps: update on a newer release,
        # install when missing; both go to the release tag, or the default branch with no release.
        if is_hub:
            self.action_btn.setEnabled(status.update_available and updater.hub_download_supported())
        else:
            self.action_btn.setEnabled(status.update_available or not status.installed)
            target = f"release {status.latest}" if status.latest else "the default branch (no release yet)"
            self.action_btn.setToolTip(f"{label} to {target}")
        self.action_btn.clicked.connect(lambda: on_update(status.app_id))
        lay.addWidget(self.action_btn)


class UpdatesPage(QWidget):
    def __init__(self, workspace_root: Path, toast: ToastManager,
                 checker: Optional[Callable[..., List[Any]]] = None,
                 apply: Optional[Callable[..., Dict[str, Any]]] = None,
                 parent: Optional[QWidget] = None,
                 cache_path: Optional[Path] = None) -> None:
        super().__init__(parent)
        self._workspace_root = Path(workspace_root)
        self._toast = toast
        self._checker = checker or updater.check_updates
        self._apply = apply or updater.apply_update
        self._cache_path = Path(cache_path) if cache_path else None
        self._checked = False
        self._in_flight = False
        self._rows: Dict[str, UpdateRow] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 16)
        root.setSpacing(12)
        header = QHBoxLayout()
        col = QVBoxLayout()
        col.setSpacing(2)
        title = QLabel("Updates", self)
        title.setProperty("role", "pageTitle")
        sub = QLabel("Checks GitHub Releases for PlumbCenter and the Plumbnote apps. Nothing is installed without a click.", self)
        sub.setProperty("role", "pageSubtitle")
        self.last_checked_label = QLabel("Last checked: not yet", self)
        self.last_checked_label.setProperty("role", "muted")
        col.addWidget(title)
        col.addWidget(sub)
        col.addWidget(self.last_checked_label)
        header.addLayout(col, 1)
        self.summary_badge = Badge("Not checked", "neutral", parent=self)
        header.addWidget(self.summary_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        self.check_btn = QPushButton("Check for updates", self)
        self.check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_btn.clicked.connect(self.check)
        header.addWidget(self.check_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addLayout(header)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget(scroll)
        self.list_layout = QVBoxLayout(host)
        self.list_layout.setContentsMargins(0, 4, 8, 12)
        self.list_layout.setSpacing(10)
        self.list_layout.addStretch(1)
        scroll.setWidget(host)
        root.addWidget(scroll, 1)

    def set_workspace_root(self, new_root: Path) -> None:
        self._workspace_root = Path(new_root)

    def on_activated(self) -> None:
        if not self._checked:
            self.check()

    def check(self) -> None:
        if self._in_flight:
            return
        self._in_flight = True
        self.check_btn.setEnabled(False)
        self.summary_badge.set_badge("Checking...", "neutral")

        def _err(msg: str) -> None:
            self.summary_badge.set_badge("Check failed", "danger")
            self._toast.error(f"Update check failed: {msg}")

        run_in_background(self._checker, self._workspace_root,
                          on_success=self._show, on_error=_err, on_done=self._done)

    def _done(self) -> None:
        self._in_flight = False
        self.check_btn.setEnabled(True)

    def _show(self, statuses: List["updater.UpdateStatus"]) -> None:
        self._checked = True
        checked_at = None
        try:
            checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            updater.save_cache(statuses, path=self._cache_path, generated_at=checked_at)
        except Exception:  # noqa: BLE001 - caching must never break the page
            checked_at = None
        if checked_at:
            self.last_checked_label.setText(f"Last checked: {checked_at}")
            self.last_checked_label.setToolTip("Saved locally in the PlumbCenter state folder")
        for row in self._rows.values():
            row.setParent(None)
            row.deleteLater()
        self._rows = {}
        for i, st in enumerate(statuses):
            row = UpdateRow(st, self._on_update, self._open_url, self)
            self._rows[st.app_id] = row
            self.list_layout.insertWidget(i, row)
        n = sum(1 for s in statuses if s.update_available)
        errs = sum(1 for s in statuses if s.state == "error")
        if n:
            self.summary_badge.set_badge(f"{n} update{'s' if n != 1 else ''} available", "warning")
        elif statuses and errs == len(statuses):
            self.summary_badge.set_badge("GitHub unreachable", "danger")
        else:
            self.summary_badge.set_badge("No updates available", "success")

    def _open_url(self, url: str) -> None:
        if url.startswith("https://github.com/"):
            webbrowser.open(url)

    def _on_update(self, app_id: str) -> None:
        row = self._rows.get(app_id)
        if row is None:
            return
        spec = get_app(app_id)
        if spec is not None and not row.status.installed and not _apps.confirm_runs_code(
                self, f"Install {spec.name}", f"Download {spec.name} from GitHub?",
                _apps._INSTALL_NOTE.format(url=spec.clone_url), "Install"):
            return
        row.action_btn.setEnabled(False)
        row.action_btn.setText("Working...")
        name = row.status.name

        def _ok(res: Dict[str, Any]) -> None:
            if res.get("action") == "restarting":   # the helper swaps the folder once this process exits
                self._toast.success(f"Installing PlumbCenter {res.get('tag')}; it restarts in a moment.")
                from PySide6.QtCore import QTimer
                from PySide6.QtWidgets import QApplication
                QTimer.singleShot(1500, getattr(self.window(), "quit_app", QApplication.quit))
                return
            if res.get("action") == "downloaded":
                folder = Path(res["path"]).parent
                self._toast.success(f"Downloaded {res.get('tag')} (SHA-256 matches the release; the file "
                                    f"is not code-signed). Run it from {folder}")
                try:
                    if os.name == "nt":
                        os.startfile(str(folder))  # type: ignore[attr-defined]
                except OSError:
                    pass
            else:
                where = f" ({res['ref']} at {res['commit']})" if res.get("commit") else ""
                self._toast.success(f"{name}: {res.get('action', 'updated')}{where} {res.get('notice') or ''}".strip())
            self.check()

        def _err(msg: str) -> None:
            self._toast.error(f"{name}: {msg}")
            self.check()

        run_in_background(self._apply, app_id, root=self._workspace_root, on_success=_ok, on_error=_err)
