# spotify-genre-searcher

A Windows tray app that looks up the genre of your Spotify Liked Songs. When a liked song plays on your PC, it shows a Google search for `SONG ARTIST genre`.

## What it does

- Notices a new song within a few seconds, whichever playlist or album it plays from
- Shows every search in one reusable window, brought to the front, instead of opening a tab per song
- Closes with **Ctrl+W** or the X, and comes back with the next liked song
- Hides the window when you remove the playing song from Liked Songs, for example after sorting it into a playlist
- Ignores playback on your phone, car and other devices

It reads the current song from Windows itself and only calls Spotify to check the device and whether the song is liked. That keeps it well away from Spotify's rate limits.

## Requirements

- Windows 10 (1809 or newer) or 11, 64-bit, with the Spotify desktop app
- Spotify Premium (Spotify requires it for personal developer apps)

## Install

1. Create an app at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard). Tick **Web API** and add this redirect URI exactly: `http://127.0.0.1:8888/callback`
2. Run `Spotify Genre Searcher Setup.exe`. Paste in your app's **Client ID** when asked. You do not need the client secret or Python.
3. Choose where it goes. The default is `C:\Program Files\Spotify Genre Searcher`, which needs Windows' permission, so Windows asks first. Choose **Yes**, or pick a folder you own.
4. Play a song. Your browser opens once so you can approve access.

The installer is not code-signed, so Windows may show a SmartScreen warning.

To install without the window, run `Spotify Genre Searcher Setup.exe /S`. Add `/D="folder"` for another folder and `/ID=yourclientid` for the Client ID. Without `/ID=` the saved Client ID stays.

## Upgrade

Run the newer `Spotify Genre Searcher Setup.exe`. It says you have the app already, updates it and keeps your settings. The window can also change the Client ID with **Change Client ID**.

Version 2.0.0 was installed by an older installer into `%LOCALAPPDATA%\Programs\Spotify Genre Searcher`. The new installer takes that copy over: it runs the old version's own uninstaller first, and keeps your settings.

## Uninstall

Use Windows Settings > Apps, or run `uninstall.exe` in the app's folder. It takes the app off this PC and keeps your settings, for when you install it again. Tick **Delete my settings and Spotify sign-in too** to delete them as well.

## Tray menu

Right-click the tray icon for:

- the current status
- **Search this song now**, which works on songs you have not liked
- **Search with**, to use DuckDuckGo or Bing when Google keeps asking whether you are a robot
- **Pause**
- **Start with Windows**
- **Settings file**
- **Open log**
- **Quit**

## Settings

Open **Settings file** from the tray menu, then restart the app after a change.

| Setting | Default | Meaning |
|---|---|---|
| `client_id` | | Your Spotify app's Client ID |
| `device_name` | blank | Spotify device to follow. Blank uses this PC's name |
| `open_in` | `window` | `window` for one reusable window, `browser` for a new tab per song |
| `search_with` | `google` | `google`, `duckduckgo` or `bing`. Also in the tray menu |

In browser mode, tabs cannot be reused or closed for you.

## If nothing happens

Hover over the tray icon to see what it is doing. If it says the song is playing on another device name, set `device_name` to the name shown. **Open log** has the details.

The settings, sign-in token, log and window data are stored in `%LOCALAPPDATA%\SpotifyGenreSearcher`. Uninstalling keeps them unless you ask for them to be deleted.

## Run from source

Needs Python 3.12 or newer.

```
python -m pip install -r requirements.txt
```

Copy `config.example.py` to `config.py`, add your Client ID, then double-click `Spotify Genre Searcher.pyw`.

To build the installer, install PyInstaller and [Rust](https://rustup.rs) (stable), then, in the repo root:

```
pyinstaller --noconfirm packaging/app.spec
```

Zip the contents of `dist\Spotify Genre Searcher\` (the exe and `_internal` at the top of the zip) as `app.zip`. Then in `setup`, build the uninstaller first and the installer with the app and the uninstaller inside:

```
cd setup
cargo build --release
copy target\release\spotify-genre-searcher-setup.exe uninstall.exe
set SETUP_APP=C:\full\path\to\app.zip
set SETUP_UNINSTALLER=C:\full\path\to\setup\uninstall.exe
cargo build --release
```

The installer is `setup\target\release\spotify-genre-searcher-setup.exe`. Rename it to `Spotify Genre Searcher Setup.exe`.

GitHub Actions does the same on every push, then installs, runs, upgrades, moves and uninstalls the result with `tests/windows_setup.py`.
