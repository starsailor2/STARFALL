//! The face's state and its loop: what the brain asks to show, what you do with the mouse and keys, and one
//! frame per screen refresh (60 fps) while anything moves. Behaviour mirrors desktop/hud.py and glow.py.
use std::ptr::null_mut;
use std::time::{Duration, Instant};

use serde_json::{Value, json};
use tiny_skia::Pixmap;
use windows_sys::Win32::Foundation::POINT;
use windows_sys::Win32::Graphics::Dwm::DwmFlush;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::{
    GetAsyncKeyState, MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, MOD_SHIFT, RegisterHotKey, ReleaseCapture, SetCapture,
    UnregisterHotKey, VK_ESCAPE, VK_SPACE,
};
use windows_sys::Win32::UI::WindowsAndMessaging::*;

use crate::art::{self, Button, Side, State};
use crate::brain::{Link, WAKE};
use crate::pilot::Pilot;
use crate::text::Fonts;
use crate::win::{self, Input, Layer, Which};

const PHASE_S: f32 = 0.84; // one breath / one turn of the star
const BLOOM: [(f32, f32); 4] = [(0.0, 0.0), (0.30, 255.0), (0.55, 255.0), (1.15, 105.0)];
const STEADY: f32 = 105.0;
const EDGE: u32 = 90;

struct Ask {
    id: i64,
    deadline: Instant,
    card: art::Card,
}

struct Press {
    cursor: (i32, i32),
    from: (i32, i32),
    moved: bool,
}

pub struct App {
    link: Link,
    fonts: Fonts,
    dpi: u32,
    sw: i32,
    sh: i32,
    started: Instant,
    quit: bool,
    // the button
    button: Layer,
    button_xy: (i32, i32),
    button_state: Button,
    standby: bool,
    hover: bool,
    press: Option<Press>,
    last_toggle: Instant,
    // the floating star
    star: Layer,
    open: bool,
    state: State,
    step: Option<String>,
    voice: f32,
    voice_target: f32,
    pos: (f32, f32),
    goal: (f32, f32),
    home: (f32, f32),
    motion: Option<((f32, f32), Instant, f32)>,
    busy: bool,
    work_until: Option<Instant>,
    pill: Option<(String, State, Pixmap)>,
    // the note
    note: Layer,
    note_text: String,
    note_until: Instant,
    note_hold: bool,
    // the approval card
    card: Layer,
    ask: Option<Ask>,
    // the pilot layer: trail, aim and chip, ripple, drawings, answer cards
    pilot: Pilot,
    // the glow round the screen
    edges: Vec<(Layer, Side)>,
    glow: f32,
    glow_anim: Option<(Vec<(f32, f32)>, Instant)>,
    // keys
    esc_down: bool,
    last_esc: Option<Instant>,
    // frames per second, for the status reply
    frames: u32,
    fps: u32,
    fps_at: Instant,
    raised_at: Instant,
}

fn ease(k: f32) -> f32 {
    let k = k.clamp(0.0, 1.0);
    k * k * (3.0 - 2.0 * k)
}

fn screen() -> (i32, i32) {
    unsafe { (GetSystemMetrics(SM_CXSCREEN), GetSystemMetrics(SM_CYSCREEN)) }
}

fn cursor() -> (i32, i32) {
    let mut p = POINT { x: 0, y: 0 };
    unsafe { GetCursorPos(&mut p) };
    (p.x, p.y)
}

/// Where a panel goes beside the star: to its left if there is room, else to its right; kept on screen.
fn beside_star(pos: (f32, f32), sw: i32, sh: i32, w: i32, h: i32) -> (i32, i32) {
    let (x, y) = (pos.0 as i32, pos.1 as i32);
    let clear = 34; // the label under the star is wider than the star
    let left = x - w - 6 - clear;
    let px = if left >= 8 { left } else { x + art::STAR_BOX + 6 + clear };
    let py = (y + 4).min(sh - h - 56).max(8);
    (px.clamp(8, (sw - w - 8).max(8)), py)
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain(std::iter::once(0)).collect()
}

impl App {
    pub fn new(link: Link, dpi: u32) -> App {
        let (sw, sh) = screen();
        let now = Instant::now();
        let home = ((sw - art::STAR_BOX - 70) as f32, (sh as f32 * 0.16).round());
        let mut app = App {
            link, fonts: Fonts::load(), dpi, sw, sh, started: now, quit: false,
            button: Layer::new(Which::Button, false),
            button_xy: (sw - art::BUTTON as i32 - 22, sh - art::BUTTON as i32 - 66),
            button_state: Button::Idle, standby: false, hover: false, press: None, last_toggle: now - Duration::from_secs(1),
            star: Layer::new(Which::Star, true), open: false, state: State::Idle, step: None, voice: 0.0,
            voice_target: 0.0, pos: home, goal: home, home, motion: None, busy: false, work_until: None, pill: None,
            note: Layer::new(Which::Note, true), note_text: String::new(), note_until: now, note_hold: false,
            card: Layer::new(Which::Card, false), ask: None, pilot: Pilot::new(),
            edges: Vec::new(), glow: 0.0, glow_anim: None,
            esc_down: false, last_esc: None, frames: 0, fps: 0, fps_at: now, raised_at: now,
        };
        app.draw_button();
        app
    }

    fn send(&self, message: Value) {
        self.link.send(message);
    }

    // ---- the button --------------------------------------------------------------------------
    fn draw_button(&mut self) {
        let pm = art::button(self.button_state, self.hover);
        self.button.show(&pm, self.button_xy.0, self.button_xy.1, 255);
    }

    fn toggle(&mut self) {
        if self.last_toggle.elapsed() < Duration::from_millis(400) { return; } // one click, one toggle
        self.last_toggle = Instant::now();
        self.send(json!({"type": "toggle"}));
    }

    fn menu(&mut self) {
        unsafe {
            let menu = CreatePopupMenu();
            let start = wide(if self.open { "Stop" } else { "Start" });
            let (memory, settings, quit) = (wide("Memory"), wide("Settings"), wide("Quit Starfall"));
            AppendMenuW(menu, MF_STRING, 1, start.as_ptr());
            let mic = wide(if self.standby { "Pause idle listening" } else { "Enable idle listening" });
            AppendMenuW(menu, MF_STRING, 5, mic.as_ptr());
            AppendMenuW(menu, MF_STRING, 4, memory.as_ptr());
            AppendMenuW(menu, MF_STRING, 2, settings.as_ptr());
            AppendMenuW(menu, MF_SEPARATOR, 0, null_mut());
            AppendMenuW(menu, MF_STRING, 3, quit.as_ptr());
            let (x, y) = cursor();
            SetForegroundWindow(self.button.hwnd); // so the menu closes when you click elsewhere
            let chosen = TrackPopupMenu(menu, TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON, x, y, 0,
                                        self.button.hwnd, null_mut());
            PostMessageW(self.button.hwnd, WM_NULL, 0, 0);
            DestroyMenu(menu);
            match chosen {
                1 => self.toggle(),
                5 => self.send(json!({"type": "face_menu", "item": "standby"})),
                2 | 4 => {
                    // the settings window is the brain's: let it come to the front
                    AllowSetForegroundWindow(self.link.brain_pid().unwrap_or(ASFW_ANY));
                    let item = if chosen == 4 { "memory" } else { "settings" };
                    self.send(json!({"type": "face_menu", "item": item}));
                }
                3 => self.send(json!({"type": "face_menu", "item": "quit"})),
                _ => {}
            }
        }
    }

    // ---- the floating star -------------------------------------------------------------------
    fn glide(&mut self, x: f32, y: f32, seconds: f32) {
        if (x, y) == self.goal && self.motion.is_none() { return; }
        self.motion = Some((self.pos, Instant::now(), seconds));
        self.goal = (x, y);
    }

    /// Rest beside where Starfall is about to act, never on it.
    fn move_near(&mut self, x: f32, y: f32) {
        let (s, m) = (art::STAR_BOX as f32, 70.0);
        for (dx, dy) in [(m, -m - s), (-m - s, -m - s), (m, m), (-m - s, m)] {
            let (gx, gy) = (x + dx, y + dy);
            if gx >= 8.0 && gx <= (self.sw as f32 - s - 8.0) && gy >= 8.0 && gy <= (self.sh as f32 - s - 60.0) {
                self.glide(gx, gy, 0.35);
                return;
            }
        }
        self.glide(self.home.0, self.home.1, 0.35);
    }

    fn beside(&self, w: i32, h: i32) -> (i32, i32) {
        beside_star(self.pos, self.sw, self.sh, w, h)
    }

    fn label(&mut self) -> &Pixmap {
        let text = self.state.label().to_string();
        let stale = !matches!(&self.pill, Some((t, s, _)) if *t == text && *s == self.state);
        if stale {
            let pm = art::label_pill(&mut self.fonts, &text, self.state.colour());
            self.pill = Some((text, self.state, pm));
        }
        &self.pill.as_ref().unwrap().2
    }

    // ---- the glow round the screen -----------------------------------------------------------
    fn glow_to(&mut self, keyframes: Vec<(f32, f32)>) {
        if self.edges.is_empty() {
            let (w, h, t) = (self.sw as u32, self.sh as u32, EDGE);
            for side in [Side::Top, Side::Bottom, Side::Left, Side::Right] {
                let mut layer = Layer::new(Which::Glow, true);
                layer.set(&art::edge(if matches!(side, Side::Top | Side::Bottom) { w } else { h }, t, side));
                self.edges.push((layer, side));
            }
        }
        self.glow_anim = Some((keyframes, Instant::now()));
    }

    fn glow_tick(&mut self, now: Instant) -> bool {
        let Some((keys, started)) = &self.glow_anim else { return false };
        let t = now.duration_since(*started).as_secs_f32();
        let mut alpha = keys.last().unwrap().1;
        for pair in keys.windows(2) {
            let ((t0, a0), (t1, a1)) = (pair[0], pair[1]);
            if t >= t0 && t < t1 {
                alpha = a0 + (a1 - a0) * ease((t - t0) / (t1 - t0));
                break;
            }
        }
        let done = t >= keys.last().unwrap().0;
        self.glow = alpha;
        let (sw, sh) = (self.sw, self.sh);
        for (layer, side) in self.edges.iter_mut() {
            if alpha < 1.0 {
                layer.hide();
                continue;
            }
            let (x, y) = match side {
                Side::Top | Side::Left => (0, 0),
                Side::Bottom => (0, sh - EDGE as i32),
                Side::Right => (sw - EDGE as i32, 0),
            };
            layer.place(x, y, alpha as u8);
        }
        if done { self.glow_anim = None; }
        !done
    }

    // ---- the approval card -------------------------------------------------------------------
    fn answer(&mut self, value: bool) {
        if let Some(ask) = self.ask.take() {
            self.card.hide();
            win::set_hand(false);
            self.send(json!({"type": "face_answer", "id": ask.id, "value": value}));
        }
    }

    fn on_chip(&self, x: i32, y: i32) -> Option<bool> {
        let ask = self.ask.as_ref()?;
        let inside = |(rx, ry, rw, rh): (f32, f32, f32, f32)| {
            (x as f32) >= rx && (x as f32) <= rx + rw && (y as f32) >= ry && (y as f32) <= ry + rh
        };
        if inside(ask.card.allow) { Some(true) } else if inside(ask.card.cancel) { Some(false) } else { None }
    }

    // ---- input from you ----------------------------------------------------------------------
    fn input(&mut self, input: Input) {
        match input {
            Input::Down(Which::Button) => {
                self.press = Some(Press { cursor: cursor(), from: self.button_xy, moved: false });
                unsafe { SetCapture(self.button.hwnd) };
            }
            Input::Move(Which::Button, _, _) => {
                if let Some(press) = &mut self.press {
                    let (cx, cy) = cursor();
                    let (dx, dy) = (cx - press.cursor.0, cy - press.cursor.1);
                    if dx.abs().max(dy.abs()) > 4 { press.moved = true; }
                    if press.moved {
                        self.button_xy = ((press.from.0 + dx).clamp(0, self.sw - art::BUTTON as i32),
                                          (press.from.1 + dy).clamp(0, self.sh - art::BUTTON as i32));
                        self.draw_button();
                    }
                } else if !self.hover {
                    self.hover = true;
                    self.draw_button();
                }
            }
            Input::Up(Which::Button, _, _) => {
                unsafe { ReleaseCapture() };
                if let Some(press) = self.press.take() {
                    if !press.moved { self.toggle(); }
                }
            }
            Input::Leave(Which::Button) => {
                if self.hover && self.press.is_none() {
                    self.hover = false;
                    self.draw_button();
                }
            }
            Input::RightUp(Which::Button) => self.menu(),
            Input::Move(Which::Card, x, y) => win::set_hand(self.on_chip(x, y).is_some()),
            Input::Leave(Which::Card) => win::set_hand(false),
            Input::Up(Which::Card, x, y) => {
                if let Some(value) = self.on_chip(x, y) { self.answer(value); }
            }
            _ => {}
        }
    }

    fn keys(&mut self) {
        // Esc twice within a second stops everything
        let down = unsafe { GetAsyncKeyState(VK_ESCAPE as i32) } as u16 & 0x8000 != 0;
        if down && !self.esc_down {
            let now = Instant::now();
            if self.last_esc.is_some_and(|t| now.duration_since(t) < Duration::from_secs(1)) {
                self.send(json!({"type": "emergency_stop"}));
            }
            self.last_esc = Some(now);
        }
        self.esc_down = down;
    }

    // ---- what the brain asks -----------------------------------------------------------------
    fn message(&mut self, m: Value) {
        let now = Instant::now();
        let s = |key: &str| m.get(key).and_then(Value::as_str).unwrap_or("").to_string();
        let kind = m.get("t").or_else(|| m.get("type")).and_then(Value::as_str).unwrap_or("").to_string();
        if kind == "answer" && m.get("at").is_none_or(Value::is_null) {
            // an answer beside the star takes the note's place
            self.note.hide();
            self.note_text.clear();
        }
        let (pos, sw, sh) = (self.pos, self.sw, self.sh);
        let star = move |w: i32, h: i32| beside_star(pos, sw, sh, w, h);
        if self.pilot.message(&kind, &m, &mut self.fonts, cursor(), &star) { return; }
        match kind.as_str() {
            "button" => {
                self.standby = m.get("standby").and_then(Value::as_bool).unwrap_or(false);
                self.button_state = match s("state").as_str() {
                    "standby" => Button::Standby,
                    "listening" => Button::Listening, "working" => Button::Working, _ => Button::Idle,
                };
                self.draw_button();
            }
            "open" => {
                self.open = true;
                self.goal = self.home;
                if m.get("from_button").and_then(Value::as_bool).unwrap_or(false) {
                    let c = art::BUTTON as i32 / 2 - art::STAR_BOX / 2;
                    self.pos = ((self.button_xy.0 + c) as f32, (self.button_xy.1 + c) as f32);
                    self.motion = Some((self.pos, now, 0.6)); // flies out of the button
                } else {
                    self.pos = self.home;
                    self.motion = None;
                }
            }
            "close" => {
                self.open = false;
                self.star.hide();
                self.note.hide();
                self.note_text.clear();
                self.ask = None;
                self.card.hide();
                self.pilot.fade_all();
            }
            "state" => {
                self.state = State::parse(&s("state"));
                self.step = m.get("step").and_then(Value::as_str).map(String::from);
            }
            "level" => self.voice_target = m.get("level").and_then(Value::as_f64).unwrap_or(0.0) as f32,
            "busy" => {
                self.busy = m.get("busy").and_then(Value::as_bool).unwrap_or(false);
                if !self.busy {
                    self.work_until = Some(now + Duration::from_millis(2500)); // stay near the work a moment
                    if !self.note_hold { self.note_until = self.note_until.min(now + Duration::from_secs(4)); }
                }
            }
            "note" => {
                self.note_text = s("text");
                self.note_hold = m.get("hold").and_then(Value::as_bool).unwrap_or(false);
                let seconds = m.get("seconds").and_then(Value::as_f64).unwrap_or(6.0);
                self.note_until = now + Duration::from_secs_f64(seconds.max(0.5));
                let error = m.get("error").and_then(Value::as_bool).unwrap_or(false);
                let rows: Vec<_> = m.get("rows").and_then(Value::as_array).into_iter().flatten()
                    .filter_map(|row| Some((row.get(0)?.as_str()?, row.get(1)?.as_str()?))).collect();
                let pm = if rows.is_empty() {
                    art::note(&mut self.fonts, &self.note_text, error, self.dpi)
                } else {
                    art::timeline(&mut self.fonts, &rows, self.dpi)
                };
                self.note.set(&pm);
                if self.open {
                    let (x, y) = self.beside(self.note.w, self.note.h);
                    self.note.place(x, y, 245);
                }
            }
            "note_hide" => {
                self.note.hide();
                self.note_text.clear();
            }
            "ask" => {
                let id = m.get("id").and_then(Value::as_i64).unwrap_or(0);
                let voice = m.get("voice").and_then(Value::as_bool).unwrap_or(true);
                let timeout = m.get("timeout_s").and_then(Value::as_f64).unwrap_or(55.0);
                let card = art::card(&mut self.fonts, &s("title"), &s("summary"), &s("reason"), voice, self.dpi);
                self.card.set(&card.pixmap);
                self.ask = Some(Ask { id, deadline: now + Duration::from_secs_f64(timeout.max(0.1)), card });
                self.note.hide();
                self.note_text.clear();
                let (x, y) = self.beside(self.card.w, self.card.h);
                self.card.place(x, y, 255);
            }
            "ask_close" => {
                if self.ask.as_ref().is_some_and(|a| Some(a.id) == m.get("id").and_then(Value::as_i64)) {
                    self.ask = None;
                    self.card.hide();
                    win::set_hand(false);
                }
            }
            "near" => {
                let (x, y) = (m.get("x").and_then(Value::as_f64), m.get("y").and_then(Value::as_f64));
                if let (Some(x), Some(y)) = (x, y) { self.move_near(x as f32, y as f32); }
            }
            "glow" => {
                if m.get("on").and_then(Value::as_bool).unwrap_or(false) {
                    if self.glow >= STEADY { self.glow_to(vec![(0.0, self.glow), (0.25, STEADY)]) }
                    else { self.glow_to(BLOOM.to_vec()) }
                } else if self.glow > 0.0 || self.glow_anim.is_some() {
                    self.glow_to(vec![(0.0, self.glow), (0.35, 0.0)]);
                }
            }
            "probe" => {
                let pilot = self.pilot.status();
                self.send(json!({
                "type": "face_status", "open": self.open, "state": self.state.name(), "step": self.step,
                "note": if self.note.visible { Some(self.note_text.clone()) } else { None },
                "ask": self.ask.as_ref().map(|a| a.id), "glow": self.glow.round() as i32,
                "star": [self.pos.0.round() as i32, self.pos.1.round() as i32], "fps": self.fps,
                "button": [self.button_xy.0, self.button_xy.1],
                "mic_badge": self.button_state == Button::Standby,
                "pilot": pilot,
            }))
            }
            "quit" | "brain_exit" => self.quit = true,
            _ => {}
        }
    }

    // ---- one frame ---------------------------------------------------------------------------
    fn frame(&mut self) -> bool {
        let now = Instant::now();
        let mut animating = self.glow_tick(now);
        animating |= self.pilot.tick(&mut self.fonts, now, cursor());
        if self.open {
            if !self.busy && self.work_until.is_some_and(|t| now > t) {
                self.work_until = None;
                self.glide(self.home.0, self.home.1, 0.35);
            }
            if let Some((from, started, seconds)) = self.motion {
                let k = now.duration_since(started).as_secs_f32() / seconds;
                let e = ease(k);
                self.pos = (from.0 + (self.goal.0 - from.0) * e, from.1 + (self.goal.1 - from.1) * e);
                if k >= 1.0 { self.motion = None; }
            }
            self.voice += (self.voice_target / 100.0 - self.voice) * 0.25;
            let t = (now.duration_since(self.started).as_secs_f32() / PHASE_S) % 1.0;
            let star = art::presence_star(self.state, t, self.voice);
            let frame = art::presence(&star, &self.label().clone());
            self.star.show(&frame, self.pos.0.round() as i32 - art::STAR_X, self.pos.1.round() as i32, 255);
            if self.note.visible {
                let (x, y) = self.beside(self.note.w, self.note.h);
                let mut alpha = 245.0;
                if !self.busy && now > self.note_until {
                    let left = 0.6 - now.duration_since(self.note_until).as_secs_f32();
                    alpha = 245.0 * left / 0.6;
                }
                if alpha <= 1.0 {
                    self.note.hide();
                    self.note_text.clear();
                } else if (x, y, alpha as u8) != (self.note.x, self.note.y, self.note.alpha) {
                    self.note.place(x, y, alpha as u8);
                }
            }
            if let Some(ask) = &self.ask {
                if now > ask.deadline {
                    self.answer(false);
                } else {
                    let (x, y) = self.beside(self.card.w, self.card.h);
                    if (x, y) != (self.card.x, self.card.y) { self.card.place(x, y, 255); }
                }
            }
            animating = true;
        }
        if now.duration_since(self.raised_at) > Duration::from_secs(2) {
            self.raised_at = now;
            self.pilot.raise(); // first, so the approval card stays on top of everything
            for layer in [&self.button, &self.star, &self.note, &self.card] { layer.raise(); }
        }
        self.frames += 1;
        if now.duration_since(self.fps_at) >= Duration::from_secs(1) {
            self.fps = self.frames;
            self.frames = 0;
            self.fps_at = now;
        }
        animating
    }

    // ---- the loop ----------------------------------------------------------------------------
    pub fn run(&mut self) {
        unsafe {
            // Ctrl+Space (Ctrl+Shift+Space if taken), Ctrl+Shift+L, Ctrl+Alt+S, Ctrl+Alt+Shift+Space
            if RegisterHotKey(null_mut(), 1, MOD_NOREPEAT | MOD_CONTROL, VK_SPACE as u32) == 0 {
                RegisterHotKey(null_mut(), 1, MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT, VK_SPACE as u32);
            }
            RegisterHotKey(null_mut(), 2, MOD_NOREPEAT | MOD_CONTROL | MOD_SHIFT, 'L' as u32);
            RegisterHotKey(null_mut(), 3, MOD_NOREPEAT | MOD_CONTROL | MOD_ALT, 'S' as u32);
            RegisterHotKey(null_mut(), 4, MOD_NOREPEAT | MOD_CONTROL | MOD_ALT | MOD_SHIFT, VK_SPACE as u32);
        }
        self.send(json!({"type": "face_ready"}));
        let mut msg: MSG = unsafe { std::mem::zeroed() };
        while !self.quit {
            while unsafe { PeekMessageW(&mut msg, null_mut(), 0, 0, PM_REMOVE) } != 0 {
                match msg.message {
                    WM_HOTKEY => self.toggle(),
                    WAKE => {}
                    _ => unsafe {
                        TranslateMessage(&msg);
                        DispatchMessageW(&msg);
                    },
                }
            }
            for input in win::take_inputs() { self.input(input); }
            while let Ok(m) = self.link.rx.try_recv() { self.message(m); }
            if self.quit { break; }
            self.keys();
            if self.frame() {
                // paced by the screen's refresh: one frame per composition
                if unsafe { DwmFlush() } < 0 { std::thread::sleep(Duration::from_millis(16)); }
            } else {
                unsafe { MsgWaitForMultipleObjects(0, null_mut(), 0, 30, QS_ALLINPUT) };
            }
        }
        unsafe {
            for id in 1..=4 { UnregisterHotKey(null_mut(), id); }
        }
    }
}
