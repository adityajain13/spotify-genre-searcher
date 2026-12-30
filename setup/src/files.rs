//! The app's own files in its folder. The app comes as a zip of its folder: the exe and _internal
//! at the top. It is unpacked beside the old files and then takes their place. Nothing else in
//! the folder is ever touched, so a person can pick a folder that has other things in it.

use crate::settings;
use std::fs::{self, File};
use std::io::{self, Cursor};
use std::path::{Path, PathBuf};
use std::time::Duration;
use zip::ZipArchive;

pub static APP: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/app.zip"));
pub static REMOVER: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/uninstall.exe"));
pub const APP_EXE: &str = "Spotify Genre Searcher.exe";
pub const REMOVER_EXE: &str = "uninstall.exe";
const INTERNAL: &str = "_internal";
const STAGING: &str = "_new";
const ASIDE: &str = "_old";
/// The folder under %LOCALAPPDATA% that the app and this installer share.
const DATA_NAME: &str = "SpotifyGenreSearcher";

/// The uncompressed size of the app plus the uninstaller, in bytes, for Windows' list.
pub fn size(app: &[u8], remover: &[u8]) -> u64 {
    let unpacked: u64 = match ZipArchive::new(Cursor::new(app)) {
        Ok(mut zip) => (0..zip.len())
            .filter_map(|i| zip.by_index(i).ok().map(|f| f.size()))
            .sum(),
        Err(_) => 0,
    };
    unpacked + remover.len() as u64
}

/// Tries it, because Windows' own rules are too many to work out: a folder that does not exist
/// yet is tried at the nearest one above it that does.
pub fn can_write(folder: &Path) -> bool {
    let Some(near) = folder.ancestors().find(|p| p.is_dir()) else {
        return false;
    };
    let probe = near.join(format!(".spotify-genre-searcher-{}", std::process::id()));
    match fs::create_dir(&probe) {
        Ok(()) => {
            let _ = fs::remove_dir(&probe);
            // Files can have another owner than their folder.
            let app = folder.join(APP_EXE);
            !app.exists() || fs::OpenOptions::new().append(true).open(app).is_ok()
        }
        Err(_) => false,
    }
}

pub fn app_folder(picked: PathBuf) -> PathBuf {
    let own = picked
        .file_name()
        .is_some_and(|n| n.to_string_lossy().eq_ignore_ascii_case(super::NAME));
    if own || picked.join(APP_EXE).exists() {
        picked
    } else {
        picked.join(super::NAME)
    }
}

pub fn same_folder(a: &Path, b: &Path) -> bool {
    let plain = |p: &Path| fs::canonicalize(p).unwrap_or_else(|_| p.to_path_buf());
    let (a, b) = (plain(a), plain(b));
    a.to_string_lossy()
        .trim_end_matches(['\\', '/'])
        .eq_ignore_ascii_case(b.to_string_lossy().trim_end_matches(['\\', '/']))
}

/// A closed program's file can stay locked for a moment, by Windows or by a virus scanner.
fn patiently(mut job: impl FnMut() -> io::Result<()>) -> io::Result<()> {
    let mut left = 25;
    loop {
        match job() {
            Err(e) if left > 0 && e.kind() != io::ErrorKind::NotFound => {
                left -= 1;
                std::thread::sleep(Duration::from_millis(200));
            }
            other => return other,
        }
    }
}

/// Waits until a file can be written again, which it cannot while a program runs it.
#[cfg_attr(not(windows), allow(dead_code))]
pub fn wait_free(file: &Path) -> io::Result<()> {
    patiently(|| match fs::OpenOptions::new().append(true).open(file) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(e),
        Ok(_) => Ok(()),
    })
}

fn damaged(_: impl std::fmt::Display) -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "the app inside this installer is damaged. Download it again.",
    )
}

/// Unpacks the app's zip into a folder. Names that would leave that folder are refused.
fn unpack(app: &[u8], into: &Path) -> io::Result<()> {
    let mut zip = ZipArchive::new(Cursor::new(app)).map_err(damaged)?;
    for i in 0..zip.len() {
        let mut item = zip.by_index(i).map_err(damaged)?;
        let Some(rel) = item.enclosed_name() else {
            return Err(damaged("a file name leaves the folder"));
        };
        let out = into.join(rel);
        if item.is_dir() {
            fs::create_dir_all(&out)?;
            continue;
        }
        if let Some(parent) = out.parent() {
            fs::create_dir_all(parent)?;
        }
        io::copy(&mut item, &mut File::create(&out)?)?;
    }
    Ok(())
}

fn swap_in(folder: &Path, app: &[u8], remover: &[u8]) -> io::Result<()> {
    let staging = folder.join(STAGING);
    unpack(app, &staging)?;
    if !staging.join(APP_EXE).is_file() || !staging.join(INTERNAL).is_dir() {
        return Err(damaged("the exe or _internal is missing"));
    }
    // The old copy steps aside until the new one is in place, and comes back when that fails.
    let (live, aside) = (folder.join(INTERNAL), folder.join(ASIDE));
    remove_folder(&aside)?;
    if live.exists() {
        patiently(|| fs::rename(&live, &aside))?;
    }
    let swapped = patiently(|| fs::rename(staging.join(INTERNAL), &live))
        .and_then(|()| patiently(|| fs::rename(staging.join(APP_EXE), folder.join(APP_EXE))));
    if let Err(e) = swapped {
        if aside.exists() {
            let _ = remove_folder(&live);
            let _ = fs::rename(&aside, &live);
        }
        return Err(e);
    }
    // The new version is in place, so an old folder that stays behind is only untidy.
    let _ = remove_folder(&aside);
    // The uninstaller is written beside the old one and then renamed over it.
    let new = folder.join(format!("{REMOVER_EXE}.new"));
    fs::write(&new, remover)?;
    let moved = patiently(|| fs::rename(&new, folder.join(REMOVER_EXE)));
    if moved.is_err() {
        let _ = fs::remove_file(&new);
    }
    moved
}

/// Puts the app's two files in the folder, and the uninstaller beside them. Everything is
/// unpacked into a staging folder first, so a full disk or a failed copy leaves the old files.
pub fn place(folder: &Path, app: &[u8], remover: &[u8]) -> Result<(), String> {
    if app.is_empty() || remover.is_empty() {
        return Err("This installer has no app inside. Download it again.".into());
    }
    let staging = folder.join(STAGING);
    let outcome = fs::create_dir_all(folder)
        .and_then(|()| {
            let _ = fs::remove_dir_all(&staging);
            fs::create_dir(&staging)
        })
        .and_then(|()| swap_in(folder, app, remover));
    // Whatever happened, the staging folder is not left behind.
    let _ = fs::remove_dir_all(&staging);
    outcome.map_err(|e| format!("The app could not be put in that folder: {e}"))
}

/// Takes the app's own files out of a folder, and the folder too when nothing else is in it.
pub fn clear(folder: &Path) -> Result<(), String> {
    let stale = format!("{REMOVER_EXE}.new");
    for name in [APP_EXE, REMOVER_EXE, stale.as_str()] {
        remove_file_if_there(&folder.join(name))
            .map_err(|e| format!("{name} could not be removed: {e}"))?;
    }
    for dir in [INTERNAL, STAGING, ASIDE] {
        remove_folder(&folder.join(dir)).map_err(|e| format!("{dir} could not be removed: {e}"))?;
    }
    // Only when it is empty now: this never deletes what is not ours.
    let _ = fs::remove_dir(folder);
    Ok(())
}

fn remove_folder(dir: &Path) -> io::Result<()> {
    patiently(|| match fs::remove_dir_all(dir) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        other => other,
    })
}

fn remove_file_if_there(file: &Path) -> io::Result<()> {
    patiently(|| match fs::remove_file(file) {
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        other => other,
    })
}

/// %LOCALAPPDATA%\SpotifyGenreSearcher: the settings, the sign-in token, the log and the window's data.
pub fn data_folder() -> Option<PathBuf> {
    std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .filter(|p| p.is_absolute())
        .map(|p| p.join(DATA_NAME))
}

pub fn read_settings() -> String {
    data_folder()
        .and_then(|d| fs::read_to_string(d.join("settings.ini")).ok())
        .unwrap_or_default()
}

/// Writes the Client ID (or keeps the one there) and fills in the keys the app needs. A new
/// Client ID means the sign-in token of the old one is deleted.
pub fn save_settings(client_id: Option<&str>) -> Result<(), String> {
    let dir = data_folder().ok_or("Windows did not say where the app data goes.")?;
    fs::create_dir_all(&dir).map_err(|e| format!("The settings folder could not be made: {e}"))?;
    let path = dir.join("settings.ini");
    let before = match fs::read_to_string(&path) {
        Ok(text) => text,
        Err(e) if e.kind() == io::ErrorKind::NotFound => String::new(),
        Err(e) => return Err(format!("The settings could not be read: {e}")),
    };
    if let Some(id) = client_id {
        let old = settings::client_id_in(&before).map(|o| o.to_ascii_lowercase());
        let new = id.to_ascii_lowercase();
        if old.as_deref() != Some(new.as_str()) {
            let _ = fs::remove_file(dir.join("token.json"));
        }
    }
    let text = settings::with_client_id(&before, client_id);
    let tmp = dir.join("settings.ini.new");
    fs::write(&tmp, text).map_err(|e| format!("The settings could not be saved: {e}"))?;
    fs::rename(&tmp, &path).map_err(|e| {
        let _ = fs::remove_file(&tmp);
        format!("The settings could not be saved: {e}")
    })
}

/// The settings folder and nothing else: the Client ID, the sign-in token and the log.
pub fn delete_settings() -> io::Result<()> {
    let Some(folder) = data_folder() else {
        return Ok(());
    };
    let mut left = 25;
    while folder.exists() {
        match fs::remove_dir_all(&folder) {
            Err(e) if left == 0 => return Err(e),
            Err(_) => std::thread::sleep(Duration::from_millis(200)),
            Ok(()) => break,
        }
        left -= 1;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    fn scratch(name: &str) -> PathBuf {
        let dir =
            std::env::temp_dir().join(format!("sgs-setup-test-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// A small zip shaped like the app's: the exe and _internal at the top.
    fn app_zip(exe: &[u8], internal: &str) -> Vec<u8> {
        let mut buf = Cursor::new(Vec::new());
        {
            let mut zip = zip::ZipWriter::new(&mut buf);
            let options = zip::write::SimpleFileOptions::default();
            zip.start_file(APP_EXE, options).unwrap();
            zip.write_all(exe).unwrap();
            zip.add_directory("_internal/", options).unwrap();
            zip.start_file("_internal/base_library.zip", options)
                .unwrap();
            zip.write_all(internal.as_bytes()).unwrap();
            zip.finish().unwrap();
        }
        buf.into_inner()
    }

    #[test]
    fn placing_puts_the_app_in_the_folder_and_keeps_other_files() {
        let dir = scratch("place");
        let folder = dir.join("Apps").join("Spotify Genre Searcher");
        fs::create_dir_all(folder.join("_internal")).unwrap();
        fs::write(folder.join(APP_EXE), b"old exe").unwrap();
        fs::write(folder.join("_internal").join("old.txt"), b"old").unwrap();
        fs::write(folder.join("not ours.txt"), b"stays").unwrap();

        let zip = app_zip(b"new exe", "new library");
        place(&folder, &zip, b"new uninstaller").unwrap();

        assert_eq!(fs::read(folder.join(APP_EXE)).unwrap(), b"new exe");
        assert_eq!(
            fs::read(folder.join(REMOVER_EXE)).unwrap(),
            b"new uninstaller"
        );
        assert_eq!(
            fs::read(folder.join("_internal").join("base_library.zip")).unwrap(),
            b"new library"
        );
        assert!(
            !folder.join("_internal").join("old.txt").exists(),
            "the old _internal goes"
        );
        assert_eq!(fs::read(folder.join("not ours.txt")).unwrap(), b"stays");
        assert!(
            !folder.join(STAGING).exists(),
            "the staging folder is removed"
        );
        assert!(!folder.join(format!("{REMOVER_EXE}.new")).exists());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_damaged_archive_leaves_the_folder_as_it_was() {
        let dir = scratch("damaged");
        let folder = dir.join("Games");
        fs::create_dir_all(&folder).unwrap();
        fs::write(folder.join(APP_EXE), b"old exe").unwrap();

        let err = place(&folder, b"not a zip at all", b"uninstaller").unwrap_err();
        assert!(err.contains("damaged"), "{err}");
        assert_eq!(fs::read(folder.join(APP_EXE)).unwrap(), b"old exe");
        assert!(!folder.join(STAGING).exists());
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn size_counts_the_unpacked_app_and_the_uninstaller() {
        let zip = app_zip(&[0u8; 1000], "twelve bytes");
        assert_eq!(size(&zip, &[0u8; 50]), 1000 + 12 + 50);
    }

    #[test]
    fn clearing_leaves_other_things_alone() {
        let dir = scratch("clear");
        let folder = dir.join("Games");
        fs::create_dir_all(folder.join(INTERNAL)).unwrap();
        fs::create_dir_all(folder.join(STAGING)).unwrap();
        for f in [APP_EXE, REMOVER_EXE, "saves.txt"] {
            fs::write(folder.join(f), b"x").unwrap();
        }
        fs::write(folder.join(INTERNAL).join("lib.pyd"), b"x").unwrap();
        assert!(can_write(&folder));
        clear(&folder).unwrap();
        assert!(folder.join("saves.txt").exists());
        assert!(!folder.join(APP_EXE).exists());
        assert!(!folder.join(REMOVER_EXE).exists());
        assert!(!folder.join(INTERNAL).exists());
        assert!(!folder.join(STAGING).exists());
        fs::remove_file(folder.join("saves.txt")).unwrap();
        clear(&folder).unwrap();
        assert!(!folder.exists(), "an empty folder goes");
        fs::remove_dir_all(dir).unwrap();
    }

    #[test]
    fn a_picked_parent_gets_the_apps_name() {
        assert_eq!(
            app_folder("/x/Apps".into()),
            Path::new("/x/Apps/Spotify Genre Searcher")
        );
        assert_eq!(
            app_folder("/x/spotify genre searcher".into()),
            Path::new("/x/spotify genre searcher")
        );
        assert!(same_folder(Path::new("/x/Apps/"), Path::new("/X/apps")));
    }

    #[test]
    fn a_failed_swap_brings_the_old_version_back() {
        let folder = std::env::temp_dir().join(format!("sgs-swap-{}", std::process::id()));
        let _ = fs::remove_dir_all(&folder);
        // A folder with something in it sits where the exe goes, so the last rename cannot work.
        fs::create_dir_all(folder.join(APP_EXE).join("x")).unwrap();
        fs::create_dir_all(folder.join(INTERNAL)).unwrap();
        fs::write(folder.join(INTERNAL).join("old.txt"), b"old").unwrap();
        let mut zip = zip::ZipWriter::new(Cursor::new(Vec::new()));
        let plain = zip::write::SimpleFileOptions::default();
        for name in [APP_EXE, "_internal/new.txt"] {
            zip.start_file(name, plain).unwrap();
            io::Write::write_all(&mut zip, b"new").unwrap();
        }
        let app = zip.finish().unwrap().into_inner();
        assert!(place(&folder, &app, b"remover").is_err());
        assert!(folder.join(INTERNAL).join("old.txt").exists());
        assert!(!folder.join(ASIDE).exists() && !folder.join(STAGING).exists());
        fs::remove_dir_all(folder).unwrap();
    }
}
