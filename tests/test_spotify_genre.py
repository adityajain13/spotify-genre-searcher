"""Unit tests for spotify_genre. They run on Linux too: no Windows APIs are touched."""
import contextlib
import os
import subprocess
import sys
import threading
import types
import urllib.parse

import pytest
import spotipy
from spotipy.oauth2 import SpotifyOauthError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import spotify_genre as sg  # noqa: E402

T0 = 1000.0


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


def saved(tid, name=None, artist="Someone else"):
    return {"id": tid, "name": name or f"title of {tid}", "artists": [{"name": artist}]}


class FakePlayer:
    def __init__(self):
        self.song = None

    def now_playing(self):
        return self.song


class FakeSpotify:
    def __init__(self):
        self.playbacks = []   # answers to current_playback, in order; the last one repeats
        self.errors = []      # exceptions raised by the next current_playback calls
        self.liked = set()
        self.playback_calls = 0
        self.list_calls = 0

    def current_playback(self):
        self.playback_calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return self.playbacks.pop(0) if len(self.playbacks) > 1 else self.playbacks[0]

    def current_user_saved_tracks(self, limit, offset):
        self.list_calls += 1
        songs = [i if isinstance(i, dict) else saved(i) for i in self.liked]
        return {"total": len(songs), "items": [{"track": t} for t in songs[offset:offset + limit]]}


class FakeView:
    def __init__(self, can_hide=True):
        self.can_hide = can_hide
        self.shown = []
        self.hides = 0

    def show(self, url):
        self.shown.append(url)

    def hide(self):
        self.hides += 1


def playback(tid="t1", name="Song", artist="Artist", device="PC", kind="track"):
    return {"device": {"name": device},
            "item": {"type": kind, "id": tid, "name": name, "artists": [{"name": artist}]}}


def make(view=None, **kwargs):
    clock, player, sp = Clock(), FakePlayer(), FakeSpotify()
    view = view or FakeView()
    mon = sg.Monitor(player, sp, view, kwargs.pop("device", "PC"), clock=clock,
                     sleep=lambda s: None, **kwargs)
    return mon, player, sp, view, clock


def tick_n(mon, clock, n):
    for _ in range(n):
        mon.tick()
        clock.t += 1


URL = sg.search_url("Song", "Artist")


def test_search_url_encodes_ampersand_and_non_ascii():
    url = sg.search_url("Rock & Roll", "Zoë Keating")
    assert url.startswith("https://www.google.com/search?")
    query = urllib.parse.urlsplit(url).query
    assert query == "q=Rock+%26+Roll+Zo%C3%AB+Keating+genre"
    assert urllib.parse.parse_qs(query) == {"q": ["Rock & Roll Zoë Keating genre"]}


def test_liked_song_shows_once_after_three_seconds():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 3)  # seen for 0, 1 and 2 seconds: not yet
    assert sp.playback_calls == 0
    tick_n(mon, clock, 1)  # seen for 3 seconds
    assert view.shown == [URL]
    assert sp.playback_calls == 1
    tick_n(mon, clock, 10)  # no second search for the same song
    assert view.shown == [URL]
    assert sp.playback_calls == 1


def test_skipped_songs_make_no_api_calls():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    for i in range(20):
        player.song = (f"Song {i}", "Artist")
        tick_n(mon, clock, 2)
    assert sp.playback_calls == 0
    assert sp.list_calls == 0
    assert view.shown == []


def test_song_not_in_liked_songs_is_not_shown():
    mon, player, sp, view, clock = make()
    sp.liked = set()
    sp.playbacks = [playback("t1")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 6)
    assert sp.playback_calls == 1
    assert sp.list_calls == 1
    assert view.shown == []


def test_song_on_another_device_is_not_shown():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1", device="Phone")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 6)
    assert view.shown == []
    assert sp.list_calls == 0
    assert "Phone" in mon.status and "PC" in mon.status


def test_pause_and_resume_same_song_does_not_search_again():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 4)
    assert len(view.shown) == 1
    player.song = None  # paused or stopped
    tick_n(mon, clock, 5)
    player.song = ("Song", "Artist")  # resumed
    tick_n(mon, clock, 5)
    assert len(view.shown) == 1
    assert sp.playback_calls == 1


def test_paused_monitor_does_nothing_until_resumed():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    player.song = ("Song", "Artist")
    mon.toggle_pause()
    tick_n(mon, clock, 6)
    assert sp.playback_calls == 0 and view.shown == []
    mon.toggle_pause()
    tick_n(mon, clock, 4)
    assert view.shown == [URL]


def test_stale_answer_is_retried_until_title_matches():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    stale = playback("t0", name="Previous Song")
    sp.playbacks = [stale, stale, playback("t1")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 8)  # attempts at seconds 3, 5 and 7
    assert sp.playback_calls == 3
    assert view.shown == [URL]


def test_stale_answer_gives_up_after_five_attempts():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [{"device": {"name": "PC"}, "item": None}]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 20)
    assert sp.playback_calls == 5
    assert view.shown == []
    assert "did not match" in mon.status


def test_rate_limit_blocks_calls_until_retry_after_then_searches():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    sp.errors = [spotipy.SpotifyException(429, -1, "rate", headers={"Retry-After": "7368"})]
    player.song = ("Song", "Artist")
    start = clock.t
    tick_n(mon, clock, 4)  # the first attempt, at start + 3, hits the limit
    assert sp.playback_calls == 1
    assert "rate limit" in mon.status
    clock.t = start + 3 + 7367
    mon.tick()
    assert sp.playback_calls == 1
    clock.t = start + 3 + 7368
    mon.tick()
    assert sp.playback_calls == 2
    assert view.shown == [URL]


def test_forbidden_blocks_for_five_minutes():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    sp.errors = [spotipy.SpotifyException(403, -1, "no")]
    player.song = ("Song", "Artist")
    start = clock.t
    tick_n(mon, clock, 4)
    assert "refused" in mon.status
    clock.t = start + 3 + 299
    mon.tick()
    assert sp.playback_calls == 1
    clock.t = start + 3 + 300
    mon.tick()
    assert view.shown == [URL]


def test_other_error_blocks_30_seconds_and_keeps_the_song():
    mon, player, sp, view, clock = make()
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    sp.errors = [RuntimeError("network down")]
    player.song = ("Song", "Artist")
    start = clock.t
    tick_n(mon, clock, 4)
    assert sp.playback_calls == 1 and view.shown == []
    clock.t = start + 3 + 29
    mon.tick()
    assert sp.playback_calls == 1
    clock.t = start + 3 + 30
    mon.tick()
    assert view.shown == [URL]


def test_invalid_grant_deletes_token_file(tmp_path):
    token = tmp_path / "token.json"
    token.write_text("{}")
    mon, player, sp, view, clock = make(token_path=str(token))
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    sp.errors = [SpotifyOauthError("invalid_grant: Invalid refresh token")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 4)
    assert not token.exists()


def test_song_removed_from_liked_hides_the_window():
    mon, player, sp, view, clock = make(view=FakeView(can_hide=True))
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 4)
    assert len(view.shown) == 1
    sp.liked.discard("t1")  # the user moved it into a playlist
    tick_n(mon, clock, 30)
    assert view.hides == 1


def test_browser_view_is_never_hidden(monkeypatch):
    opened = []
    monkeypatch.setattr(sg.webbrowser, "open", opened.append)
    mon, player, sp, view, clock = make(view=sg.BrowserView())
    sp.liked = {"t1"}
    sp.playbacks = [playback("t1")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 4)
    sp.liked.discard("t1")
    tick_n(mon, clock, 30)
    assert opened == [URL]
    assert sp.list_calls == 1  # the check that would hide it never runs


@pytest.mark.parametrize("pb", [
    playback("e1", kind="episode"),
    {"device": {"name": "PC"}, "item": {"type": "track", "id": None, "name": "Song",
                                       "artists": [{"name": "Artist"}]}},
], ids=["podcast", "local-file"])
def test_podcasts_and_local_files_are_ignored(pb):
    mon, player, sp, view, clock = make()
    sp.liked = {"e1"}
    sp.playbacks = [pb]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 6)
    assert view.shown == []
    assert sp.list_calls == 0


def test_search_now_searches_an_unliked_song_without_waiting():
    mon, player, sp, view, clock = make()
    sp.liked = set()
    sp.playbacks = [playback("t1")]
    player.song = ("Song", "Artist")
    tick_n(mon, clock, 1)
    mon.search_now()
    tick_n(mon, clock, 1)
    assert view.shown == [URL]
    assert sp.playback_calls == 0
    tick_n(mon, clock, 10)
    assert view.shown == [URL]


def test_run_keeps_going_after_a_tick_fails():
    mon, _, _, _, _ = make()
    stop = threading.Event()
    calls = {"n": 0}

    def flaky_tick():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom")
        if calls["n"] == 3:
            stop.set()

    mon.tick = flaky_tick
    mon.run(stop)
    assert calls["n"] == 3


class Hooks(list):
    """Stands in for pywebview's events.closing, which accepts handlers with +=."""

    def __iadd__(self, handler):
        self.append(handler)
        return self


class FakeWindow:
    def __init__(self):
        self.events = types.SimpleNamespace(closing=Hooks())
        self.loaded, self.shows, self.hides, self.destroyed = [], 0, 0, 0

    def load_url(self, url):
        self.loaded.append(url)

    def show(self):
        self.shows += 1

    def hide(self):
        self.hides += 1

    def destroy(self):
        self.destroyed += 1

    def fire_closing(self):
        return [handler() for handler in self.events.closing][0]


def test_window_view_hides_on_close_and_only_quits_when_asked(monkeypatch):
    fronts = []
    monkeypatch.setattr(sg.WindowView, "_to_front", lambda self: fronts.append(1))  # Windows only
    monkeypatch.setattr(sg.WindowView, "_listen_for_keys", lambda self: None)  # Windows only
    win = FakeWindow()
    view = sg.WindowView(win)
    view.show("https://a.example")
    view.show("https://b.example")
    assert win.loaded == ["https://a.example", "https://b.example"]
    assert len(fronts) == 2  # every song brings it forward, even when it is open already
    assert win.fire_closing() is False  # the X button
    assert view.visible is False and win.hides == 1
    view.show("https://c.example")
    assert view.visible is True and win.shows == 3
    view.quit()
    assert win.destroyed == 1
    assert win.fire_closing() is True


def test_retry_after_defaults_to_60_seconds():
    assert sg._retry_after(spotipy.SpotifyException(429, -1, "x", headers=None)) == 60
    assert sg._retry_after(spotipy.SpotifyException(429, -1, "x", headers={"Retry-After": "soon"})) == 60
    assert sg._wait_text(7368) == "2 h 3 min"
    assert sg._wait_text(60) == "1 min"


def test_data_dir_falls_back_to_home_without_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    path = sg.data_dir()
    assert path == os.path.join(str(tmp_path), ".spotify-genre-searcher")
    assert os.path.isdir(path)


def test_import_works_without_localappdata_or_config(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "LOCALAPPDATA"}
    env["PYTHONPATH"] = ROOT
    proc = subprocess.run([sys.executable, "-c", "import spotify_genre"], cwd=str(tmp_path),
                          env=env, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# --- settings.ini, bundled files and startup (no Windows calls) ---

def write_ini(path, text, bom=False):
    path.write_bytes(("\ufeff" if bom else "").encode("utf-8") + text.encode("utf-8"))
    return str(path)


def test_read_settings_ini_reads_all_three_keys(tmp_path):
    path = write_ini(tmp_path / "settings.ini",
                     "[settings]\nclient_id = 0123456789abcdef0123456789abcdef\n"
                     "device_name = Living Room PC\nopen_in = browser\n")
    cfg = sg.read_settings_ini(path)
    assert cfg.CLIENT_ID == "0123456789abcdef0123456789abcdef"
    assert cfg.MY_DEVICE_NAME == "Living Room PC"
    assert cfg.OPEN_IN == "browser"


def test_read_settings_ini_blank_values_take_defaults(tmp_path):
    path = write_ini(tmp_path / "settings.ini",
                     "[settings]\nclient_id=abc\ndevice_name=\nopen_in=\n")
    cfg = sg.read_settings_ini(path)
    assert cfg.MY_DEVICE_NAME is None
    assert cfg.OPEN_IN == "window"


def test_read_settings_ini_missing_file_raises_oserror(tmp_path):
    with pytest.raises(OSError):
        sg.read_settings_ini(str(tmp_path / "settings.ini"))


def test_read_settings_ini_accepts_a_byte_order_mark(tmp_path):
    path = write_ini(tmp_path / "settings.ini", "[settings]\nclient_id=abc\n", bom=True)
    assert sg.read_settings_ini(path).CLIENT_ID == "abc"


def test_read_settings_ini_keeps_percent_signs(tmp_path):
    path = write_ini(tmp_path / "settings.ini",
                     "[settings]\nclient_id=abc\ndevice_name=Studio 100% PC\n")
    assert sg.read_settings_ini(path).MY_DEVICE_NAME == "Studio 100% PC"


@pytest.fixture
def frozen_app(monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    errors = []
    monkeypatch.setattr(sg, "_show_message", errors.append)
    return errors


def test_load_settings_reads_the_data_folder_when_frozen(tmp_path, frozen_app):
    write_ini(tmp_path / "settings.ini", "[settings]\nclient_id=0123456789abcdef0123456789abcdef\n")
    cfg = sg.load_settings(str(tmp_path))
    assert cfg.CLIENT_ID == "0123456789abcdef0123456789abcdef"
    assert cfg.OPEN_IN == "window"
    assert frozen_app == []


def test_load_settings_placeholder_client_id_shows_installer_message(tmp_path, frozen_app):
    write_ini(tmp_path / "settings.ini", "[settings]\nclient_id=your_client_id\n")
    assert sg.load_settings(str(tmp_path)) is None
    assert len(frozen_app) == 1 and "installer" in frozen_app[0]


def test_load_settings_blank_client_id_is_an_error(tmp_path, frozen_app):
    write_ini(tmp_path / "settings.ini", "[settings]\nclient_id=\n")
    assert sg.load_settings(str(tmp_path)) is None
    assert len(frozen_app) == 1


def test_load_settings_missing_file_shows_message(tmp_path, frozen_app):
    assert sg.load_settings(str(tmp_path)) is None
    assert len(frozen_app) == 1 and "settings.ini could not be loaded" in frozen_app[0]


def test_resource_path_is_next_to_the_source_when_not_frozen(monkeypatch):
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    expected = os.path.join(ROOT, "assets", "icon.png")
    assert sg.resource_path("assets", "icon.png") == expected


def test_resource_path_is_inside_the_bundle_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert sg.resource_path("assets", "icon.png") == os.path.join(str(tmp_path), "assets", "icon.png")


def test_tray_icon_is_the_bundled_png_at_64_pixels():
    image = sg.make_tray_icon()
    assert image.size == (64, 64)
    assert image.mode == "RGBA"


class FakeRegistry:
    """Stands in for winreg, which only exists on Windows."""

    def __init__(self, monkeypatch):
        self.values = {}
        module = types.ModuleType("winreg")
        module.HKEY_CURRENT_USER = 1
        module.KEY_SET_VALUE = 2
        module.REG_SZ = 1
        module.CreateKeyEx = lambda hive, key, reserved, access: self._key()
        module.SetValueEx = lambda key, name, reserved, kind, value: self.values.__setitem__(name, value)
        module.DeleteValue = self._delete
        monkeypatch.setitem(sys.modules, "winreg", module)

    @staticmethod
    def _key():
        return contextlib.nullcontext()

    def _delete(self, key, name):
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_set_startup_writes_the_exe_alone_when_frozen(monkeypatch):
    registry = FakeRegistry(monkeypatch)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Apps\Spotify Genre Searcher\Spotify Genre Searcher.exe")
    sg.set_startup(True)
    assert registry.values[sg.RUN_VALUE] == '"C:\\Apps\\Spotify Genre Searcher\\Spotify Genre Searcher.exe"'
    sg.set_startup(False)
    assert sg.RUN_VALUE not in registry.values


def test_set_startup_off_when_value_is_already_missing(monkeypatch):
    registry = FakeRegistry(monkeypatch)
    sg.set_startup(False)
    assert registry.values == {}


def test_another_release_of_a_liked_song_is_searched_and_hides_when_it_is_unliked():
    mon, player, sp, view, clock = make()
    sp.liked = [saved(f"x{i}") for i in range(130)]
    sp.liked[97] = saved("saved-release", "song ", "ARTIST")  # found by title and artist
    sp.playbacks, player.song = [playback(tid="played-release")], ("Song", "Artist")
    tick_n(mon, clock, 45)
    assert view.shown == [URL] and view.hides == 0
    assert sp.list_calls == 3 + 2  # the whole list once, then one page for each later look
    del sp.liked[97]
    tick_n(mon, clock, 25)
    assert view.hides == 1


def test_another_song_with_the_same_title_is_not_liked():
    mon, player, sp, view, clock = make()
    sp.liked = [saved("a", "Song", "Another Artist"), saved("b", "Song - Live", "Artist")]
    sp.playbacks, player.song = [playback()], ("Song", "Artist")
    tick_n(mon, clock, 30)
    assert view.shown == []


def liked_songs(songs):
    clock, sp = Clock(), FakeSpotify()
    sp.liked = songs
    return sg.LikedSongs(sp, clock), sp, clock


def test_liked_songs_follow_what_is_added_and_removed():
    songs = [saved(f"x{i}") for i in range(300)]
    liked, sp, clock = liked_songs(songs)
    assert liked.has(saved("x200"))
    songs.insert(0, saved("new"))
    assert liked.has(saved("new"))  # liked after the list was read
    del songs[1:20]  # sorted into playlists: everything below moves up
    assert liked.has(saved("x200")) and not liked.has(saved("x5"))
    del songs[1:60]  # too many to go by the remembered place
    calls = sp.list_calls
    assert liked.has(saved("x250")) and sp.list_calls > calls + 1  # read again
    calls = sp.list_calls
    assert liked.has(saved("x251")) and sp.list_calls == calls + 1


def test_a_song_is_recognised_by_its_recording_code():
    song = dict(saved("a", "Your Love"), external_ids={"isrc": "USSM18500224"})
    liked, _, _ = liked_songs([song])
    assert liked.has(dict(saved("b", "Your Love - Remastered"), external_ids={"isrc": "USSM18500224"}))


def test_switching_the_search_engine_changes_the_open_search_and_later_ones():
    mon, player, sp, view, clock = make()
    sp.playbacks, sp.liked, player.song = [playback()], {"t1"}, ("Song", "Artist")
    tick_n(mon, clock, 6)
    view.visible = True
    mon.use_engine("duckduckgo")
    assert view.shown == [URL, "https://duckduckgo.com/?q=Song+Artist+genre"]


def test_saving_the_engine_keeps_the_other_settings(tmp_path):
    path = tmp_path / "settings.ini"
    path.write_text("[settings]\nclient_id = abc\ndevice_name = My 100% PC\nopen_in = window\n", encoding="utf-8-sig")
    assert sg.read_settings_ini(path).SEARCH_WITH == "google"
    for engine in ("bing", "duckduckgo"):  # added first, then changed
        sg.save_setting(path, "search_with", engine)
        cfg = sg.read_settings_ini(path)
        assert (cfg.SEARCH_WITH, cfg.CLIENT_ID, cfg.MY_DEVICE_NAME) == (engine, "abc", "My 100% PC")
    assert path.read_text(encoding="utf-8").count("search_with") == 1
