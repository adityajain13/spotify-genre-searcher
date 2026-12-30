"""Checks the parts of spotify_genre that need real Windows: media session, pywebview, pystray.

Run on Windows only: python tests/windows_smoke.py. Exits nonzero on any failure.
"""
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import spotify_genre as sg  # noqa: E402


def fail(message):
    print(f"FAIL: {message}", flush=True)
    os._exit(1)


def watchdog():
    time.sleep(90)
    fail("timed out after 90 seconds")


def check_local_player():
    result = {}

    def worker():  # the app builds and polls LocalPlayer on its own thread, so do the same
        try:
            result["value"] = sg.LocalPlayer().now_playing()
        except Exception as e:
            result["error"] = e

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join(30)
    if "error" in result:
        fail(f"LocalPlayer raised {result['error']!r}")
    if "value" not in result:
        fail("LocalPlayer did not return in 30 seconds")
    value = result["value"]
    if not (value is None or (isinstance(value, tuple) and len(value) == 2)):
        fail(f"now_playing returned {value!r}")
    print("ok: LocalPlayer.now_playing from a worker thread", flush=True)


def check_tray_icon():
    image = sg.make_tray_icon()
    if image is None or image.size != (64, 64):
        fail("make_tray_icon did not return a 64x64 image")
    print("ok: make_tray_icon", flush=True)


def check_pystray_detached():
    monitor = sg.Monitor(None, None, sg.BrowserView(), "pc")
    icon = sg.build_tray(monitor, "app.log", "settings.ini", lambda i, item: None)
    icon.run_detached()
    time.sleep(1)
    monitor.status = "x" * 200
    if len(icon.title) != 127:
        fail("a status change did not reach the tray")
    sg.set_startup(True)
    if not sg.startup_enabled():
        fail("Start with Windows did not turn on")
    sg.set_startup(False)
    if sg.startup_enabled():
        fail("Start with Windows did not turn off")
    icon.stop()
    print("ok: pystray run_detached and stop", flush=True)


def check_window():
    import webview
    window = webview.create_window(sg.APP_NAME, html="", hidden=True, width=1000, height=800)
    view = sg.WindowView(window)
    loaded = threading.Event()
    window.events.loaded += loaded.set

    def driver():
        try:
            if not loaded.wait(30):
                fail("the window did not load")
            view.show("https://example.com")
            time.sleep(3)
            window.destroy()  # what the X button does: quitting is False, so it must survive
            time.sleep(2)
            if not any(w is window for w in webview.windows):
                fail("destroy() removed the window although the user only closed it")
            if view.visible:
                fail("closing the window did not mark it hidden")
            view.show("https://example.com/again")
            time.sleep(1)
            view.hide()
            time.sleep(1)
            view.quit()
        except Exception as e:
            fail(f"window driver raised {e!r}")

    threading.Thread(target=driver, daemon=True).start()
    storage = os.path.join(tempfile.mkdtemp(), "webview")
    webview.start(private_mode=False, storage_path=storage)  # must return once quit() runs
    print("ok: WindowView show, close, show, hide, quit", flush=True)


def main():
    threading.Thread(target=watchdog, daemon=True).start()
    check_local_player()
    check_tray_icon()
    check_pystray_detached()
    check_window()
    print("all Windows smoke checks passed", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
