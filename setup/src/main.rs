#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]
//! The window that installs, updates, moves and uninstalls Spotify Genre Searcher.
//!
//! It runs as the person, never as administrator. Only when a folder such as Program Files
//! needs permission does it start itself once more as administrator, with one small job:
//! put the app's files in that folder, or take them out (see `files.rs`).

mod files;
mod settings;
mod system;

use serde::{Deserialize, Serialize};
use std::ffi::OsString;
use std::path::{Path, PathBuf};
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindowBuilder};

const NAME: &str = "Spotify Genre Searcher";
const VERSION: &str = env!("CARGO_PKG_VERSION");
const UNINSTALLER: bool = cfg!(uninstaller);
const DASHBOARD: &str = "https://developer.spotify.com/dashboard";
const BAD_ID: &str = "That is not a Client ID. It is 32 letters and numbers.";

#[derive(Serialize)]
struct Folder {
    folder: String,
    /// Windows will ask for permission before anything is written there.
    asks: bool,
}

impl From<PathBuf> for Folder {
    fn from(p: PathBuf) -> Folder {
        Folder {
            asks: !files::can_write(&p),
            folder: p.to_string_lossy().into_owned(),
        }
    }
}

#[derive(Serialize)]
struct Facts {
    uninstaller: bool,
    version: &'static str,
    folder: Folder,
    /// Already installed, by this installer or by the Inno Setup one: the window offers an update.
    installed: bool,
    start_menu: bool,
    desktop: bool,
    with_windows: bool,
    /// The Client ID saved in settings.ini, or blank.
    client_id: String,
}

#[derive(Deserialize)]
struct Choices {
    folder: String,
    start_menu: bool,
    desktop: bool,
    with_windows: bool,
    /// Blank keeps the one already saved. The window always sends a valid one.
    client_id: String,
}

/// The three options as they start out. A first install gets the Start menu shortcut and
/// Start with Windows. An install that is already there keeps what it has.
struct Options {
    start_menu: bool,
    desktop: bool,
    with_windows: bool,
}

fn installed() -> bool {
    system::installed_in().is_some() || system::inno_in().is_some()
}

fn options_now(installed: bool) -> Options {
    let exists = |link: Option<PathBuf>| link.is_some_and(|l| l.exists());
    Options {
        start_menu: !installed || exists(system::start_menu_link()),
        desktop: installed && exists(system::desktop_link()),
        with_windows: !installed || system::starts_with_windows(),
    }
}

#[tauri::command]
async fn facts() -> Facts {
    let ours = system::installed_in();
    let installed = ours.is_some() || system::inno_in().is_some();
    let folder = match (UNINSTALLER, folder_after("--from")) {
        (true, Some(from)) => from,
        _ => ours.unwrap_or_else(system::usual_folder),
    };
    let options = options_now(installed);
    Facts {
        uninstaller: UNINSTALLER,
        version: VERSION,
        folder: folder.into(),
        installed,
        start_menu: options.start_menu,
        desktop: options.desktop,
        with_windows: options.with_windows,
        client_id: settings::client_id_in(&files::read_settings()).unwrap_or_default(),
    }
}

/// The folder the person picked, with the app's name added when they picked its parent.
#[tauri::command]
async fn pick_folder(now: String) -> Option<Folder> {
    Some(files::app_folder(system::ask_folder(Path::new(&now))?).into())
}

/// Opens the Spotify developer dashboard, the one page the connect step needs.
#[tauri::command]
async fn open_dashboard() -> Result<(), String> {
    system::open_web(DASHBOARD)
}

#[tauri::command]
async fn install(choices: Choices) -> Result<(), String> {
    if !settings::is_client_id(choices.client_id.trim()) {
        return Err(BAD_ID.into());
    }
    put_in_place(&choices)
}

fn put_in_place(choices: &Choices) -> Result<(), String> {
    let folder = PathBuf::from(choices.folder.trim());
    if !folder.is_absolute() {
        return Err("Choose a folder, such as one on your C: drive.".into());
    }
    let id = choices.client_id.trim();
    if !id.is_empty() && !settings::is_client_id(id) {
        return Err(BAD_ID.into());
    }
    if files::APP.is_empty() || files::REMOVER.is_empty() {
        return Err("This installer has no app inside. Download it again.".into());
    }
    // The app may be in another folder of ours, and the Inno Setup version may be in its own.
    let old = system::installed_in().filter(|o| !files::same_folder(o, &folder));
    let inno = system::inno_in();
    let inno_here = inno
        .as_deref()
        .is_some_and(|i| files::same_folder(i, &folder));
    let exes: Vec<PathBuf> = std::iter::once(folder.join(files::APP_EXE))
        .chain(
            old.iter()
                .chain(inno.iter())
                .map(|f| f.join(files::APP_EXE)),
        )
        .collect();
    system::stop_app(&exes);
    // Its files are in this very folder, so its own uninstaller goes first or it would take ours.
    if inno_here {
        let _ = system::retire_inno();
    }
    if files::can_write(&folder) {
        files::place(&folder, files::APP, files::REMOVER)?;
    } else {
        system::as_administrator(&["--place".into(), folder.clone().into()])?;
    }
    let exe = folder.join(files::APP_EXE);
    if !exe.exists() {
        return Err("The app did not arrive in that folder. Try another folder.".into());
    }
    if !inno_here {
        // A failure here is not fatal: the old version may only be untidy.
        let _ = system::retire_inno();
    }
    files::save_settings((!id.is_empty()).then_some(id))?;
    system::register(&folder, VERSION, files::size(files::APP, files::REMOVER))
        .map_err(|e| format!("The app is installed, but Windows could not list it: {e}"))?;
    if let Some(old) = old {
        // The new one is in place and listed, so a copy that stays behind is only untidy.
        let _ = take_out(&old);
    }
    for (link, wanted) in [
        (system::start_menu_link(), choices.start_menu),
        (system::desktop_link(), choices.desktop),
    ] {
        let Some(link) = link else { continue };
        if wanted {
            system::make_link(&link, &exe).map_err(|e| {
                format!("The app is installed, but a shortcut could not be made: {e}")
            })?;
        } else {
            let _ = std::fs::remove_file(link);
        }
    }
    system::start_with_windows(&exe, choices.with_windows).map_err(|e| {
        format!("The app is installed, but it could not be set to start with Windows: {e}")
    })?;
    Ok(())
}

fn take_out(folder: &Path) -> Result<(), String> {
    if files::can_write(folder) {
        files::clear(folder)
    } else {
        system::as_administrator(&["--clear".into(), folder.into()])
    }
}

#[tauri::command]
async fn uninstall(delete_settings: bool) -> Result<(), String> {
    let folder = folder_after("--from")
        .or_else(system::installed_in)
        .ok_or("Spotify Genre Searcher is not installed any more.")?;
    take_away(&folder, delete_settings)
}

fn take_away(folder: &Path, delete_settings: bool) -> Result<(), String> {
    system::stop_app(&[folder.join(files::APP_EXE)]);
    let has_files = [files::APP_EXE, files::REMOVER_EXE, "_internal"]
        .iter()
        .any(|f| folder.join(f).exists());
    if has_files {
        take_out(folder)?;
    }
    for link in [system::start_menu_link(), system::desktop_link()]
        .into_iter()
        .flatten()
    {
        let _ = std::fs::remove_file(link);
    }
    system::unregister();
    if delete_settings {
        files::delete_settings().map_err(|e| {
            format!("The app is gone, but some of its settings are still there: {e}")
        })?;
    }
    Ok(())
}

/// Closes the window, and opens the app when asked to.
#[tauri::command]
async fn finish(app: AppHandle, open: Option<String>) {
    if let Some(folder) = open {
        let _ = std::process::Command::new(Path::new(&folder).join(files::APP_EXE)).spawn();
    }
    app.exit(0);
}

fn args() -> Vec<OsString> {
    std::env::args_os().skip(1).collect()
}

fn folder_after(name: &str) -> Option<PathBuf> {
    let all = args();
    let at = all.iter().position(|a| a == name)?;
    all.get(at + 1).map(PathBuf::from)
}

/// The value of a `/PREFIX=value` switch, or None when it is not given.
fn switch_value(prefix: &str) -> Option<String> {
    args().iter().find_map(|a| {
        let a = a.to_string_lossy();
        let head = a.get(..prefix.len())?;
        head.eq_ignore_ascii_case(prefix)
            .then(|| a[prefix.len()..].trim().trim_matches('"').to_string())
    })
}

/// Without a window: `/S`, and for an install `/D=folder` and `/ID=clientid` as the last arguments.
/// The Client ID is optional: without one the saved Client ID stays.
fn quiet() -> Option<Result<(), String>> {
    let all = args();
    all.iter().find(|a| a.eq_ignore_ascii_case("/S"))?;
    if UNINSTALLER {
        let folder = folder_after("--from").or_else(system::installed_in)?;
        return Some(take_away(&folder, false));
    }
    let line: Vec<String> = all
        .iter()
        .map(|a| a.to_string_lossy().into_owned())
        .collect();
    let asked = line.join(" ");
    let folder = match asked.split_once("/D=") {
        Some((_, f)) => PathBuf::from(f.trim().trim_matches('"')),
        None => system::installed_in().unwrap_or_else(system::usual_folder),
    };
    let was = installed();
    let options = options_now(was);
    Some(put_in_place(&Choices {
        folder: folder.to_string_lossy().into_owned(),
        start_menu: options.start_menu,
        desktop: options.desktop,
        with_windows: options.with_windows,
        client_id: switch_value("/ID=").unwrap_or_default(),
    }))
}

fn exit_with(done: Result<(), String>) -> ! {
    std::process::exit(match done {
        Ok(()) => 0,
        Err(why) => {
            eprintln!("{why}");
            1
        }
    })
}

fn main() {
    // The administrator's part: one folder, then gone.
    if let Some(folder) = folder_after("--place") {
        exit_with(files::place(&folder, files::APP, files::REMOVER));
    }
    if let Some(folder) = folder_after("--clear") {
        exit_with(files::clear(&folder));
    }
    // A program cannot delete its own file, so the uninstaller goes on from a copy in temp.
    if UNINSTALLER && folder_after("--from").is_none() && system::go_on_from_temp().is_ok() {
        return;
    }
    if let Some(done) = quiet() {
        system::sweep_temp(&work_folder());
        exit_with(done);
    }
    window();
    system::sweep_temp(&work_folder());
}

/// This program's own folder in temp, so nothing stays behind in the person's profile.
fn work_folder() -> PathBuf {
    std::env::temp_dir().join(if UNINSTALLER {
        "spotify-genre-searcher-uninstall"
    } else {
        "spotify-genre-searcher-setup"
    })
}

fn window() {
    let title = if UNINSTALLER {
        format!("Uninstall {NAME}")
    } else {
        format!("Install {NAME}")
    };
    let built = tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![
            facts,
            pick_folder,
            open_dashboard,
            install,
            uninstall,
            finish
        ])
        .setup(move |app| {
            WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title(title)
                .inner_size(820.0, 520.0)
                .resizable(false)
                .maximizable(false)
                .decorations(false)
                .center()
                .data_directory(work_folder().join("window"))
                // Dark from the first moment. The page can take a few seconds the first time.
                .background_color(tauri::window::Color(18, 18, 18, 255))
                .on_page_load(|window, page| {
                    if let tauri::webview::PageLoadEvent::Finished = page.event() {
                        let _ = window.set_focus();
                    }
                })
                .always_on_top(true)
                .build()?;
            // In front of the browser or folder it was started from, then an ordinary window again.
            let handle = app.handle().clone();
            std::thread::spawn(move || {
                std::thread::sleep(std::time::Duration::from_secs(2));
                if let Some(window) = handle.get_webview_window("main") {
                    let _ = window.set_focus();
                    let _ = window.set_always_on_top(false);
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!());
    match built {
        Ok(app) => {
            app.run_return(|app, event| {
                if let tauri::RunEvent::ExitRequested { .. } = event {
                    let _ = app.get_webview_window("main").map(|w| w.hide());
                }
            });
        }
        // No WebView2 on this PC, so there is no window to show and the app would have none too.
        Err(_) if UNINSTALLER => {
            if system::ask(&format!("Uninstall {NAME}? Your settings stay on this PC.")) {
                let done = folder_after("--from")
                    .or_else(system::installed_in)
                    .map_or(Ok(()), |f| take_away(&f, false));
                if let Err(why) = done {
                    system::tell(&why);
                }
            }
        }
        Err(_) => system::tell(
            "This PC is missing Microsoft Edge WebView2, a part of Windows this app needs. \
             Get it from Microsoft, then run this again.",
        ),
    }
}
