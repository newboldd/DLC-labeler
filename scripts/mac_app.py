#!/usr/bin/env python3
"""DLC Labeler as a macOS app: one window, one icon, no Terminal.

What the .app bundle runs (DLC Labeler.app/Contents/MacOS/run).  It
starts the server out of sight, waits for it to answer, and shows the
app in a window of its own -- a WKWebView, so the window belongs to this
process and therefore to the bundle.  That is the whole point of doing
it this way rather than opening Chrome with ``--app=``: the Dock shows
DLC Labeler's icon, not the browser's, and closing the window closes the
app, because the window *is* the app.

Closing it stops the server.  There is no Terminal window to find and no
Ctrl+C to remember, which is how every other program on the machine
behaves.

A Terminal does open when there is something to read:

  * the first run, which installs Python packages and takes minutes --
    that is handled in ``run`` before this script is reached;
  * a server that stopped, or never answered, which opens a window
    showing its log.

The server is started directly rather than through setup.sh: by the time
this runs the venv exists, and one process to wait on and kill is worth
more than reusing the shell script.  ``.env`` is read here for the same
reason -- setup.sh is what usually exports it.

Exit code 42 from the server means "restart me" (the Settings page uses
it when the data directory changes, and the Update button after pulling).
The loop below restarts it and reloads the page, so that keeps working
with no window of its own.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# The server this process is responsible for, so a SIGTERM takes it with
# us rather than leaving an orphan holding the port.
_CHILD: dict = {"proc": None}
LOG_DIR = Path.home() / "Library" / "Logs" / "DLC Labeler"
LOG_PATH = LOG_DIR / "launch.log"

# The window layer is this file, read once at launch.  An update that
# changes it lands on disk and does nothing: restarting the server
# leaves the window running the code the update was meant to replace,
# which is how a fixed dialog stays broken until somebody thinks to quit
# the app.  Noticing that is what the re-exec in watch() is for.
OWN_PATH = Path(__file__).resolve()
try:
    OWN_STAMP = OWN_PATH.stat().st_mtime
except OSError:                                           # pragma: no cover
    OWN_STAMP = 0.0


def own_file_changed() -> bool:
    try:
        return OWN_PATH.stat().st_mtime != OWN_STAMP
    except OSError:
        return False
RESTART_EXIT_CODE = 42

sys.path.insert(0, str(ROOT / "scripts"))
from launcher import is_free  # noqa: E402  (same folder, no package)


# ── The pieces that do not need Cocoa ────────────────────────────────────

def read_env_file() -> dict:
    """DLC_DATA_DIR / MT_DATA_DIR / DLC_PORT from .env, if there is one.

    setup.sh sources and exports it; nothing in the app itself reads it,
    so a window-launched app would otherwise quietly use a different data
    directory from the same copy launched from a terminal.
    """
    out: dict = {}
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return out
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key in ("DLC_DATA_DIR", "MT_DATA_DIR", "DLC_PORT") and value:
            out[key] = os.path.expanduser(value)
    return out


def choose_port(preferred: int) -> int:
    """The first free port at or after this one.

    Movement Tracker defaults to the same 8080, so this app has to be
    able to move -- and has to know which port it actually got, because
    that is the one the window opens.
    """
    for port in range(preferred, preferred + 21):
        if is_free(port):
            return port
    return preferred


def is_ours(port: int, timeout: float = 1.0) -> bool:
    """True when the server answering here is this app's, not another's."""
    try:
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/__app", timeout=timeout) as r:
            return b"dlc-labeler" in r.read(200)
    except (urllib.error.URLError, OSError, ValueError):
        return False


def venv_python() -> Path | None:
    p = ROOT / ".venv" / "bin" / "python"
    return p if p.is_file() else None


def start_server(port: int, env: dict) -> subprocess.Popen:
    """uvicorn as a child, with its output in the log."""
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = open(LOG_PATH, "ab", buffering=0)
    log.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} "
              f"starting on port {port} ===\n".encode())
    python = venv_python() or Path(sys.executable)
    proc = subprocess.Popen(
        [str(python), "-m", "uvicorn", "dlc_labeler.app:app",
         "--host", "127.0.0.1", "--port", str(port),
         "--timeout-graceful-shutdown", "3"],
        cwd=str(ROOT), env=env, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
    )
    _CHILD["proc"] = proc
    return proc


def stop_server(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def show_log_in_terminal(headline: str) -> None:
    """Open a Terminal window with the log in it.

    The console is gone, so a failure has to bring its own window or it
    is a dead icon and nothing else.
    """
    script = (
        f"clear; echo {sh_quote(headline)}; echo; "
        f"if [ -f {sh_quote(str(LOG_PATH))} ]; then "
        f"tail -n 200 {sh_quote(str(LOG_PATH))}; "
        f"else echo 'There is no log at {LOG_PATH}.'; fi; "
        f"echo; echo 'This is {LOG_PATH}. Close this window when you have "
        f"read it.'"
    )
    osa = (
        'tell application "Terminal"\n'
        f'  do script "{script}"\n'
        "  activate\n"
        "end tell\n"
    )
    try:
        subprocess.Popen(["osascript", "-e", osa])
    except Exception:
        pass


def sh_quote(text: str) -> str:
    """Quote for a shell command that then goes through AppleScript."""
    return "'" + text.replace("'", "'\\''") + "'"


def wait_for_server(proc: subprocess.Popen, port: int, limit: float) -> bool:
    """Wait for our server to answer. False when it died or never did."""
    deadline = time.time() + limit
    while time.time() < deadline:
        if is_ours(port):
            return True
        if proc.poll() is not None:
            return False
        time.sleep(0.25)
    return False


# ── The window ───────────────────────────────────────────────────────────

def run_windowed(port: int, proc: subprocess.Popen, env: dict) -> int:
    """Show the app in a WKWebView and run until the window closes."""
    import objc
    from AppKit import (NSApplication, NSApplicationActivationPolicyRegular,
                        NSAlert, NSBackingStoreBuffered, NSMenu, NSMenuItem,
                        NSScreen, NSTextField, NSWindow,
                        NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
                        NSWindowStyleMaskResizable, NSWindowStyleMaskTitled)
    from Foundation import NSMakeRect, NSObject, NSURL, NSURLRequest
    from WebKit import WKWebView, WKWebViewConfiguration

    url = f"http://127.0.0.1:{port}/"
    state = {"proc": proc, "quitting": False}

    def make_alert(message):
        alert = NSAlert.alloc().init()
        alert.setMessageText_("DLC Labeler")
        alert.setInformativeText_(str(message))
        return alert

    # A dialog the page asked for, shown as a sheet on the app's window.
    #
    # Apple's pattern for the WKUIDelegate panels, and the reason this is
    # not -runModal: a modal run loop started from inside one of these
    # callbacks nests itself inside the run loop WebKit is already
    # spinning while it waits for the answer.  What comes out is a window
    # that stops repainting -- the page looks frozen, with its dialog
    # already answered and the click that followed lost.  A sheet keeps
    # the main run loop running and answers the page from its completion
    # handler instead.
    #
    # Not a method on the delegate: PyObjC turns every method of an
    # NSObject subclass into a selector, and a Python helper with
    # defaults is not one.
    live_sheets = []

    def ask(message, buttons, field, then):
        alert = make_alert(message)
        for title in buttons:
            alert.addButtonWithTitle_(title)
        if field is not None:
            alert.setAccessoryView_(field)
        # Held until the sheet closes: nothing else on this side keeps a
        # reference, and the completion block must outlive this call.
        live_sheets.append(alert)

        def finished(response):
            if alert in live_sheets:
                live_sheets.remove(alert)
            then(response == 1000)          # NSAlertFirstButtonReturn

        alert.beginSheetModalForWindow_completionHandler_(window, finished)

    # WKWebView implements none of the JS dialogs unless its UI delegate
    # does: without these, confirm() returns false and prompt() returns
    # null, so every "Export?" silently does nothing and the frame-count
    # prompt never appears.  This page asks all three.
    class UIDelegate(NSObject,
                     protocols=[objc.protocolNamed("WKUIDelegate")]):

        def webView_runJavaScriptAlertPanelWithMessage_initiatedByFrame_completionHandler_(
                self, view, message, frame, handler):
            ask(message, ["OK"], None, lambda _ok: handler())

        def webView_runJavaScriptConfirmPanelWithMessage_initiatedByFrame_completionHandler_(
                self, view, message, frame, handler):
            ask(message, ["OK", "Cancel"], None, handler)

        def webView_runJavaScriptTextInputPanelWithPrompt_defaultText_initiatedByFrame_completionHandler_(
                self, view, prompt, default_text, frame, handler):
            field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 320, 24))
            field.setStringValue_(default_text or "")

            def answered(ok):
                if ok:
                    field.validateEditing()
                    handler(field.stringValue())
                else:
                    handler(None)

            ask(prompt, ["OK", "Cancel"], field, answered)

    class Reloader(NSObject):
        """WKWebView has -reload, which takes no sender, so the restart
        watcher cannot perform it on the main thread directly."""
        def reload_(self, sender):
            web.reload()

    class WindowDelegate(NSObject):
        def windowWillClose_(self, notification):
            # The window is the app: closing it stops the server rather
            # than leaving one running with nothing to show.
            state["quitting"] = True
            stop_server(state["proc"])
            NSApplication.sharedApplication().terminate_(self)

    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)

    # Without a menu there is no Cmd-Q, no Cmd-C and no Cmd-W, which in a
    # window holding a text field is worse than it sounds.
    menubar = NSMenu.alloc().init()
    app_item = NSMenuItem.alloc().init()
    menubar.addItem_(app_item)
    app.setMainMenu_(menubar)
    app_menu = NSMenu.alloc().init()
    for title, selector, key in (
            ("Hide DLC Labeler", "hide:", "h"),
            ("Quit DLC Labeler", "terminate:", "q")):
        app_menu.addItem_(NSMenuItem.alloc()
                          .initWithTitle_action_keyEquivalent_(title, selector, key))
    edit_item = NSMenuItem.alloc().init()
    menubar.addItem_(edit_item)
    edit_menu = NSMenu.alloc().initWithTitle_("Edit")
    for title, selector, key in (
            ("Undo", "undo:", "z"), ("Cut", "cut:", "x"),
            ("Copy", "copy:", "c"), ("Paste", "paste:", "v"),
            ("Select All", "selectAll:", "a")):
        edit_menu.addItem_(NSMenuItem.alloc()
                           .initWithTitle_action_keyEquivalent_(title, selector, key))
    edit_item.setSubmenu_(edit_menu)
    app_item.setSubmenu_(app_menu)

    screen = NSScreen.mainScreen().visibleFrame()
    width = min(1500.0, screen.size.width - 40.0)
    height = min(950.0, screen.size.height - 40.0)
    rect = NSMakeRect(screen.origin.x + (screen.size.width - width) / 2,
                      screen.origin.y + (screen.size.height - height) / 2,
                      width, height)
    style = (NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
             | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable)
    window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        rect, style, NSBackingStoreBuffered, False)
    window.setTitle_("DLC Labeler")
    window.setMinSize_((900.0, 600.0))
    # Remembered across launches, so the window comes back where it was.
    window.setFrameAutosaveName_("DLCLabelerMain")

    config = WKWebViewConfiguration.alloc().init()
    web = WKWebView.alloc().initWithFrame_configuration_(
        window.contentView().bounds(), config)
    web.setAutoresizingMask_(2 | 16)        # width | height
    ui_delegate = UIDelegate.alloc().init()
    web.setUIDelegate_(ui_delegate)
    window.contentView().addSubview_(web)

    reloader = Reloader.alloc().init()
    window_delegate = WindowDelegate.alloc().init()
    window.setDelegate_(window_delegate)
    window.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    web.loadRequest_(NSURLRequest.requestWithURL_(NSURL.URLWithString_(url)))

    def watch():
        """Restart on exit 42, and say so when the server dies."""
        while not state["quitting"]:
            proc = state["proc"]
            code = proc.poll()
            if code is None:
                time.sleep(0.5)
                continue
            if state["quitting"]:
                return
            if code == RESTART_EXIT_CODE:
                if own_file_changed():
                    # Replace the whole process, not just the server:
                    # execv keeps the PID, so the Dock icon stays this
                    # app and the window comes back where it was.  The
                    # server child is already gone -- exit 42 is why we
                    # are here -- so nothing is orphaned.
                    os.execv(sys.executable, [sys.executable, str(OWN_PATH)])
                state["proc"] = start_server(port, env)
                if wait_for_server(state["proc"], port, 120):
                    # Back on its feet: show it again rather than leave a
                    # dead page that the user has to know to reload.
                    reloader.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "reload:", None, False)
                    continue
            show_log_in_terminal(
                "DLC Labeler's server stopped while the app was open. "
                "What it said is below.")
            state["quitting"] = True
            stop_server(state["proc"])
            app.performSelectorOnMainThread_withObject_waitUntilDone_(
                "terminate:", None, False)
            return

    threading.Thread(target=watch, daemon=True).start()

    try:
        app.run()
    finally:
        state["quitting"] = True
        stop_server(state["proc"])
    return 0


# ── Entry point ──────────────────────────────────────────────────────────

def main() -> int:
    env = dict(os.environ)
    env.update(read_env_file())
    data_dir = env.get("DLC_DATA_DIR") or env.get("MT_DATA_DIR")
    env["DLC_DATA_DIR"] = data_dir or str(ROOT / "data")
    # Tells the app a launcher is watching, so a restart is asked for with
    # exit code 42 instead of re-execing itself (routers/settings.py).
    env["DLC_LAUNCHER"] = "1"
    for sub in ("dlc", "videos", "calibration", "packages"):
        Path(env["DLC_DATA_DIR"], sub).mkdir(parents=True, exist_ok=True)

    preferred = int(env.get("DLC_PORT") or 8080)
    # An app already running is shown rather than started again: a second
    # server on a second port would be a second database connection to the
    # same files, and the user asked to see the app, not to have two.
    if is_ours(preferred):
        port, proc = preferred, None
    else:
        port = choose_port(preferred)
        proc = start_server(port, env)
        if not wait_for_server(proc, port, 180):
            stop_server(proc)
            show_log_in_terminal(
                "DLC Labeler could not start. What it said is below.")
            return 1

    try:
        return run_windowed(port, proc, env)
    except ImportError:
        # No PyObjC: fall back to the browser rather than to nothing.  The
        # server then has no window to close it, so it is left to setup.sh
        # the next time, and said plainly here.
        import webbrowser
        webbrowser.open(f"http://127.0.0.1:{port}/")
        show_log_in_terminal(
            "DLC Labeler opened in your browser instead of its own window: "
            "the Mac window support (pyobjc) is not installed in .venv. "
            "Re-run ./setup.sh to install it. Closing the browser tab will "
            "not stop the server; close this window and run "
            "./setup.sh --reinstall if it gets stuck.")
        if proc is not None:
            try:
                proc.wait()
            except KeyboardInterrupt:
                stop_server(proc)
        return 0


def on_term(*_args):
    """Take the server with us. sys.exit here would only raise inside
    whatever the main thread is doing, which on the way out is often an
    interpreter already shutting down."""
    stop_server(_CHILD["proc"])
    os._exit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)
    sys.exit(main())
