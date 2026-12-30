# Copy this file to config.py in the same folder and fill in your own values.
# config.py is gitignored, so your Client ID stays out of the repo.

# From your app at https://developer.spotify.com/dashboard
# In that app's settings, add this Redirect URI, or sign-in will fail:
#     http://127.0.0.1:8888/callback
CLIENT_ID = "your_client_id"

# The Spotify device name to watch. None means this PC's Windows computer name,
# which is Spotify's default device name. Playback on other devices is ignored.
MY_DEVICE_NAME = None

# "window": searches open in one reusable window that hides instead of closing.
# "browser": each search opens in a new tab in your default browser.
OPEN_IN = "window"

# "google", "duckduckgo" or "bing". Also in the tray menu under "Search with".
SEARCH_WITH = "google"
