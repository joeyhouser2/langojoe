"""Open the Windows reader in its own browser window."""

import ctypes
import functools
import msvcrt
import os
import secrets
import shutil
import subprocess
import threading
import time
import winreg
from http.server import ThreadingHTTPServer
from pathlib import Path

from serve import Handler, ROOT


def _app_path(exe):
    key = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe}"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, key) as entry:
                executable, _ = winreg.QueryValueEx(entry, None)
            if Path(executable).is_file():
                return executable
        except FileNotFoundError:
            pass
    return shutil.which(exe)


def find_browser():
    """Chrome if installed, else Microsoft Edge (part of Windows). Returns (name, path)."""
    for name, exe in (("Chrome", "chrome.exe"), ("Edge", "msedge.exe")):
        executable = _app_path(exe)
        if executable:
            return name, executable
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if base and (Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe").is_file():
            return "Edge", str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe")
    raise RuntimeError("Install Google Chrome or Microsoft Edge to use the LangoJoe desktop shortcut.")


class DesktopSession:
    def __init__(self):
        self.token = secrets.token_urlsafe(16)
        self.changed = threading.Condition()
        self.windows = 0
        self.deadline = time.monotonic() + 45
        self.opened = False

    def connect(self):
        with self.changed:
            self.windows += 1
            self.opened = True
            self.changed.notify()

    def disconnect(self):
        with self.changed:
            self.windows -= 1
            self.deadline = time.monotonic() + 5  # Allow reloads and brief reconnects.
            self.changed.notify()

    def wait_until_closed(self):
        with self.changed:
            while self.windows or time.monotonic() < self.deadline:
                timeout = None if self.windows else max(0, self.deadline - time.monotonic())
                self.changed.wait(timeout)
            if not self.opened:
                raise RuntimeError("The reader window did not connect to LangoJoe.")


class DesktopHandler(Handler):
    def do_GET(self):
        session = self.server.session
        if self.path != f"/_desktop/{session.token}":
            return super().do_GET()

        session.connect()
        try:
            self.connection.settimeout(3)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            while True:
                self.wfile.write(b": LangoJoe\n\n")  # A closed tab drops the connection.
                time.sleep(1)
        except OSError:
            pass
        finally:
            session.disconnect()


def run_reader(chrome, profile, port=8765):
    session = DesktopSession()
    handler = functools.partial(DesktopHandler, directory=str(ROOT))
    with ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        server.session = session
        worker = threading.Thread(target=server.serve_forever)
        worker.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}/reader/?desktop={session.token}"
            # The browser can hand the window off to another process and return early.
            subprocess.Popen([
                chrome,
                f"--user-data-dir={profile}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-mode",
                f"--app={url}",
            ])
            session.wait_until_closed()
        finally:
            server.shutdown()
            worker.join()


def main():
    try:
        name, browser = find_browser()
        # Chrome keeps the original profile folder so existing reading progress is kept.
        profile = Path(os.environ["LOCALAPPDATA"]) / "LangoJoe" / name
        profile.parent.mkdir(parents=True, exist_ok=True)
        with (profile.parent / "desktop.lock").open("a+b") as lock:
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise RuntimeError("LangoJoe is already open or shutting down.") from error
            run_reader(browser, profile)
    except (OSError, RuntimeError) as error:
        if getattr(error, "winerror", None) == 10048:
            message = "Port 8765 is already in use. Close the open LangoJoe window or stop the running server, then try again."
        else:
            message = f"Could not open LangoJoe.\n\n{error}"
        ctypes.windll.user32.MessageBoxW(None, message, "LangoJoe", 0x10)


if __name__ == "__main__":
    main()
