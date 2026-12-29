# spotify-genre-searcher

A Windows tray app that looks up the genre of your Spotify Liked Songs. When a liked song plays on your PC, it shows a Google search for `SONG ARTIST genre`.

## What it does

- Notices a new song within a few seconds, whichever playlist or album it plays from
- Shows every search in one reusable window instead of opening a tab per song
- Hides the window when you remove the playing song from Liked Songs, for example after sorting it into a playlist
- Ignores playback on your phone, car and other devices

It reads the current song from Windows itself and only calls Spotify to check the device and whether the song is liked. That keeps it well away from Spotify's rate limits.

## Requirements

- Windows 10 or 11 with the Spotify desktop app
- Python 3.12 or newer
- Spotify Premium (Spotify requires it for personal developer apps)

## Setup

1. Install the dependencies from this folder:

   ```
   python -m pip install -r requirements.txt
   ```

2. Create an app at [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard). Tick **Web API** and add this redirect URI exactly: `http://127.0.0.1:8888/callback`

3. Copy `config.example.py` to `config.py` and paste in your **Client ID**. No client secret is needed.

4. Double-click `Spotify Genre Searcher.pyw` and play a song. Your browser opens once so you can approve access.

## Tray menu

Right-click the tray icon for:

- the current status
- **Search this song now**, which works on songs you have not liked
- **Pause**
- **Start with Windows**
- **Open log**
- **Quit**

## Settings

These go in `config.py`:

| Setting | Default | Meaning |
|---|---|---|
| `CLIENT_ID` | | Your Spotify app's Client ID |
| `MY_DEVICE_NAME` | `None` | Spotify device to follow. `None` uses this PC's name |
| `OPEN_IN` | `"window"` | `"window"` for one reusable window, `"browser"` for a new tab per song |

In browser mode, tabs cannot be reused or closed for you.

## If nothing happens

Hover over the tray icon to see what it is doing. If it says the song is playing on another device name, set `MY_DEVICE_NAME` to the name shown. **Open log** has the details.

The sign-in token, log and window data are stored in `%LOCALAPPDATA%\SpotifyGenreSearcher`.
