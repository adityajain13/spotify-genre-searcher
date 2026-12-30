"""Drives the installer window on Windows with the keyboard and checks what it leaves on the PC.

Run on Windows only: python tests/windows_setup.py "dist-installer/Spotify Genre Searcher Setup.exe"
Set OLD_SETUP to a 2.0.0 Inno Setup installer to also check the move from that version.
Exits nonzero on any failed check.
"""
import base64, configparser, ctypes, io, os, shutil, subprocess, sys, time, winreg

import psutil, pyautogui
from PIL import ImageGrab

setup = os.path.abspath(sys.argv[1])
old_setup = os.environ.get("OLD_SETUP")
NAME = "Spotify Genre Searcher"
EXE_NAME = NAME + ".exe"
FAKE_ID = "0123456789abcdef0123456789abcdef"
LOCAL, ROAM = os.environ["LOCALAPPDATA"], os.environ["APPDATA"]
PROGRAMS = os.path.join(os.environ["ProgramW6432"], NAME)
EXE = os.path.join(PROGRAMS, EXE_NAME)
UNINSTALL = os.path.join(PROGRAMS, "uninstall.exe")
OTHER = os.path.join(LOCAL, NAME)
DATA = os.path.join(LOCAL, "SpotifyGenreSearcher")
SETTINGS = os.path.join(DATA, "settings.ini")
APP_LOG = os.path.join(DATA, "app.log")
INNO_FOLDER = os.path.join(LOCAL, "Programs", NAME)
INNO_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{BE14FB11-DE7F-4267-89F7-3EB21CE5C32B}_is1"
MENU = os.path.join(ROAM, r"Microsoft\Windows\Start Menu\Programs")
MENU_LINK = os.path.join(MENU, NAME + ".lnk")
DESK = os.path.join(os.environ["USERPROFILE"], "Desktop", NAME + ".lnk")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "SpotifyGenreSearcher"
LISTED_KEY = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{NAME}"
failed = []


def check(what, ok, seen=""):
    print(("ok      " if ok else "FAILED  ") + what, seen if not ok else "", flush=True)
    if not ok:
        failed.append(what)


def until(fn, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.5)
    return False


def shot(name):
    img = ImageGrab.grab()
    img.thumbnail((1000, 800))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=60)
    print(f"SHOT {name} {base64.b64encode(buf.getvalue()).decode()}", flush=True)


def running(name=EXE_NAME):
    return [p.pid for p in psutil.process_iter(["name"]) if p.info["name"] == name]


def read_value(key_path, name, default=None):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as k:
            return winreg.QueryValueEx(k, name)[0]
    except OSError:
        return default


def at_start():
    return read_value(RUN_KEY, RUN_NAME)


def listed(name="InstallLocation"):
    return read_value(LISTED_KEY, name)


def client_id():
    """The Client ID in settings.ini, read the way the app reads it."""
    if not os.path.exists(SETTINGS):
        return None
    parser = configparser.ConfigParser(interpolation=None)
    with open(SETTINGS, encoding="utf-8-sig") as f:
        parser.read_file(f)
    return parser["settings"].get("client_id", "").strip()


def target(link):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(New-Object -ComObject WScript.Shell).CreateShortcut('{link}').TargetPath"], capture_output=True, text=True)
    return out.stdout.strip()


def drawn():
    """The window's button is on the screen, so its page is there to take a key. The accent is #1ed760."""
    img = ImageGrab.grab().convert("RGB")
    img.thumbnail((500, 400))
    return sum(abs(r - 30) < 14 and abs(g - 215) < 14 and abs(b - 96) < 14 for r, g, b in img.getdata()) > 60


def opened():
    check("the installer window is drawn", until(drawn, 60))
    time.sleep(5)


def to_front(verb="Install "):
    """Clicks beside the installer's picture, as a person would. A program started by a script opens behind."""
    user32 = ctypes.windll.user32
    user32.ShowWindow(user32.FindWindowW(None, NAME), 6)
    time.sleep(1)
    box = (ctypes.c_long * 4)()
    user32.GetWindowRect(user32.FindWindowW(None, verb + NAME), box)
    pyautogui.click(box[0] + 30, box[3] - 30)
    time.sleep(0.5)


def close_app():
    subprocess.run(["taskkill", "/F", "/IM", EXE_NAME], capture_output=True)
    time.sleep(2)


def wait_gone(folder, seconds=60):
    return until(lambda: not os.path.exists(folder), seconds)


scan = subprocess.run([r"C:\Program Files\Windows Defender\MpCmdRun.exe", "-Scan", "-ScanType", "3", "-File", setup, "-DisableRemediation"], capture_output=True, text=True)
print("Defender:", scan.returncode, scan.stdout.strip()[-300:].replace("\r\n", " | "))


def inno_migration():
    """Version 2.0.0 was an Inno Setup install in the person's own folder. This one takes it over."""
    print("== the move from the Inno Setup version", flush=True)
    done = subprocess.run([old_setup, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/CLIENTID={FAKE_ID}"], timeout=300)
    check("the old installer runs", done.returncode == 0, done.returncode)
    check("the old app is in its own folder", os.path.exists(os.path.join(INNO_FOLDER, EXE_NAME)))
    check("the old version counts as installed", (read_value(INNO_KEY, "InstallLocation") or "").rstrip("\\") == INNO_FOLDER)
    r = subprocess.run([setup, "/S"], timeout=300)
    check("the new installer takes over quietly", r.returncode == 0, r.returncode)
    check("the new app is in Program Files", os.path.exists(EXE))
    check("the old app is gone", until(lambda: not os.path.exists(os.path.join(INNO_FOLDER, EXE_NAME)), 60))
    check("the old version's list entry is gone", until(lambda: read_value(INNO_KEY, "InstallLocation") is None, 60))
    check("the old settings are kept", client_id() == FAKE_ID, client_id())
    check("Windows lists version 2.1.2 after the move", listed("DisplayVersion") == "2.1.2", listed("DisplayVersion"))
    r = subprocess.run([UNINSTALL, "/S"], timeout=300)
    check("the migrated app uninstalls quietly", r.returncode == 0 and wait_gone(PROGRAMS), r.returncode)
    shutil.rmtree(DATA, ignore_errors=True)


if old_setup:
    inno_migration()

# A first install, by the keyboard, with a typed Client ID
menu_before = set(os.listdir(MENU))
p = subprocess.Popen([setup])
opened()
to_front()
shot("connect")
pyautogui.write(FAKE_ID, interval=0.02)
pyautogui.press("enter")  # Next: the Client ID goes on to the choose step
time.sleep(1.5)
shot("choose")
pyautogui.press("enter")  # Install has the focus
check("it installs", until(lambda: os.path.exists(EXE), 60))
check("the Client ID is saved", until(lambda: client_id() == FAKE_ID, 30), client_id())
check("a Start menu shortcut, not in a folder", until(lambda: set(os.listdir(MENU)) - menu_before == {NAME + ".lnk"}), set(os.listdir(MENU)) - menu_before)
check("the shortcut opens the app", target(MENU_LINK).lower() == EXE.lower(), target(MENU_LINK))
check("no desktop shortcut unless asked", not os.path.exists(DESK))
check("starts with Windows on a first install, with the quoted path and no --hidden", at_start() == f'"{EXE}"', at_start())
time.sleep(2)
shot("installed")
check("the app is not opened unasked", not running())
pyautogui.press("enter")  # Open has the focus
check("Open starts the app", until(lambda: running()))
check("the installer closes", until(lambda: p.poll() is not None))
time.sleep(10)
check("the installed app stays alive for 10 seconds", bool(running()))
log_text = open(APP_LOG, encoding="utf-8").read() if os.path.exists(APP_LOG) else ""
print("---- app.log ----")
print(log_text)
print("----")
check("app.log exists", bool(log_text))
check("app.log has no ERROR or Traceback", "ERROR" not in log_text and "Traceback" not in log_text)

# An update while the app runs: the Client ID stays, and the desktop shortcut is added
p = subprocess.Popen([setup])
opened()
to_front()
shot("update")
for _ in range(4):  # from Update back to the Desktop shortcut: Change Client ID, Change, Start with Windows, Desktop
    pyautogui.hotkey("shift", "tab")
    time.sleep(0.3)
pyautogui.press("space")
time.sleep(0.5)
for _ in range(4):  # forward to Update again
    pyautogui.press("tab")
    time.sleep(0.3)
pyautogui.press("enter")
check("an update adds the desktop shortcut", until(lambda: os.path.exists(DESK), 60))
check("and keeps the Client ID", client_id() == FAKE_ID, client_id())
check("and keeps starting with Windows", at_start() == f'"{EXE}"', at_start())
time.sleep(3)
shot("update-done")
pyautogui.press("escape")
check("Escape closes it", until(lambda: p.poll() is not None))
check("the Start menu shortcut is still there", os.path.exists(MENU_LINK))
leftovers = lambda: [f for f in os.listdir(os.environ["TEMP"]) if f.startswith(NAME)]
check("no unpacked files stay behind", until(lambda: not leftovers(), 20), leftovers())

close_app()
check("Windows lists version 2.1.2", listed("DisplayVersion") == "2.1.2", listed("DisplayVersion"))
check("the app is in Program Files", listed() == PROGRAMS, listed())

# Moving: the app goes along with everything that points to it, and other files in the old folder stay
with open(os.path.join(PROGRAMS, "not ours.txt"), "w") as f:
    f.write("stays")
r = subprocess.run(f'"{setup}" /S /D={OTHER}', timeout=300)
check("it moves to another folder", r.returncode == 0 and os.path.exists(os.path.join(OTHER, EXE_NAME)), r.returncode)
check("the old copy is gone", not os.path.exists(EXE) and not os.path.exists(UNINSTALL), os.listdir(PROGRAMS))
check("a file that is not ours stays", os.listdir(PROGRAMS) == ["not ours.txt"], os.listdir(PROGRAMS))
check("Windows lists the new folder", listed() == OTHER, listed())
check("both shortcuts follow", all(target(l).lower().startswith(OTHER.lower()) for l in (DESK, MENU_LINK)))
check("start with Windows follows", (at_start() or "") == f'"{os.path.join(OTHER, EXE_NAME)}"', at_start())
check("the Client ID is kept", client_id() == FAKE_ID, client_id())
r = subprocess.run([setup, "/S", f"/D={PROGRAMS}"], timeout=300)
check("and back to Program Files", r.returncode == 0 and os.path.exists(EXE) and not os.path.exists(OTHER), r.returncode)
os.remove(os.path.join(PROGRAMS, "not ours.txt"))
with open(EXE, "rb") as f:
    whole = f.read()
check("the app is whole", len(whole) > 5_000_000 and whole[:2] == b"MZ", len(whole))

# The smoke test of the installed app. It switches Start with Windows on and off, so it runs last.
smoke_log = os.path.join(os.environ["TEMP"], "spotify-genre-smoke.log")
if os.path.exists(smoke_log):
    os.remove(smoke_log)
smoke = subprocess.run([EXE, "--smoke-test", smoke_log], timeout=240)
if os.path.exists(smoke_log):
    with open(smoke_log, encoding="utf-8") as f:
        print(f.read(), flush=True)
check("the installed app passes its smoke test", smoke.returncode == 0 and os.path.exists(smoke_log), smoke.returncode)
check("the smoke log reports success", os.path.exists(smoke_log) and "all Windows smoke checks passed" in open(smoke_log, encoding="utf-8").read())


def uninstall(shots, *keys):
    """Starts it the way Windows' settings do, and answers with the keyboard."""
    subprocess.Popen(listed("UninstallString"))
    time.sleep(4)
    until(drawn, 40)
    time.sleep(4)
    to_front("Uninstall ")
    shot(shots)
    for key in keys:
        pyautogui.press(key)
        time.sleep(0.4)
        if key == "space":
            shot(shots + "-box")


# Uninstalling keeps the settings
uninstall("uninstall", "tab", "enter")  # Cancel has the focus, so Enter by accident does nothing
check("uninstalling removes the app and its folder", wait_gone(PROGRAMS), os.path.exists(PROGRAMS) and os.listdir(PROGRAMS))
check("and its shortcuts", until(lambda: not os.path.exists(DESK) and not os.path.exists(MENU_LINK)))
check("and its place in Windows' list", until(lambda: listed("DisplayName") is None))
check("and the start with Windows", at_start() is None, at_start())
check("the settings stay", os.path.exists(SETTINGS) and client_id() == FAKE_ID, client_id())
time.sleep(2)
shot("uninstalled")
pyautogui.press("enter")
work = os.path.join(os.environ["TEMP"], "spotify-genre-searcher-uninstall")
check("nothing of the uninstaller stays behind", until(lambda: not os.path.exists(work), 40), os.path.exists(work) and os.listdir(work))

# Again, and this time the settings are deleted too
check("it installs again quietly", subprocess.run([setup, "/S", f"/ID={FAKE_ID}"], timeout=300).returncode == 0 and os.path.exists(EXE))
check("the settings are still there", client_id() == FAKE_ID, client_id())
subprocess.Popen(listed("UninstallString"))
time.sleep(4)
until(drawn, 40)
time.sleep(4)
to_front("Uninstall ")
pyautogui.hotkey("shift", "tab")  # from Cancel to the box
time.sleep(0.4)
pyautogui.press("space")
time.sleep(1)
shot("delete")
pyautogui.press("tab")  # Cancel
pyautogui.press("tab")  # Uninstall and delete settings
pyautogui.press("enter")
check("the settings go when the box is ticked", wait_gone(DATA, 60))
check("and the app", wait_gone(PROGRAMS, 60))
time.sleep(2)
pyautogui.press("enter")

# A quiet install with a Client ID, and a quiet uninstall that keeps nothing it does not own
subprocess.run([setup, "/S", f"/ID={FAKE_ID}"], timeout=300)
check("a quiet install writes the Client ID", client_id() == FAKE_ID, client_id())
subprocess.run([UNINSTALL, "/S"], timeout=300)
check("a quiet uninstall works too", wait_gone(PROGRAMS, 60))
check("and keeps the settings", os.path.exists(SETTINGS))
shutil.rmtree(DATA, ignore_errors=True)
print("FAILED" if failed else "ALL OK", failed)
sys.exit(1 if failed else 0)
