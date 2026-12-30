"""Real-Windows check: several songs in a row, clicking X on the search window between them.

Publishes fake songs through a real Windows media session, so detection, the monitor and the
window all run for real. Only Spotify's web answers are faked.
"""
import ctypes
import logging
import os
import sys
import tempfile
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import spotify_genre as sg  # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(message)s")
user32 = ctypes.windll.user32
user32.FindWindowW.restype = ctypes.c_void_p
user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
SONGS = [("First", "A"), ("Second", "B"), ("Third", "C"), ("Fourth", "D"), ("Fifth", "E")]
current = {}


def in_front(hwnd):
    """The top ordinary window whose centre point is this one: nothing covers it."""
    rect = (ctypes.c_long * 4)()
    user32.GetWindowRect(ctypes.c_void_p(hwnd), rect)
    user32.WindowFromPoint.restype = ctypes.c_void_p
    user32.WindowFromPoint.argtypes = [ctypes.c_int64]
    x, y = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2
    user32.GetAncestor.restype = ctypes.c_void_p
    return user32.GetAncestor(ctypes.c_void_p(user32.WindowFromPoint((y << 32) | x)), 2) == hwnd


def on_screen():
    hwnd = user32.FindWindowW(None, sg.APP_NAME)
    return hwnd, bool(hwnd and user32.IsWindowVisible(hwnd))


class FakeSpotify:
    def current_playback(self):
        t, a = current["song"]
        return {"device": {"name": "pc"}, "item": {"type": "track", "id": t, "name": t, "artists": [{"name": a}]}}

    def current_user_saved_tracks(self, limit, offset):
        songs = [{"track": {"id": "saved " + t, "name": t, "artists": [{"name": a}]}} for t, a in SONGS]
        return {"total": len(songs), "items": songs[offset:offset + limit]}


def wait(cond, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.25)
    return False


def click_and_ctrl_w(hwnd, from_top):
    """Clicks in the window, on its title bar or on the page's empty edge, then presses Ctrl+W."""
    rect = (ctypes.c_long * 4)()
    user32.GetWindowRect(ctypes.c_void_p(hwnd), rect)
    user32.SetCursorPos(rect[0] + 60 if from_top < 40 else rect[0] + 16, rect[1] + from_top)
    user32.mouse_event(2, 0, 0, 0, 0)
    user32.mouse_event(4, 0, 0, 0, 0)
    time.sleep(0.7)
    for key, up in ((0x11, 0), (0x57, 0), (0x57, 2), (0x11, 2)):
        user32.keybd_event(key, 0, up, 0)
        time.sleep(0.05)
    time.sleep(1)


def title_of(view):
    query = urllib.parse.parse_qs(urllib.parse.urlparse(view.window.get_current_url() or "").query)
    return (query.get("q") or [""])[0].split(" ")[0]


def covering(hwnd):
    """Pushes the search window behind the console the test runs beside. True when that covered it."""
    user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(1), 0, 0, 0, 0, 0x0013)  # HWND_BOTTOM
    time.sleep(0.5)
    return not in_front(hwnd)


def driver(monitor, view, smtc_set):
    failures = 0
    for i, song in enumerate(SONGS, 1):
        current["song"] = song
        smtc_set(*song)
        ok = wait(lambda: on_screen()[1] and monitor._shown_song == song, 25)
        print(f"song {i}: detected={monitor._song} status={monitor.status!r} flag={view.visible} on_screen={on_screen()} url={view.window.get_current_url() if ok else None}", flush=True)
        time.sleep(3)
        hwnd = on_screen()[0]
        front = in_front(hwnd) and not user32.IsIconic(ctypes.c_void_p(hwnd))
        shown = title_of(view) == song[0]
        print(f"  in front={front} right song={shown}", flush=True)
        failures += not (ok and front and shown)
        # Leave it differently each time: Ctrl+W on the page, minimised, covered, Ctrl+W on the frame, X.
        if i in (1, 4):
            click_and_ctrl_w(hwnd, 300 if i == 1 else 15)
            hidden = not on_screen()[1] and not view.visible
            print(f"  Ctrl+W hid it={hidden}", flush=True)
            failures += not hidden
        elif i == 2:
            user32.ShowWindow(ctypes.c_void_p(hwnd), 6)
        elif i == 3:
            print(f"  covered={covering(hwnd)}", flush=True)
        else:
            user32.PostMessageW(hwnd, 0x112, 0xF060, 0)  # WM_SYSCOMMAND, SC_CLOSE: a real X click
        time.sleep(2)
        print(f"  afterwards: flag={view.visible} on_screen={on_screen()}", flush=True)
    print("FAILED" if failures else "all songs came to the front", flush=True)
    os._exit(1 if failures else 0)


def main():
    import faulthandler
    import webview
    from winrt.windows.media import MediaPlaybackStatus, MediaPlaybackType
    from winrt.windows.media.playback import MediaPlayer
    faulthandler.dump_traceback_later(140, exit=True)
    player = MediaPlayer()
    player.command_manager.is_enabled = False
    smtc = player.system_media_transport_controls
    smtc.is_enabled = smtc.is_play_enabled = smtc.is_pause_enabled = True

    def smtc_set(title, artist):
        up = smtc.display_updater
        up.type = MediaPlaybackType.MUSIC
        up.music_properties.title, up.music_properties.artist = title, artist
        up.update()
        smtc.playback_status = MediaPlaybackStatus.PLAYING

    sg.SOURCE_MATCH = ""  # accept this test's own session
    window = webview.create_window(sg.APP_NAME, html="", hidden=True, width=1000, height=800)
    view = sg.WindowView(window)
    monitor = sg.Monitor(None, FakeSpotify(), view, "pc")
    threading.Thread(target=sg._worker, args=(monitor, threading.Event()), daemon=True).start()
    threading.Thread(target=driver, args=(monitor, view, smtc_set), daemon=True).start()
    webview.start(private_mode=False, storage_path=os.path.join(tempfile.mkdtemp(), "w"))
    print("webview.start returned early", flush=True)
    os._exit(1)


main()
