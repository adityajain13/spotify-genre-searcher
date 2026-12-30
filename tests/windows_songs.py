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

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import spotify_genre as sg  # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(asctime)s %(message)s")
user32 = ctypes.windll.user32
user32.FindWindowW.restype = ctypes.c_void_p
user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
user32.PostMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
SONGS = [("First", "A"), ("Second", "B"), ("Third", "C"), ("Fourth", "D")]
current = {}


def on_screen():
    hwnd = user32.FindWindowW(None, sg.APP_NAME)
    return hwnd, bool(hwnd and user32.IsWindowVisible(hwnd))


class FakeSpotify:
    def current_playback(self):
        t, a = current["song"]
        return {"device": {"name": "pc"}, "item": {"type": "track", "id": t, "name": t, "artists": [{"name": a}]}}

    def current_user_saved_tracks_contains(self, ids):
        return [True]


def wait(cond, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.25)
    return False


def driver(monitor, view, smtc_set):
    failures = 0
    for i, song in enumerate(SONGS, 1):
        current["song"] = song
        smtc_set(*song)
        ok = wait(lambda: on_screen()[1], 25)
        print(f"song {i}: detected={monitor._song} status={monitor.status!r} flag={view.visible} on_screen={on_screen()} url={view.window.get_current_url() if ok else None}", flush=True)
        failures += not ok
        time.sleep(4)
        user32.PostMessageW(on_screen()[0], 0x112, 0xF060, 0)  # WM_SYSCOMMAND, SC_CLOSE: a real X click
        time.sleep(2)
        print(f"  after X: flag={view.visible} on_screen={on_screen()}", flush=True)
    print("FAILED" if failures else "all songs opened the window", flush=True)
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
