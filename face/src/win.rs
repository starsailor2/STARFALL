//! Windows with real per-pixel transparency (layered windows): topmost, never focused, never on the taskbar and
//! left out of every screen capture (so the model never sees Starfall's own star). Mouse input is queued for the
//! app's loop.
use std::cell::{Cell, RefCell};
use std::ptr::null_mut;

use tiny_skia::Pixmap;
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, SIZE, WPARAM};
use windows_sys::Win32::Graphics::Gdi::{
    AC_SRC_ALPHA, AC_SRC_OVER, BITMAPINFO, BITMAPINFOHEADER, BI_RGB, BLENDFUNCTION, CreateCompatibleDC,
    CreateDIBSection, DIB_RGB_COLORS, DeleteDC, DeleteObject, HBITMAP, HDC, HGDIOBJ, SelectObject,
};
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{TME_LEAVE, TRACKMOUSEEVENT, TrackMouseEvent};
use windows_sys::Win32::UI::WindowsAndMessaging::*;

const WM_MOUSELEAVE: u32 = 0x02A3; // not in this windows-sys version

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Which { Button = 1, Star = 2, Note = 3, Card = 4, Glow = 5 }

#[derive(Clone, Copy, Debug)]
pub enum Input {
    Down(Which),
    Up(Which, i32, i32),
    RightUp(Which),
    Move(Which, i32, i32),
    Leave(Which),
}

thread_local! {
    static INPUTS: RefCell<Vec<Input>> = const { RefCell::new(Vec::new()) };
    static HAND: Cell<bool> = const { Cell::new(false) };   // the card's pointer is over a button
}

pub fn take_inputs() -> Vec<Input> {
    INPUTS.with(|q| std::mem::take(&mut *q.borrow_mut()))
}

pub fn set_hand(on: bool) {
    HAND.with(|h| h.set(on));
}

fn which(hwnd: HWND) -> Option<Which> {
    match unsafe { GetWindowLongPtrW(hwnd, GWLP_USERDATA) } {
        1 => Some(Which::Button), 2 => Some(Which::Star), 3 => Some(Which::Note), 4 => Some(Which::Card),
        5 => Some(Which::Glow), _ => None,
    }
}

unsafe extern "system" fn proc(hwnd: HWND, msg: u32, wparam: WPARAM, lparam: LPARAM) -> LRESULT {
    let Some(w) = which(hwnd) else { return unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) } };
    let (x, y) = ((lparam & 0xffff) as i16 as i32, ((lparam >> 16) & 0xffff) as i16 as i32);
    let push = |input| INPUTS.with(|q| q.borrow_mut().push(input));
    match msg {
        WM_LBUTTONDOWN => { push(Input::Down(w)); 0 }
        WM_LBUTTONUP => { push(Input::Up(w, x, y)); 0 }
        WM_RBUTTONUP => { push(Input::RightUp(w)); 0 }
        WM_MOUSEMOVE => {
            let mut track = TRACKMOUSEEVENT {
                cbSize: size_of::<TRACKMOUSEEVENT>() as u32, dwFlags: TME_LEAVE, hwndTrack: hwnd, dwHoverTime: 0,
            };
            unsafe { TrackMouseEvent(&mut track) };
            push(Input::Move(w, x, y));
            0
        }
        WM_MOUSELEAVE => { push(Input::Leave(w)); 0 }
        WM_MOUSEACTIVATE => MA_NOACTIVATE as LRESULT,
        WM_SETCURSOR => {
            let hand = w == Which::Button || (w == Which::Card && HAND.with(|h| h.get()));
            unsafe { SetCursor(LoadCursorW(null_mut(), if hand { IDC_HAND } else { IDC_ARROW })) };
            1
        }
        _ => unsafe { DefWindowProcW(hwnd, msg, wparam, lparam) },
    }
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

fn class() -> *const u16 {
    thread_local! { static NAME: Vec<u16> = wide("StarfallFaceLayer"); static DONE: Cell<bool> = const { Cell::new(false) }; }
    NAME.with(|name| {
        if !DONE.with(|d| d.replace(true)) {
            let wc = WNDCLASSEXW {
                cbSize: size_of::<WNDCLASSEXW>() as u32,
                style: 0,
                lpfnWndProc: Some(proc),
                cbClsExtra: 0,
                cbWndExtra: 0,
                hInstance: unsafe { GetModuleHandleW(null_mut()) },
                hIcon: null_mut(),
                hCursor: unsafe { LoadCursorW(null_mut(), IDC_ARROW) },
                hbrBackground: null_mut(),
                lpszMenuName: null_mut(),
                lpszClassName: name.as_ptr(),
                hIconSm: null_mut(),
            };
            unsafe { RegisterClassExW(&wc) };
        }
        name.as_ptr()
    })
}

pub struct Layer {
    pub hwnd: HWND,
    dc: HDC,
    bitmap: HBITMAP,
    old: HGDIOBJ,
    bits: *mut u8,
    pub w: i32,
    pub h: i32,
    pub x: i32,
    pub y: i32,
    pub alpha: u8,
    pub visible: bool,
}

impl Layer {
    pub fn new(kind: Which, click_through: bool) -> Layer {
        let mut ex = WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST;
        if click_through { ex |= WS_EX_TRANSPARENT; }
        let title = wide("Starfall");
        let hwnd = unsafe {
            CreateWindowExW(ex, class(), title.as_ptr(), WS_POPUP, 0, 0, 1, 1, null_mut(), null_mut(),
                            GetModuleHandleW(null_mut()), null_mut())
        };
        unsafe { SetWindowLongPtrW(hwnd, GWLP_USERDATA, kind as isize) };
        if std::env::var("STARFALL_CAPTURE_OVERLAY").as_deref() != Ok("1") {
            unsafe { SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE) }; // never in Starfall's own screenshots
        }
        Layer { hwnd, dc: null_mut(), bitmap: null_mut(), old: null_mut(), bits: null_mut(), w: 0, h: 0, x: 0, y: 0,
                alpha: 0, visible: false }
    }

    fn free(&mut self) {
        if !self.dc.is_null() {
            unsafe {
                SelectObject(self.dc, self.old);
                DeleteObject(self.bitmap);
                DeleteDC(self.dc);
            }
            self.dc = null_mut();
        }
    }

    /// Copy the picture into the window's bitmap (premultiplied RGBA -> BGRA).
    pub fn set(&mut self, pm: &Pixmap) {
        let (w, h) = (pm.width() as i32, pm.height() as i32);
        if w != self.w || h != self.h || self.dc.is_null() {
            self.free();
            let info = BITMAPINFO {
                bmiHeader: BITMAPINFOHEADER {
                    biSize: size_of::<BITMAPINFOHEADER>() as u32, biWidth: w, biHeight: -h, biPlanes: 1,
                    biBitCount: 32, biCompression: BI_RGB, biSizeImage: 0, biXPelsPerMeter: 0,
                    biYPelsPerMeter: 0, biClrUsed: 0, biClrImportant: 0,
                },
                bmiColors: [unsafe { std::mem::zeroed() }],
            };
            unsafe {
                self.dc = CreateCompatibleDC(null_mut());
                let mut bits = null_mut();
                self.bitmap = CreateDIBSection(self.dc, &info, DIB_RGB_COLORS, &mut bits, null_mut(), 0);
                self.bits = bits as *mut u8;
                self.old = SelectObject(self.dc, self.bitmap);
            }
            self.w = w;
            self.h = h;
        }
        let src = pm.data();
        let dst = unsafe { std::slice::from_raw_parts_mut(self.bits, src.len()) };
        for (d, s) in dst.chunks_exact_mut(4).zip(src.chunks_exact(4)) {
            d[0] = s[2];
            d[1] = s[1];
            d[2] = s[0];
            d[3] = s[3];
        }
    }

    /// Put the window's picture at (x, y) with an overall opacity.
    pub fn place(&mut self, x: i32, y: i32, alpha: u8) {
        if self.dc.is_null() { return; }
        let point = POINT { x, y };
        let size = SIZE { cx: self.w, cy: self.h };
        let source = POINT { x: 0, y: 0 };
        let blend = BLENDFUNCTION {
            BlendOp: AC_SRC_OVER as u8, BlendFlags: 0, SourceConstantAlpha: alpha, AlphaFormat: AC_SRC_ALPHA as u8,
        };
        unsafe { UpdateLayeredWindow(self.hwnd, null_mut(), &point, &size, self.dc, &source, 0, &blend, ULW_ALPHA) };
        (self.x, self.y, self.alpha) = (x, y, alpha);
        if !self.visible {
            unsafe {
                ShowWindow(self.hwnd, SW_SHOWNOACTIVATE);
                SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE);
            }
            self.visible = true;
        }
    }

    pub fn show(&mut self, pm: &Pixmap, x: i32, y: i32, alpha: u8) {
        self.set(pm);
        self.place(x, y, alpha);
    }

    /// Stay above other topmost windows that came up later.
    pub fn raise(&self) {
        if self.visible {
            unsafe { SetWindowPos(self.hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE) };
        }
    }

    pub fn hide(&mut self) {
        if self.visible {
            unsafe { ShowWindow(self.hwnd, SW_HIDE) };
            self.visible = false;
        }
    }
}

impl Drop for Layer {
    fn drop(&mut self) {
        self.free();
        unsafe { DestroyWindow(self.hwnd) };
    }
}
