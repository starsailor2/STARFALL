//! Starfall's face: the star, its states, the notes, the approval card and the glow round the screen, drawn
//! natively and animated at the screen's refresh rate. It starts Starfall's brain (desktop/starfall.py --face)
//! and talks to it in JSON lines, so the star is on screen at once while the brain loads.
//!
//!     starfall-face.exe              normal use (Starfall.cmd starts it)
//!     starfall-face.exe --pipe       the brain is whoever is on stdin / stdout (tests)
//!     starfall-face.exe --render D   draw every piece of artwork to PNG files in folder D
#![windows_subsystem = "windows"]

mod app;
mod art;
mod brain;
mod geom;
mod ink;
mod md;
mod pilot;
mod render;
mod text;
mod win;

use std::path::PathBuf;

use windows_sys::Win32::Foundation::{ERROR_ALREADY_EXISTS, GetLastError};
use windows_sys::Win32::System::Threading::CreateMutexW;
use windows_sys::Win32::UI::HiDpi::{
    DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, DPI_AWARENESS_CONTEXT_SYSTEM_AWARE, GetDpiForSystem,
    SetProcessDpiAwarenessContext,
};
use windows_sys::Win32::UI::WindowsAndMessaging::{MB_ICONINFORMATION, MessageBoxW};

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

/// The Starfall folder: STARFALL_ROOT, else the folder above this exe's (it lives in desktop\).
fn root() -> PathBuf {
    if let Ok(root) = std::env::var("STARFALL_ROOT") {
        return root.into();
    }
    let exe = std::env::current_exe().unwrap_or_default();
    let dir = exe.parent().map(PathBuf::from).unwrap_or_default();
    if dir.file_name().is_some_and(|n| n.eq_ignore_ascii_case("desktop")) {
        dir.parent().map(PathBuf::from).unwrap_or(dir)
    } else {
        dir
    }
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if let Some(i) = args.iter().position(|a| a == "--render") {
        let folder = args.get(i + 1).map(String::as_str).unwrap_or("face-render");
        render::run(std::path::Path::new(folder)).expect("render");
        return;
    }
    // Physical pixels on every monitor, like the engine that moves the pointer and reports targets
    // (freefall/_win32.py asks for per-monitor v2 too), so a target's coordinates land where they should.
    if unsafe { SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2) } == 0 {
        unsafe { SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_SYSTEM_AWARE) };
    }
    let dpi = unsafe { GetDpiForSystem() }.max(96);
    let link = if args.iter().any(|a| a == "--pipe") {
        brain::Link::pipe()
    } else {
        let root = root();
        let name = wide("Local\\StarfallFace");
        unsafe { CreateMutexW(std::ptr::null(), 0, name.as_ptr()) }; // held while running
        if unsafe { GetLastError() } == ERROR_ALREADY_EXISTS {
            // already running: that counts as a click on its star
            let _ = std::fs::write(root.join("state").join("starfall-open.request"), format!("{:?}", std::time::SystemTime::now()));
            return;
        }
        match brain::Link::spawn(&root) {
            Ok(link) => link,
            Err(err) => {
                let text = wide(&format!("Starfall is not set up yet ({err}).\n\nRun:  powershell -ExecutionPolicy Bypass -File setup.ps1"));
                unsafe { MessageBoxW(std::ptr::null_mut(), text.as_ptr(), wide("Starfall").as_ptr(), MB_ICONINFORMATION) };
                return;
            }
        }
    };
    app::App::new(link, dpi).run();
}
