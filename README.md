# spotify-genre-searcher

A Windows tray app that looks up the genre of your Spotify Liked Songs. When a liked song plays on your PC, it shows a Google search for `SONG ARTIST genre`.

## What it does

- Notices a new song within a few seconds, whichever playlist or album it plays from
- Shows every search in one reusable window instead of opening a tab per song
- Hides the window when you remove the playing song from Liked Songs, for example after sorting it into a playlist
- Ignores playback on your phone, car and other devices

It reads the current song from Windows itself and only calls Spotify to check the device and whether the song is liked. That keeps it well away from Spotify's rate limits.

## Requirements

- Windows 10 (1809 or newer) or 11, 64-bit, with the Spotify desktop app
- Spotify Premium (Spotify requires it for personal developer apps)

## Install

1. Create an app at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard). Tick **Web API** and add this redirect URI exactly: `http://127.0.0.1:8888/callback`
2. Run `SpotifyGenreSearcher-Setup.exe` and paste in your app's **Client ID** when asked. You do not need the client secret or Python.
3. Play a song. Your browser opens once so you can approve access.

The installer is not code-signed, so Windows may show a SmartScreen warning.

To upgrade, run the newer installer over the old one. To uninstall, use Windows Settings > Apps. It asks whether to delete your Client ID, sign-in and log too.

## Tray menu

Right-click the tray icon for:

- the current status
- **Search this song now**, which works on songs you have not liked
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

In browser mode, tabs cannot be reused or closed for you.

## If nothing happens

Hover over the tray icon to see what it is doing. If it says the song is playing on another device name, set `device_name` to the name shown. **Open log** has the details.

The settings, sign-in token, log and window data are stored in `%LOCALAPPDATA%\SpotifyGenreSearcher`.

## Run from source

Needs Python 3.12 or newer.

```
python -m pip install -r requirements.txt
```

Copy `config.example.py` to `config.py`, add your Client ID, then double-click `Spotify Genre Searcher.pyw`.

To build the installer, install PyInstaller and [Inno Setup](https://jrsoftware.org/isinfo.php) 6.7, then:

```
pyinstaller --noconfirm packaging/app.spec
ISCC packaging\installer.iss
```

GitHub Actions does the same on every push, then installs, runs, upgrades and uninstalls the result.
