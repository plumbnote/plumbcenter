"""Run and manage app actions (short-lived runs and detached serves)."""

from __future__ import annotations

import contextlib
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional

from . import discovery, installer
from .registry import AppSpec, get_app, not_installed_message, unknown_app_message
from .discovery import _is_dirty, default_state_dir, hub_root, find_checkout
from .proc import NO_WINDOW

__all__ = ["RunnerError", "state_dir", "run_action", "start", "stop",
           "status", "open_app", "tail_log", "get_app", "setup_venv", "health", "restart"]


class RunnerError(Exception):
    def __init__(self, message: str = "", exit_code: int = 3) -> None:
        super().__init__(message)
        self.exit_code = exit_code   # README "Exit codes": 1 refused by a safety check, 2 bad input, 3 runtime


def state_dir() -> Path:
    return default_state_dir()


def _processes_file() -> Path:
    return state_dir() / "processes.json"


def _load_procs() -> dict:
    p = _processes_file()
    if not p.is_file():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _save_procs(data: dict) -> None:
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    p = _processes_file()
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, p)


@contextlib.contextmanager
def _procs_lock(wait: float = 10.0):
    """Serialise read-modify-write of processes.json across GUI threads and CLI processes,
    so one writer never drops another's record (and orphans a running app)."""
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    lock = d / "processes.lock"
    deadline = time.time() + wait
    while True:
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except (FileExistsError, PermissionError):   # Windows: PermissionError while a delete is pending
            try:
                if time.time() - lock.stat().st_mtime > 60:   # left by a crashed process; holders take < 10 s
                    lock.unlink()
                    continue
            except OSError:
                pass
            if time.time() > deadline:
                raise RunnerError(f"the process table is busy ({lock}); try again")
            time.sleep(0.05)
    try:
        yield
    finally:
        os.close(fd)
        try:
            lock.unlink()
        except OSError:
            pass


def _key(app_id: str, action_name: str) -> str:
    return f"{app_id}:{action_name}"


_children: Dict[int, "subprocess.Popen"] = {}   # processes this PlumbCenter started (also keeps POSIX children reapable)
_exit_codes: Dict[int, int] = {}                 # how those children ended, for launch-failure reports

LAUNCH_SETTLE_S = 5.0   # an app that exits non-zero this soon after Launch failed to start


def _poll_child(pid: int) -> Optional[bool]:
    """For a process this PlumbCenter started: True while it runs, False once it ended (its exit code is
    kept for exit_code()). None when it is not ours, so the caller falls back to the OS checks."""
    child = _children.get(int(pid))
    if child is None:
        return None
    code = child.poll()
    if code is None:
        return True
    _exit_codes[int(pid)] = code
    _children.pop(int(pid), None)
    return False


def exit_code(pid) -> Optional[int]:
    """Exit code of a process this PlumbCenter started, once it has ended; None while it runs or if it
    is not ours. Cheap (no subprocess): the GUI calls it on a timer after Launch."""
    if not pid:
        return None
    _poll_child(int(pid))
    return _exit_codes.get(int(pid))


def launch_failed(pid, started_at: float, now: Optional[float] = None) -> Optional[int]:
    """The exit code when a launched app ended non-zero within LAUNCH_SETTLE_S of starting, else None."""
    code = exit_code(pid)
    if code is None or code == 0:
        return None
    ended = time.time() if now is None else now
    return code if ended - started_at <= LAUNCH_SETTLE_S + 2 else None   # +2: the poll interval and a slow scan


def _process_name(pid: int) -> Optional[str]:
    """Image name of a live process (Windows only), "" if there is none, None if the check failed."""
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                             capture_output=True, text=True, timeout=10, **NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    for row in csv.reader(out.stdout.splitlines()):
        if len(row) >= 2 and row[1].strip() == str(pid):
            return row[0].lower()
    return ""


def _process_created(pid: int) -> Optional[str]:
    """Creation time of a live process as an opaque string, None if it cannot be read."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.OpenProcess.restype = wintypes.HANDLE
            handle = k32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return None
            try:
                times = [wintypes.FILETIME() for _ in range(4)]
                k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
                if not k32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                    return None
                return str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
            finally:
                k32.CloseHandle.argtypes = [wintypes.HANDLE]
                k32.CloseHandle(handle)
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(int(pid))],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError, AttributeError, ValueError):
        return None


_WINDOWS_CHECKS = 3


def _is_alive(pid, exe: Optional[str] = None, created: Optional[str] = None) -> Optional[bool]:
    """True if `pid` is our still-running process, False if it is gone, None if the check failed
    (keep the record then). `exe` (basename) and `created` (the creation time recorded at start)
    guard against PID reuse: another python.exe is not ours."""
    if not pid:
        return False
    ours = _poll_child(int(pid))   # our own child: its handle is exact and instant, and the PID can't be reused
    if ours is not None:
        return ours
    if created:
        now = _process_created(int(pid))   # None: gone or unreadable, the checks below decide
        if now is not None and now != created:
            return False
    if os.name == "nt":
        # One tasklist miss is not proof: a running app is forgotten only after 3 failed checks in a row.
        alive = None
        for attempt in range(_WINDOWS_CHECKS):
            if attempt:
                time.sleep(0.2)
            name = _process_name(int(pid))
            if name is not None:
                alive = bool(name) and (not exe or name == exe.lower())
                if alive:
                    return True
        return alive
    child = _children.get(int(pid))
    if child is not None:
        if child.poll() is not None:
            _children.pop(int(pid), None)
            return False
        return True
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def _require_app(app_id: str) -> AppSpec:
    app = get_app(app_id)
    if app is None:
        raise RunnerError(unknown_app_message(app_id), exit_code=2)
    return app


def _check_installed(app: AppSpec, root) -> Path:
    r = root if root is not None else hub_root()
    checkout = find_checkout(app, Path(r))
    if checkout is None:
        raise RunnerError(not_installed_message(app.id), exit_code=2)
    # Only run code cloned from the official repository: any folder with the right name under
    # the root (e.g. a stranger's "plumbgate" next to a source clone) must not be executed.
    try:
        problem = installer.origin_problem(app, checkout)
    except installer.InstallError as exc:
        problem = f"{app.id}: {exc}"
    if problem:
        raise RunnerError(f"{problem}. PlumbCenter only runs, starts and sets up checkouts of the "
                          "official repository; if you trust this folder, run it yourself.", exit_code=1)
    return checkout


def _validate_action(app: AppSpec, action_name: str, kind: str):
    action = app.action(action_name)
    if action is None:
        raise RunnerError(f"unknown action: {action_name}", exit_code=2)
    if action.kind != kind:
        raise RunnerError(f"action {action_name} is not {kind}", exit_code=2)
    return action


def _app_python(checkout: Path) -> str:
    """The app's own interpreter when "Set up" made a .venv, else the hub's."""
    for rel in ("Scripts/python.exe", "bin/python"):
        candidate = checkout / ".venv" / rel
        if candidate.is_file():
            return str(candidate)
    return _base_python()


def _windowed(python: str) -> str:
    """pythonw.exe next to ``python`` on Windows, when there is one.

    A venv's python.exe is a launcher that starts the real interpreter as its child; that child
    gets a new, empty console even when the launcher has none (Doctor opened one beside its window).
    """
    if os.name != "nt":
        return python
    candidate = Path(python).with_name("pythonw.exe")
    return str(candidate) if Path(python).name.lower() == "python.exe" and candidate.is_file() else python


def _base_python() -> str:
    if getattr(sys, "frozen", False):   # packaged exe: sys.executable is PlumbCenter.exe, not Python
        found = shutil.which("python") or shutil.which("python3")
        if found is None:
            raise RunnerError("Python was not found on PATH. Install Python 3.11+ first.")
        return found
    return sys.executable


def _required_python(checkout: Path):
    """(major, minor) floor from the app's pyproject ``requires-python``, or None."""
    # shortcut: reads only a ">=X.Y" floor, other specifiers are ignored; upgrade to
    # packaging.specifiers if an app ever caps its Python version.
    try:
        text = (checkout / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"requires-python\s*=\s*[\"'][^\"']*?>=\s*(\d+)\.(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else None


def _check_python_version(python: str, checkout: Path) -> None:
    """Refuse up front when ``python`` is older than the app needs, instead of a traceback later."""
    need = _required_python(checkout)
    if need is None:
        return
    if python == sys.executable:
        have = tuple(sys.version_info[:2])
    else:
        try:
            out = subprocess.run([python, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                                 capture_output=True, text=True, timeout=30, **NO_WINDOW)
            have = tuple(int(x) for x in out.stdout.strip().split("."))
        except (OSError, subprocess.SubprocessError, ValueError):
            return   # cannot tell: let the app report its own error
    if have < need:
        raise RunnerError(f"{checkout.name} needs Python {need[0]}.{need[1]} or newer, but {python} is "
                          f"Python {have[0]}.{have[1]}. Install a newer Python, then click Set up "
                          "(it builds the app's .venv with the Python PlumbCenter finds first).")


def _build_argv(action, checkout: Path) -> List[str]:
    """Registry argv with {python} expanded and the executable resolved to a full path."""
    for req in action.requires:
        if req != "python" and shutil.which(req) is None:
            raise RunnerError(f"missing required executable: {req}. Install it and make sure it is on PATH.")
    python = _app_python(checkout) if "{python}" in action.argv else None
    if python:
        _check_python_version(python, checkout)
        if getattr(action, "windowed", False):
            python = _windowed(python)
    argv = [python if tok == "{python}" else tok for tok in action.argv]
    if argv[0] != python:
        resolved = shutil.which(argv[0])
        if resolved is None:
            raise RunnerError(f"missing required executable: {argv[0]}. Install it and make sure it is on PATH.")
        argv[0] = resolved
    return argv


def _command_line(argv: List[str]):
    """argv for Popen; a `cmd /c` line (it holds `||`) becomes one string cmd.exe parses correctly.

    cmd strips the first and last quote of a /c line unless it holds exactly one quoted
    executable with no special characters (a `(` in "Program Files (x86)" breaks that), so the
    whole line gets one outer pair of quotes and cmd always strips just those.
    """
    if os.name != "nt" or len(argv) < 3 or argv[1].lower() != "/c":
        return argv
    return f'{subprocess.list2cmdline(argv[:2])} "{subprocess.list2cmdline(argv[2:])}"'


def _child_env(checkout: Optional[Path] = None) -> dict:
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if checkout is not None and (checkout / "src").is_dir():
        # src-layout apps (PlumbCode) import from the checkout without a pip install.
        env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(checkout / "src"), env.get("PYTHONPATH")]))
    return env


def _kill_tree(pid: int) -> None:
    """Kill a process and its children (a venv python.exe on Windows is a launcher)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=30, **NO_WINDOW)
        return
    import signal
    for kill in (os.killpg, os.kill):   # the group first; the process alone if it has none
        try:
            kill(pid, signal.SIGKILL)
            return
        except OSError:
            pass


def run_action(app_id, action_name, root=None, timeout=120):
    app = _require_app(app_id)
    checkout = _check_installed(app, root)
    action = _validate_action(app, action_name, "run")
    argv = _build_argv(action, checkout)
    start_t = time.time()
    proc = subprocess.Popen(
        argv, cwd=str(checkout), stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
        encoding="utf-8", errors="replace", shell=False, env=_child_env(checkout),
        start_new_session=(os.name != "nt"), **NO_WINDOW
    )
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(proc.pid)   # proc.kill() alone would leave the real interpreter running
        out, err = proc.communicate()
        output = _output_tail((out or "") + (err or ""))
        return {
            "ok": False,
            "exit_code": -1,
            "output": output + "\ntimed out" if output else "timed out",
            "duration_s": float(time.time() - start_t),
        }
    ok = proc.returncode in (action.ok_exit_codes or (0,))
    return {
        "ok": bool(ok),
        "exit_code": int(proc.returncode),
        "output": _output_tail((out or "") + (err or "")),
        "duration_s": float(time.time() - start_t),
    }


def _installed_argv(app: AppSpec, action, checkout: Optional[Path]) -> Optional[List[str]]:
    """argv for an install outside the workspace, or None to run the checkout.

    A desktop build always wins: it is what the user installed to use. A pip/pipx/venv script
    is used only when there is no checkout.
    """
    path = discovery.find_installed(app)
    if path is None:
        return None
    kind = discovery.launcher_kind(app, path)
    if kind != "desktop" and checkout is not None:
        return None
    if action.console:
        if kind != "cli":
            return None
        shell = shutil.which("cmd")
        if shell is None:
            raise RunnerError("Opening a terminal needs Windows (cmd.exe).")
        # The installed script stands in for `{python} -m <module>`; keep the action's own arguments
        # (`--help` for "Open in terminal", `tui` for "Launch").
        return [shell, action.argv[1], str(path), *action.argv[action.argv.index("-m") + 2:]]
    if kind == "cli":
        if checkout is not None:
            return None
        raise RunnerError(f"{app.name} is installed as a command-line tool only ({path}). "
                          f"Run `{app.id} --help` in a terminal, or reinstall it with its desktop app.")
    return [str(path)]


def start(app_id, action_name, root=None):
    app = _require_app(app_id)
    action = _validate_action(app, action_name, "serve")
    checkout = find_checkout(app, Path(root) if root is not None else hub_root())
    argv = _installed_argv(app, action, checkout)
    if argv is None:
        checkout = _check_installed(app, root)
        argv = _build_argv(action, checkout)
    else:
        checkout = Path.home()   # an installed app runs from the user's home, not a checkout
    with _procs_lock():
        return _start_locked(app, action, checkout, argv)


def _start_locked(app, action, checkout, argv):
    procs = _load_procs()
    k = _key(app.id, action.name)
    if k in procs:
        rec = procs[k]
        alive = _is_alive(rec.get("pid", 0), rec.get("exe"), rec.get("created"))
        if alive:
            raise RunnerError("already running", exit_code=1)
        if alive is None:
            raise RunnerError(f"could not check whether {k} is still running; try again")
        # stale: remove
        del procs[k]

    state_dir().mkdir(parents=True, exist_ok=True)
    logs_dir = state_dir() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / f"{app.id}-{action.name}.log"
    # truncate
    log_path.write_text("", encoding="utf-8")

    env = _child_env(checkout)
    console = action.console and os.name == "nt"
    with open(log_path, "ab") as lf:
        if console:   # NEW_PROCESS_GROUP | NEW_CONSOLE: the user types into this window, so no log capture
            detach = {"creationflags": 0x00000200 | 0x00000010}
        elif os.name == "nt":   # NEW_PROCESS_GROUP | DETACHED | NO_WINDOW
            detach = {"creationflags": 0x00000200 | 0x00000008 | 0x08000000}
        else:
            detach = {"start_new_session": True}
        out = None if console else lf
        proc = subprocess.Popen(_command_line(argv), cwd=str(checkout), stdout=out, stderr=None if console else subprocess.STDOUT,
                                stdin=None if console else subprocess.DEVNULL, shell=False, env=env, **detach)

    # A launch that dies at once (missing dependency, bad interpreter) must say why.
    try:
        code = proc.wait(timeout=1.5)
    except subprocess.TimeoutExpired:
        code = None
    if code:
        tail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:])
        raise RunnerError(f"{app.id} exited at once (code {code}). Its output:\n{tail or '(none)'}\n"
                          "If a module is missing, click Set up (or run the app's installer) and try again.")

    _children[proc.pid] = proc
    rec = {
        "exe": Path(argv[0]).name.lower(),
        "app": app.id,
        "action": action.name,
        "pid": proc.pid,
        "created": _process_created(proc.pid),
        "started_at": time.time(),
        "argv": argv,
        "log": str(log_path),
    }
    procs[k] = rec
    _save_procs(procs)

    return {
        "app": app.id,
        "action": action.name,
        "pid": proc.pid,
        "running": True,
        "started_at": rec["started_at"],
        "url": None,
        "log": str(log_path),
    }


def stop(app_id, action_name):
    """Stop a serve action. ``was_running`` is False when there was nothing of ours to stop."""
    app_id_n = app_id.strip().lower()
    with _procs_lock():
        return _stop_locked(app_id_n, action_name)


def _stop_locked(app_id_n, action_name):
    procs = _load_procs()
    k = _key(app_id_n, action_name)
    rec = procs.get(k)
    if rec is None:
        return {"app": app_id_n, "action": action_name, "stopped": True, "was_running": False}
    pid, exe, created = rec.get("pid"), rec.get("exe"), rec.get("created")
    alive = _is_alive(pid, exe, created)
    if alive is None:
        raise RunnerError(f"could not check whether {k} is still running (pid {pid}); record kept, try again")
    was_running = bool(alive)
    if was_running:
        _kill_tree(int(pid))
        deadline = time.time() + 5
        while time.time() < deadline and _is_alive(pid, exe, created) is not False:
            time.sleep(0.1)
        if _is_alive(pid, exe, created) is not False:
            raise RunnerError(f"could not stop {app_id_n}:{action_name} (pid {pid}); record kept")
        child = _children.pop(int(pid), None)
        if child is not None:
            child.poll()  # reap so Popen does not warn about a running child
    if pid:
        _exit_codes.pop(int(pid), None)   # a user's Stop is not a failed launch
    if k in procs:
        del procs[k]
    _save_procs(procs)
    return {"app": app_id_n, "action": action_name, "stopped": True, "was_running": was_running}


def restart(app_id, action_name, root=None):
    """Stop (if running) then start a serve action. Returns the new start() record."""
    stop(app_id, action_name)
    return start(app_id, action_name, root=root)


def status(app_id=None):
    with _procs_lock():
        return _status_locked(app_id)


def _status_locked(app_id):
    procs = _load_procs()
    result = []
    changed = False
    for k, rec in list(procs.items()):
        if app_id is not None and rec.get("app") != app_id.strip().lower():
            continue
        pid = rec.get("pid")
        if _is_alive(pid, rec.get("exe"), rec.get("created")) is False:   # unknown: keep the record
            del procs[k]
            changed = True
            continue
        # url from log
        url = None
        log_path = rec.get("log")
        # find action url_pattern
        app = get_app(rec["app"])
        action = app.action(rec["action"]) if app else None
        if log_path and action and action.url_pattern:
            m = re.search(action.url_pattern, _read_log(log_path))
            if m:
                url = m.group(0)
        result.append({
            "app": rec["app"],
            "action": rec["action"],
            "pid": pid,
            "running": True,
            "started_at": rec.get("started_at"),
            "url": url,
            "log": log_path,
        })
    if changed:
        _save_procs(procs)
    return result


def open_app(app_id, root=None):
    app = _require_app(app_id)
    app_id_n = app.id
    # if a served app is running, open its launch link (token included) or plain URL
    for rec in _load_procs().values():
        if rec.get("app") != app_id_n or not _is_alive(rec.get("pid"), rec.get("exe"), rec.get("created")):
            continue
        action = app.action(rec.get("action", ""))
        target = None
        for pattern in (action.launch_pattern if action else None, action.url_pattern if action else None):
            if pattern and rec.get("log"):
                m = re.search(pattern, _read_log(rec["log"]))
                if m:
                    target = m.group(0)
                    break
        if target:
            webbrowser.open(target)
            return {"opened": target.split("#")[0]}   # never echo the token
    # else open folder/readme
    checkout = find_checkout(app, Path(root) if root is not None else hub_root())
    if checkout:
        try:
            if os.name == "nt":
                os.startfile(str(checkout))  # type: ignore
            else:
                webbrowser.open(f"file://{checkout}")
            return {"opened": str(checkout)}
        except Exception:
            pass
    return {"opened": None}


def _output_tail(text: str, limit: int = 65536) -> str:
    return text[-limit:]


def setup_venv(app_id, root=None) -> dict:
    """Give the app its own dependencies: ``<checkout>/.venv`` + ``pip install -e .[extras]``
    (or ``-r requirements.txt``), and ``npm ci --ignore-scripts`` when it has a package-lock.json.

    No shell. This trusts the app and its dependency graph: pip resolves unpinned packages from
    PyPI and runs their build backends, and the app's own code runs later. ``--ignore-scripts``
    only skips npm lifecycle scripts at install time.
    Raises ``RunnerError`` when the app is unknown, not installed, or a command fails.
    """
    app = _require_app(app_id)
    checkout = _check_installed(app, root)

    def _step(argv, timeout, what):
        proc = subprocess.run(argv, cwd=str(checkout), capture_output=True, encoding="utf-8",
                              errors="replace", timeout=timeout, shell=False, env=_child_env(), **NO_WINDOW)
        out = _output_tail((proc.stdout or "") + (proc.stderr or ""))
        if proc.returncode != 0:
            raise RunnerError(out.strip() or f"{what} failed")
        return out

    if (checkout / "pyproject.toml").is_file():
        pip_args = ["-e", f".[{app.extras}]" if app.extras else "."]
    elif (checkout / "requirements.txt").is_file():
        pip_args = ["-r", "requirements.txt"]
    else:
        pip_args = None

    output = ""
    installed = False
    path = checkout
    try:
        if pip_args is not None or not (checkout / "package-lock.json").is_file():
            path = checkout / ".venv"
            _check_python_version(_base_python(), checkout)
            _step([_base_python(), "-m", "venv", str(path)], 180, "venv creation")
            message = "Virtual environment ready"
            if pip_args is not None:
                output = _step([_app_python(checkout), "-m", "pip", "install", "--disable-pip-version-check",
                                *pip_args], 900, "pip install")
                installed = True
                message = "Virtual environment ready; dependencies installed"
        if (checkout / "package-lock.json").is_file():
            npm = shutil.which("npm")
            if npm is None:
                raise RunnerError("npm was not found on PATH. Install Node.js, then click Set up again.")
            # --ignore-scripts: install the locked packages, run no lifecycle scripts.
            output += _step([npm, "ci", "--ignore-scripts", "--no-audit", "--no-fund"], 900, "npm ci")
            installed = True
            message = "Node dependencies installed"
    except subprocess.TimeoutExpired as exc:
        raise RunnerError(f"set up timed out after {int(exc.timeout)}s; check your network and retry")
    return {
        "ok": True,
        "app": app.id,
        "path": str(path),
        "installed_requirements": installed,
        "message": message,
        "output": output,
    }


def health(app_id, root=None) -> dict:
    """``{"state": "ok|warn|error|missing", "reasons": [...]}``.

    Checks install, a clean git worktree, required executables on PATH (Python included), and
    for Node apps whether ``node_modules`` exists.
    """
    app = get_app(app_id)
    if app is None:
        return {"state": "error", "reasons": [f"unknown app: {app_id}"]}
    workspace = Path(root) if root is not None else hub_root()
    checkout = find_checkout(app, workspace)
    if checkout is None:
        installed = discovery.find_installed(app)
        if installed is not None:
            return {"state": "ok", "reasons": [f"installed outside PlumbCenter: {installed}"]}
        return {"state": "missing", "reasons": ["not installed"]}

    warnings = []
    errors = []
    try:   # the card must not say "Healthy" for a folder Launch will refuse to run
        problem = installer.origin_problem(app, checkout)
        if problem:
            errors.append("origin is the address from before the rename" if "before the rename" in problem
                          else "not a checkout of the official repository")
    except installer.InstallError as exc:
        errors.append(str(exc))
    dirty = _is_dirty(checkout)
    if dirty is None:
        warnings.append("git status unavailable")
    elif dirty:
        warnings.append("uncommitted changes")

    seen = []
    for action in app.actions:
        for req in action.requires:
            if req not in seen:
                seen.append(req)
    for req in seen:
        if req == "python":
            try:
                _check_python_version(_app_python(checkout), checkout)   # the packaged exe has no Python of its own
            except RunnerError as exc:
                errors.append("missing executable: python" if "not found" in str(exc) else str(exc))
        elif shutil.which(req) is None:
            errors.append(f"missing executable: {req}")

    if (checkout / "package-lock.json").is_file() and not (checkout / "node_modules").is_dir():
        warnings.append("dependencies not installed (click Set up)")

    if errors:
        return {"state": "error", "reasons": errors + warnings}
    if warnings:
        return {"state": "warn", "reasons": warnings}
    return {"state": "ok", "reasons": []}


def tail_log(app_id, action_name, lines=50):
    app_id_n = app_id.strip().lower()
    content = _read_log(state_dir() / "logs" / f"{app_id_n}-{action_name}.log", from_end=True)
    return "\n".join(content.splitlines()[-lines:])


_LOG_WINDOW = 2 * 1024 * 1024   # the GUI polls logs on its thread: a huge log must not freeze it


def _read_log(path, from_end: bool = False) -> str:
    """At most _LOG_WINDOW bytes of a log: its start (where apps print their URL) or its end."""
    try:
        with open(path, "rb") as f:
            skip = max(0, os.fstat(f.fileno()).st_size - _LOG_WINDOW) if from_end else 0
            f.seek(skip)
            data = f.read(_LOG_WINDOW)
    except OSError:
        return ""
    if skip:
        data = data.partition(b"\n")[2]   # drop the partial first line
    return data.decode("utf-8", errors="replace")
