//! The link to Starfall's brain (desktop/starfall.py --face): newline-delimited JSON both ways.
//! The brain says what to show ({"t": "state", ...}); the face tells it what you did ({"type": "toggle"}, ...).
use std::io::{BufRead, BufReader, Write};
use std::os::windows::process::CommandExt;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::sync::mpsc::{Receiver, Sender, channel};

use serde_json::{Value, json};
use windows_sys::Win32::System::Threading::GetCurrentThreadId;
use windows_sys::Win32::UI::WindowsAndMessaging::{PostThreadMessageW, WM_APP};

pub const WAKE: u32 = WM_APP + 1; // posted to the UI thread when a message arrives
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub struct Link {
    writer: Mutex<Box<dyn Write + Send>>,
    pub rx: Receiver<Value>,
    pub child: Option<Child>,
}

fn reader(input: impl std::io::Read + Send + 'static, tx: Sender<Value>, ui_thread: u32) {
    std::thread::spawn(move || {
        let mut input = BufReader::new(input);
        let mut bytes = Vec::new();
        loop {
            bytes.clear();
            match input.read_until(b'\n', &mut bytes) {
                Ok(0) | Err(_) => break,
                Ok(_) => {}
            }
            let line = String::from_utf8_lossy(&bytes); // one bad byte must not end the link
            if let Ok(value) = serde_json::from_str::<Value>(line.trim()) {
                if tx.send(value).is_err() { return; }
                unsafe { PostThreadMessageW(ui_thread, WAKE, 0, 0) };
            }
        }
        let _ = tx.send(json!({"t": "brain_exit"}));
        unsafe { PostThreadMessageW(ui_thread, WAKE, 0, 0) };
    });
}

impl Link {
    /// Start the brain: Starfall's Python app in face mode.
    pub fn spawn(root: &Path) -> std::io::Result<Link> {
        let python = std::env::var("STARFALL_PYTHON")
            .map(Into::into)
            .unwrap_or_else(|_| root.join(".venv").join("Scripts").join("python.exe"));
        let mut child = Command::new(python)
            .args(["-B", &root.join("desktop").join("starfall.py").to_string_lossy(), "--face"])
            .current_dir(root)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW)
            .spawn()?;
        let (tx, rx) = channel();
        reader(child.stdout.take().unwrap(), tx, unsafe { GetCurrentThreadId() });
        let writer: Box<dyn Write + Send> = Box::new(child.stdin.take().unwrap());
        Ok(Link { writer: Mutex::new(writer), rx, child: Some(child) })
    }

    /// Talk over this process's own stdin / stdout (for tests that play the brain).
    pub fn pipe() -> Link {
        let (tx, rx) = channel();
        reader(std::io::stdin(), tx, unsafe { GetCurrentThreadId() });
        Link { writer: Mutex::new(Box::new(std::io::stdout())), rx, child: None }
    }

    pub fn send(&self, message: Value) {
        if let Ok(mut w) = self.writer.lock() {
            let _ = writeln!(w, "{message}");
            let _ = w.flush();
        }
    }

    pub fn brain_pid(&self) -> Option<u32> {
        self.child.as_ref().map(|c| c.id())
    }
}
