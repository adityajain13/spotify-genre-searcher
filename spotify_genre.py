"""Windows tray app: searches a song's genre when one of your Liked Songs plays on this PC.

Local playback comes from Windows' media session list (no network). Spotify's Web API is only
asked whether the song is liked and which device is playing it.
"""
import asyncio
import configparser
import contextlib
import ctypes
import logging
import math
import os
import socket
import sys
import threading
import time
import types
import urllib.parse
import webbrowser
from logging.handlers import RotatingFileHandler

import spotipy
from spotipy.cache_handler import CacheFileHandler
from spotipy.oauth2 import SpotifyOauthError, SpotifyPKCE

REDIRECT_URI = "http://127.0.0.1:8888/callback"  # must be registered in the Spotify dashboard
SCOPE = "user-library-read user-read-playback-state"
APP_NAME = "Spotify Genre Searcher"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "SpotifyGenreSearcher"
LAUNCHER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Spotify Genre Searcher.pyw")
LOCAL_SECONDS = 3     # a song must play this long first, so skipping through songs costs no API calls
RECHECK_SECONDS = 20  # how often a shown song is re-checked against Liked Songs
RETRY_GAP = 2         # spacing between tries while Spotify's answer lags the local player
MAX_ATTEMPTS = 5
SOURCE_MATCH = "spotify"  # part of the Spotify app's id in Windows' media session list
CONFIG_HELP = ("Copy config.example.py to config.py in the app folder, put your Spotify app's Client ID "
               "in CLIENT_ID, and add http://127.0.0.1:8888/callback as a Redirect URI in the Spotify "
               "developer dashboard.")
INSTALLER_HELP = "Run the installer again and enter your Client ID on its Client ID page."
SETTINGS_FILE = "settings.ini"  # written by the installer, in the data folder
PLACEHOLDER_CLIENT_ID = "your_client_id"

log = logging.getLogger("spotify_genre")


# Setting name: (menu name, address). Google sometimes asks the window for a robot check, so there is a choice.
ENGINES = {"google": ("Google", "https://www.google.com/search?"),
           "duckduckgo": ("DuckDuckGo", "https://duckduckgo.com/?"),
           "bing": ("Bing", "https://www.bing.com/search?")}


def search_url(title, artist, engine="google"):
    return ENGINES[engine][1] + urllib.parse.urlencode({"q": f"{title} {artist} genre"})


def _norm(text):
    return (text or "").strip().casefold()


def resource_path(*parts):
    """A file shipped with the app: next to this file when run from source, in the bundle when frozen."""
    base = sys._MEIPASS if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, *parts)


def data_dir():
    base = os.environ.get("LOCALAPPDATA")
    if base:
        path = os.path.join(base, "SpotifyGenreSearcher")
    else:
        path = os.path.join(os.path.expanduser("~"), ".spotify-genre-searcher")
    os.makedirs(path, exist_ok=True)
    return path


def setup_logging(data):
    # pythonw has no console, so the log file is the only record of what happened.
    handler = RotatingFileHandler(os.path.join(data, "app.log"), maxBytes=500 * 1024,
                                  backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logging.getLogger().addHandler(handler)
    logging.getLogger().setLevel(logging.INFO)


def read_settings_ini(path):
    """Reads settings.ini as the installer writes it. Only file reads; raises OSError or configparser errors."""
    parser = configparser.ConfigParser(interpolation=None)  # a % in a name must stay a %
    with open(path, encoding="utf-8-sig") as f:  # utf-8-sig: Notepad may add a byte order mark
        parser.read_file(f)
    section = parser["settings"]
    return types.SimpleNamespace(
        CLIENT_ID=section.get("client_id", "").strip(),
        MY_DEVICE_NAME=section.get("device_name", "").strip() or None,
        OPEN_IN=section.get("open_in", "").strip() or "window",
        SEARCH_WITH=section.get("search_with", "").strip().lower() or "google",
    )


def save_setting(path, key, value):
    """Changes one line of settings.ini and keeps the rest as it is."""
    with open(path, encoding="utf-8-sig") as f:
        lines = f.read().splitlines()
    line = f"{key} = {value}"
    for i, old in enumerate(lines):
        if old.split("=")[0].strip().lower() == key:
            lines[i] = line
            break
    else:
        lines.insert(next(i for i, old in enumerate(lines) if old.strip() == "[settings]") + 1, line)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def load_settings(data):
    """Returns the settings, or None after a message box says what to fix."""
    frozen = getattr(sys, "frozen", False)
    use_config = not frozen and os.path.exists(resource_path("config.py"))  # source runs keep config.py
    source = "config.py" if use_config else SETTINGS_FILE
    help_text = CONFIG_HELP if not frozen else INSTALLER_HELP
    try:
        if use_config:
            import config
            settings = types.SimpleNamespace(
                CLIENT_ID=str(getattr(config, "CLIENT_ID", "") or ""),
                MY_DEVICE_NAME=getattr(config, "MY_DEVICE_NAME", None),
                OPEN_IN=getattr(config, "OPEN_IN", "window"),
                SEARCH_WITH=getattr(config, "SEARCH_WITH", "google"))
        else:
            settings = read_settings_ini(os.path.join(data, SETTINGS_FILE))
    except Exception as e:  # missing file, bad syntax, or an error inside config.py
        return _settings_error(f"{source} could not be loaded ({e}). " + help_text)
    if settings.CLIENT_ID in ("", PLACEHOLDER_CLIENT_ID):
        return _settings_error(f"CLIENT_ID in {source} is not set. " + help_text)
    return settings


def _settings_error(message):
    log.error(message)
    _show_message(message)
    return None


def _show_message(message):
    ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)  # MB_ICONERROR; Windows only


def take_single_instance_lock():
    """Returns the mutex handle, or None when another copy already holds it."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p  # else the handle is truncated on 64-bit
    handle = kernel32.CreateMutexW(None, False, "SpotifyGenreSearcher.SingleInstance")
    return None if ctypes.get_last_error() == 183 else handle  # 183 = ERROR_ALREADY_EXISTS


def make_spotify(client_id, token_path):
    auth = SpotifyPKCE(client_id=client_id, redirect_uri=REDIRECT_URI, scope=SCOPE,
                       cache_handler=CacheFileHandler(cache_path=token_path), open_browser=True)
    # retries=0: by default spotipy sleeps through the whole Retry-After, which was hours.
    return spotipy.Spotify(auth_manager=auth, retries=0, status_retries=0, requests_timeout=10)


class LocalPlayer:
    """What Windows' media session list says Spotify is playing. Use from one thread only."""

    def __init__(self):
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Manager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status)
        self._loop = asyncio.new_event_loop()
        self._playing = Status.PLAYING
        self._manager = self._await(Manager.request_async())  # kept: its session list updates live

    def _await(self, awaitable):
        async def wait():
            return await awaitable
        return self._loop.run_until_complete(wait())

    def now_playing(self):
        for session in self._manager.get_sessions():
            if SOURCE_MATCH not in (session.source_app_user_model_id or "").lower():
                continue
            if session.get_playback_info().playback_status != self._playing:
                continue
            props = self._await(session.try_get_media_properties_async())
            title = (props.title or "").strip()
            return (title, (props.artist or "").strip()) if title else None
        return None


class BrowserView:
    can_hide = False

    def show(self, url):
        webbrowser.open(url)

    def hide(self):
        pass


class WindowView:
    can_hide = True

    def __init__(self, window):
        self.window = window
        self.visible = False
        self.quitting = False
        self._keys_ready = False
        window.events.closing += self._on_closing

    def show(self, url):
        self.window.load_url(url)
        self._listen_for_keys()
        self.window.show()
        self.visible = True
        self._to_front()

    def _listen_for_keys(self):
        # Ctrl+W hides the window, like closing a tab. The page and the frame around it each get
        # the keys only while they have the focus, so both are listened to.
        if self._keys_ready:
            return
        form = self.window.native
        form.KeyPreview = True
        form.KeyDown += self._on_key
        form.browser.webview.KeyDown += self._on_key
        self._keys_ready = True

    def _on_key(self, sender, args):
        if args.Control and not args.Alt and not args.Shift and args.KeyValue == ord("W"):
            args.Handled = True
            self.hide()

    def _to_front(self):
        # Windows stops a background app from taking the foreground, but lets it move its own window
        # above the others: topmost for a moment, then an ordinary window again.
        user32 = ctypes.WinDLL("user32")
        hwnd = ctypes.c_void_p(self.window.native.Handle.ToInt64())
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        for level in (-1, -2):  # HWND_TOPMOST, HWND_NOTOPMOST
            user32.SetWindowPos(hwnd, ctypes.c_void_p(level), 0, 0, 0, 0, 0x0043)  # no move or resize, show

    def hide(self):
        self.window.hide()
        self.visible = False

    def quit(self):
        self.quitting = True
        self.window.destroy()  # fires the closing event, which is why the flag exists

    def _on_closing(self):
        if self.quitting:
            return True
        self.window.hide()  # the X button hides; the next search may need the window again
        self.visible = False
        return False


def _retry_after(e):
    try:
        return int((e.headers or {}).get("Retry-After", 60))
    except (TypeError, ValueError):
        return 60


def _wait_text(seconds):
    minutes = max(1, math.ceil(seconds / 60))
    return f"{minutes // 60} h {minutes % 60} min" if minutes >= 60 else f"{minutes} min"


class LikedSongs:
    """Finds a playing track in Liked Songs, also when Spotify plays another release of it.

    Asking Spotify whether an id is saved is not enough: it often plays a release with another id than
    the saved one, says that id is not saved, and no longer tells which one is. So the list itself is
    read once, and a song in it is recognised by id, by recording code (ISRC), or by title and artist.
    After that one page is enough to see whether the song is still there.
    """
    PAGE = 50            # the most Spotify gives in one answer
    MAX_AGE = 12 * 3600  # seconds before the whole list is read again
    DRIFT = 20           # songs added or removed before a remembered place in the list is too far off

    def __init__(self, spotify, clock):
        self.spotify, self.clock = spotify, clock
        self._songs, self._read_at = None, 0.0

    @staticmethod
    def _keys(track):
        artist = ((track.get("artists") or [{}])[0] or {}).get("name")
        keys = {("id", track.get("id")), ("isrc", (track.get("external_ids") or {}).get("isrc"))}
        if track.get("name") and artist:
            keys.add(("name", _norm(track["name"]), _norm(artist)))
        return {k for k in keys if k[1]}

    def _page(self, offset):
        answer = self.spotify.current_user_saved_tracks(limit=self.PAGE, offset=offset)
        return [self._keys(i.get("track") or {}) for i in answer["items"]], answer["total"]

    def _read_all(self):
        songs, total = self._page(0)
        while len(songs) < total:
            more, total = self._page(len(songs))
            if not more:
                break
            songs += more
        self._songs, self._read_at = songs, self.clock()
        log.info("Read %d Liked Songs", len(songs))

    def has(self, track):
        keys = self._keys(track)
        fresh = self._songs is not None and self.clock() - self._read_at < self.MAX_AGE
        if not fresh:
            self._read_all()
        place = next((i for i, song in enumerate(self._songs) if song & keys), None)
        if not fresh:
            return place is not None
        # Look again at that part of the list, or at the newest songs for one liked since.
        page, total = self._page(max(0, (place or 0) - self.PAGE // 2))
        if any(song & keys for song in page):
            return True
        if abs(total - len(self._songs)) > self.DRIFT:
            self._read_all()
            return any(song & keys for song in self._songs)
        return False


class Monitor:
    def __init__(self, player, spotify, view, device_name, clock=time.monotonic, sleep=time.sleep,
                 token_path=None):
        self.player, self.spotify, self.view, self.device_name = player, spotify, view, device_name
        self.clock, self.sleep, self.token_path = clock, sleep, token_path
        self.on_status = None  # called after each change, so the tray can redraw
        self.paused, self.status = False, "Starting"
        self._search_now = threading.Event()  # set from the tray thread
        self._song, self._seen_at, self._handled = None, 0.0, False
        self._attempts, self._last_try, self._last_handled_id = 0, 0.0, None
        self.liked = LikedSongs(spotify, clock)
        self._shown_track, self._shown_song, self._last_check = None, None, 0.0
        self._blocked_until = 0.0
        self.engine, self._last_search = "google", None

    @property
    def status(self):
        return self._status

    @status.setter
    def status(self, text):
        changed = text != getattr(self, "_status", None)
        self._status = text
        if changed and self.on_status:
            try:
                self.on_status()
            except Exception:
                log.exception("Could not refresh the tray")

    def _search(self, title, artist):
        self._last_search = (title, artist)
        self.view.show(search_url(title, artist, self.engine))

    def use_engine(self, engine):
        self.engine = engine
        if self._last_search and getattr(self.view, "visible", False):
            self._search(*self._last_search)  # the open window switches at once

    def search_now(self):
        self._search_now.set()

    def toggle_pause(self):
        self.paused = not self.paused
        self.status = "Paused" if self.paused else "Waiting for playback"

    def run(self, stop):
        while not stop.is_set():
            try:
                self.tick()
            except Exception:
                log.exception("Monitor tick failed")  # one bad tick must not end the loop
            self.sleep(1)

    def tick(self):
        if self.paused:
            return
        song = self.player.now_playing()
        forced = self._search_now.is_set()
        self._search_now.clear()
        if song is None:  # paused or stopped: keep state, so resuming the same song searches nothing
            if forced:
                self.status = "Nothing playing to search"
            return
        now = self.clock()
        if song != self._song:
            self._song, self._seen_at, self._handled, self._attempts = song, now, False, 0
            self.status = f"Playing {song[0]}"
            log.info("New song: %s by %s", *song)
        if forced:  # "Search this song now" skips the Liked Songs check and the wait
            self._search(*song)
            self._shown_track, self._shown_song, self._handled = None, song, True
            self.status = f"Searching {song[0]}"
        elif self._handled:
            self._check_still_liked(song, now)
        elif (now - self._seen_at >= LOCAL_SECONDS and now >= self._blocked_until
              and (not self._attempts or now - self._last_try >= RETRY_GAP)):
            self._handle(song, now)

    def _handle(self, song, now):
        self._attempts += 1
        self._last_try = now
        try:
            pb = self.spotify.current_playback() or {}
            item = pb.get("item")
            log.info("Spotify answered (try %d): %s on %s", self._attempts, (item or {}).get("name"),
                     (pb.get("device") or {}).get("name"))
            if not item or _norm(item.get("name")) != _norm(song[0]):
                # Spotify's answer can lag the local player, so retry; on the last try accept what it has.
                if self._attempts < MAX_ATTEMPTS:
                    self.status = "Waiting for Spotify to catch up"
                    return
                if not item or item.get("id") == self._last_handled_id:
                    return self._finish("Spotify playback did not match, skipped")
            device = (pb.get("device") or {}).get("name") or ""
            if _norm(device) != _norm(self.device_name):
                return self._finish(f"Playing on {device}, not {self.device_name}")
            if item.get("type") != "track" or not item.get("id"):
                return self._finish("Not a Spotify track (podcast or local file), skipped")
            tid, name = item["id"], item.get("name", "")
            if not self.liked.has(item):
                return self._finish(f"Not in Liked Songs: {name}", tid)
            artist = (item.get("artists") or [{}])[0].get("name", "")
            self._search(name, artist)
            self._shown_track, self._shown_song, self._last_check = item, song, now
            self._finish(f"Showing genre search for {name}", tid)
        except Exception as e:
            self._api_error(e, now)

    def _finish(self, status, tid=None):
        self._handled = True
        if tid:
            self._last_handled_id = tid
        self.status = status
        log.info(status)

    def _check_still_liked(self, song, now):
        # Only while the shown song still plays: the user may have moved it into a playlist.
        if (self._shown_track is None or song != self._shown_song or not self.view.can_hide
                or now < self._blocked_until or now - self._last_check < RECHECK_SECONDS):
            return
        self._last_check = now
        try:
            if self.liked.has(self._shown_track):
                return
        except Exception as e:
            return self._api_error(e, now)
        self.view.hide()
        self._shown_track = None
        self.status = "Removed from Liked Songs, search hidden"
        log.info(self.status)

    def _api_error(self, e, now):
        code = e.http_status if isinstance(e, spotipy.SpotifyException) else None
        if code == 429:
            wait = _retry_after(e)
            self._blocked_until = now + wait
            self.status = f"Spotify rate limit, resuming in {_wait_text(wait)}"
            log.warning("Spotify rate limit, waiting %s s", wait)
        elif code == 403:
            self._blocked_until = now + 300
            self.status = "Spotify refused the request, retrying in 5 min"
            log.error("Spotify refused the request: %s", e)
        else:
            self._blocked_until = now + 30
            self.status = "Spotify error, retrying in 30 s"
            log.error("Spotify call failed: %s", e, exc_info=e)
            if isinstance(e, SpotifyOauthError) and "invalid_grant" in str(e) and self.token_path:
                with contextlib.suppress(OSError):
                    os.remove(self.token_path)  # the next attempt signs in again


def make_tray_icon():
    from PIL import Image
    with Image.open(resource_path("assets", "tray.png")) as source:
        return source.convert("RGBA").resize((64, 64), Image.LANCZOS)  # simplified art: the tray draws it at 16 px


def startup_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
        return True
    except OSError:
        return False


def set_startup(on):
    import winreg
    # CreateKeyEx opens the key, or creates it: a fresh Windows profile may not have one.
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if on:
            if getattr(sys, "frozen", False):
                command = f'"{sys.executable}"'  # the built exe starts the app by itself
            else:
                pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
                command = f'"{pythonw}" "{LAUNCHER}"'
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, command)
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(key, RUN_VALUE)


def build_tray(monitor, log_path, settings_path, quit_app):
    import pystray

    def toggle_startup(icon, item):
        try:
            set_startup(not startup_enabled())
        except OSError as e:
            log.error("Could not change Start with Windows: %s", e)

    def engine_item(engine):
        def choose(icon, item):
            monitor.use_engine(engine)
            if os.path.exists(settings_path):
                try:
                    save_setting(settings_path, "search_with", engine)
                except (OSError, StopIteration) as e:
                    log.error("Could not save the search engine: %s", e)
        return pystray.MenuItem(ENGINES[engine][0], choose, radio=True,
                                checked=lambda item: monitor.engine == engine)

    menu = pystray.Menu(
        pystray.MenuItem(lambda item: monitor.status, None, enabled=False),
        pystray.MenuItem("Search this song now", lambda icon, item: monitor.search_now()),
        pystray.MenuItem("Search with", pystray.Menu(*[engine_item(e) for e in ENGINES])),
        pystray.MenuItem("Pause", lambda icon, item: monitor.toggle_pause(),
                         checked=lambda item: monitor.paused),
        pystray.MenuItem("Start with Windows", toggle_startup, checked=lambda item: startup_enabled()),
        pystray.MenuItem("Settings file", lambda icon, item: os.startfile(settings_path),
                         visible=lambda item: os.path.exists(settings_path)),
        pystray.MenuItem("Open log", lambda icon, item: os.startfile(log_path)),
        pystray.MenuItem("Quit", quit_app),
    )
    icon = pystray.Icon(APP_NAME, make_tray_icon(), APP_NAME, menu=menu)

    def refresh():  # pystray builds the Windows menu once, so new text needs an explicit update
        icon.title = f"{APP_NAME}: {monitor.status}"[:127]  # Windows caps tooltips at 127 characters
        icon.update_menu()

    monitor.on_status = refresh
    return icon


def _worker(monitor, stop):
    try:
        monitor.player = LocalPlayer()  # built on this thread: WinRT objects stay with their thread
    except Exception:
        log.exception("Could not start Windows media detection")
        monitor.status = "Media detection failed, see log"
        return
    monitor.run(stop)


def main():
    data = data_dir()
    setup_logging(data)
    mutex = take_single_instance_lock()  # held until exit; a second copy returns quietly here
    if mutex is None:
        return
    cfg = load_settings(data)
    if cfg is None:
        return
    mode = cfg.OPEN_IN
    if mode not in ("window", "browser"):
        log.warning("OPEN_IN %r is not 'window' or 'browser'; using 'window'", mode)
        mode = "window"
    device = cfg.MY_DEVICE_NAME or os.environ.get("COMPUTERNAME") or socket.gethostname()
    token = os.path.join(data, "token.json")
    log.info("Started, following %s, searches open in: %s", device, mode)
    stop = threading.Event()
    monitor = Monitor(None, make_spotify(cfg.CLIENT_ID, token), BrowserView(), device, token_path=token)
    if cfg.SEARCH_WITH in ENGINES:
        monitor.engine = cfg.SEARCH_WITH
    else:
        log.warning("SEARCH_WITH %r is not one of %s; using google", cfg.SEARCH_WITH, ", ".join(ENGINES))

    webview = None
    if mode == "window":
        try:
            import webview
            window = webview.create_window(APP_NAME, html="", hidden=True, width=1000, height=800)
            monitor.view = WindowView(window)
        except Exception:
            log.exception("pywebview is unavailable; opening searches in the browser")
            webview = None

    tray = None

    def stop_tray():
        try:
            tray.stop()
        except Exception:  # may already be stopped by the other path
            pass

    def quit_app(icon=None, item=None):
        stop.set()
        if isinstance(monitor.view, WindowView):
            monitor.view.quit()  # destroy() makes webview.start() return below
        stop_tray()

    tray = build_tray(monitor, os.path.join(data, "app.log"), os.path.join(data, SETTINGS_FILE), quit_app)
    threading.Thread(target=_worker, args=(monitor, stop), name="monitor", daemon=True).start()
    if webview is None:
        tray.run()  # browser mode: the tray owns the main thread
    else:
        tray.run_detached()
        try:
            webview.start(private_mode=False, storage_path=os.path.join(data, "webview"))
        except Exception:
            log.exception("The search window failed; opening searches in the browser")
            monitor.view = BrowserView()
            stop.wait()  # the tray keeps running until Quit
        stop_tray()
    stop.set()
    logging.shutdown()
    os._exit(0)  # pystray/pywebview threads may not be daemons, so Quit ends the process explicitly


if __name__ == "__main__":
    main()
