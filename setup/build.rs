//! One program, built twice. First alone: that is the uninstaller. Then with the app's zip and the
//! uninstaller inside: that is the installer. Both show the same window.
use std::path::{Path, PathBuf};

fn main() {
    let out = PathBuf::from(std::env::var("OUT_DIR").expect("cargo sets OUT_DIR"));
    let app = bring("SETUP_APP", &out.join("app.zip"));
    let remover = bring("SETUP_UNINSTALLER", &out.join("uninstall.exe"));
    println!("cargo:rustc-check-cfg=cfg(uninstaller)");
    if !app && !remover {
        println!("cargo:rustc-cfg=uninstaller");
    }
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&[
            "facts",
            "pick_folder",
            "open_dashboard",
            "install",
            "uninstall",
            "finish",
        ]),
    ))
    .expect("the build script runs");
}

/// Copies the file an environment variable names to where the code includes it from.
fn bring(name: &str, dest: &Path) -> bool {
    println!("cargo:rerun-if-env-changed={name}");
    match std::env::var(name) {
        Ok(path) => {
            println!("cargo:rerun-if-changed={path}");
            std::fs::copy(path, dest).expect("the file is there");
            true
        }
        Err(_) => {
            std::fs::write(dest, b"").expect("OUT_DIR can be written");
            false
        }
    }
}
