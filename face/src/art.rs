//! Starfall's artwork, drawn natively each frame: the button, the floating star in its four states with its
//! label, the note, the approval card and the glow round the screen. A port of desktop/layered.py and hud.py.
use std::f32::consts::PI;

use tiny_skia::{
    FillRule, LineCap, Paint, Path, PathBuilder, Pixmap, PixmapPaint, Rect, Stroke, Transform,
};

use crate::text::Fonts;

pub type Rgb = [u8; 3];
pub const ACCENT: Rgb = [244, 180, 126];
pub const DEEP: Rgb = [233, 141, 84];
pub const BG: Rgb = [23, 23, 27];
pub const PANEL: Rgb = [38, 38, 44];
pub const BORDER: Rgb = [52, 52, 60];
pub const TEXT: Rgb = [238, 236, 232];
pub const MUTED: Rgb = [194, 193, 203];
pub const DIM: Rgb = [171, 169, 181];
pub const BAD: Rgb = [255, 123, 123];

pub const PRESENCE_W: u32 = 150; // the floating star's window: the star on top, its label below
pub const PRESENCE_H: u32 = 96;
pub const STAR_BOX: i32 = 58; // the star's square inside it
pub const STAR_X: i32 = (PRESENCE_W as i32 - STAR_BOX) / 2;
pub const BUTTON: u32 = 70; // the button's window (58 px star + room for its shadow)
pub const NOTE_W: f32 = 340.0;
pub const CARD_W: u32 = 400;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum State { Ready, Listening, Hearing, Thinking, Working, Idle }

impl State {
    pub fn parse(name: &str) -> State {
        match name {
            "ready" => State::Ready,
            "listening" => State::Listening,
            "hearing" => State::Hearing,
            "thinking" => State::Thinking,
            "working" | "acting" => State::Working,
            _ => State::Idle,
        }
    }
    pub fn name(self) -> &'static str {
        match self {
            State::Ready => "ready", State::Listening => "listening", State::Hearing => "hearing",
            State::Thinking => "thinking", State::Working => "working", State::Idle => "idle",
        }
    }
    pub fn label(self) -> &'static str {
        match self {
            State::Ready => "Getting ready", State::Listening => "Listening", State::Hearing => "Hearing you",
            State::Thinking => "Thinking", State::Working => "Working", State::Idle => "Paused",
        }
    }
    pub fn colour(self) -> Rgb {
        match self {
            State::Ready | State::Listening => ACCENT,
            State::Hearing => [255, 214, 160],
            State::Thinking => [150, 172, 255],
            State::Working => [240, 132, 72],
            State::Idle => [170, 150, 130],
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Button { Idle, Standby, Listening, Working }

pub fn paint(rgb: Rgb, alpha: u8) -> Paint<'static> {
    let mut p = Paint::default();
    p.set_color_rgba8(rgb[0], rgb[1], rgb[2], alpha);
    p.anti_alias = true;
    p
}

pub fn fill(pm: &mut Pixmap, path: &Path, rgb: Rgb, alpha: u8) {
    pm.fill_path(path, &paint(rgb, alpha), FillRule::Winding, Transform::identity(), None);
}

pub fn stroke(pm: &mut Pixmap, path: &Path, rgb: Rgb, alpha: u8, width: f32) {
    let s = Stroke { width, line_cap: LineCap::Butt, ..Stroke::default() };
    pm.stroke_path(path, &paint(rgb, alpha), &s, Transform::identity(), None);
}

pub fn circle(cx: f32, cy: f32, r: f32) -> Path {
    PathBuilder::from_circle(cx, cy, r.max(0.1)).unwrap()
}

fn oval(l: f32, t: f32, r: f32, b: f32) -> Path {
    let mut pb = PathBuilder::new();
    pb.push_oval(Rect::from_ltrb(l, t, r, b).unwrap());
    pb.finish().unwrap()
}

fn arc(cx: f32, cy: f32, r: f32, start_deg: f32, sweep_deg: f32) -> Path {
    let mut pb = PathBuilder::new();
    let steps = 32;
    for i in 0..=steps {
        let a = (start_deg + sweep_deg * i as f32 / steps as f32).to_radians();
        let (x, y) = (cx + r * a.cos(), cy + r * a.sin());
        if i == 0 { pb.move_to(x, y) } else { pb.line_to(x, y) }
    }
    pb.finish().unwrap()
}

pub fn rounded(x: f32, y: f32, w: f32, h: f32, r: f32) -> Path {
    let r = r.min(w / 2.0).min(h / 2.0);
    let k = 0.5523 * r; // circle as cubic Béziers
    let mut pb = PathBuilder::new();
    pb.move_to(x + r, y);
    pb.line_to(x + w - r, y);
    pb.cubic_to(x + w - r + k, y, x + w, y + r - k, x + w, y + r);
    pb.line_to(x + w, y + h - r);
    pb.cubic_to(x + w, y + h - r + k, x + w - r + k, y + h, x + w - r, y + h);
    pb.line_to(x + r, y + h);
    pb.cubic_to(x + r - k, y + h, x, y + h - r + k, x, y + h - r);
    pb.line_to(x, y + r);
    pb.cubic_to(x, y + r - k, x + r - k, y, x + r, y);
    pb.close();
    pb.finish().unwrap()
}

/// The four-pointed sparkle (✦): concave sides meeting at sharp points (an astroid), optionally turned.
pub fn sparkle(cx: f32, cy: f32, outer: f32, sharpness: f32, angle: f32) -> Path {
    let (ca, sa) = (angle.cos(), angle.sin());
    let mut pb = PathBuilder::new();
    for i in 0..160 {
        let t = 2.0 * PI * i as f32 / 160.0;
        let (c, s) = (t.cos(), t.sin());
        let x = outer * c.abs().powf(sharpness).copysign(c);
        let y = outer * s.abs().powf(sharpness).copysign(s);
        let (px, py) = (cx + x * ca - y * sa, cy + x * sa + y * ca);
        if i == 0 { pb.move_to(px, py) } else { pb.line_to(px, py) }
    }
    pb.close();
    pb.finish().unwrap()
}

/// A Gaussian-like blur (three box blurs) on premultiplied pixels; `r` is the box radius.
pub fn blur(pm: &mut Pixmap, r: usize) {
    if r == 0 { return; }
    let (w, h) = (pm.width() as usize, pm.height() as usize);
    let data = pm.data_mut();
    let mut tmp = vec![0u8; data.len()];
    let div = (2 * r + 1) as u32;
    for _ in 0..3 {
        for y in 0..h {
            for c in 0..4 {
                let mut sum: u32 = (0..=r.min(w - 1)).map(|i| data[(y * w + i) * 4 + c] as u32).sum();
                for x in 0..w {
                    tmp[(y * w + x) * 4 + c] = ((sum + div / 2) / div) as u8;
                    if x + r + 1 < w { sum += data[(y * w + x + r + 1) * 4 + c] as u32; }
                    if x >= r { sum -= data[(y * w + x - r) * 4 + c] as u32; }
                }
            }
        }
        for x in 0..w {
            for c in 0..4 {
                let mut sum: u32 = (0..=r.min(h - 1)).map(|i| tmp[(i * w + x) * 4 + c] as u32).sum();
                for y in 0..h {
                    data[(y * w + x) * 4 + c] = ((sum + div / 2) / div) as u8;
                    if y + r + 1 < h { sum += tmp[((y + r + 1) * w + x) * 4 + c] as u32; }
                    if y >= r { sum -= tmp[((y - r) * w + x) * 4 + c] as u32; }
                }
            }
        }
    }
}

pub fn layer(pm: &mut Pixmap, top: &Pixmap, x: i32, y: i32) {
    pm.draw_pixmap(x, y, top.as_ref(), &PixmapPaint::default(), Transform::identity(), None);
}

/// The button at the bottom right: dark disc with the sparkle; a warm ring while a session is on.
pub fn button(state: Button, hover: bool) -> Pixmap { button_at(state, hover, 1.0) }

/// A blur radius `r` at `k` times the size.
fn radius(r: f32, k: f32) -> usize { (r * k).round() as usize }

/// The button at `k` times its size (k = 1 on screen; larger only for pictures, e.g. the README's).
pub fn button_at(state: Button, hover: bool, k: f32) -> Pixmap {
    if state == Button::Standby {
        let mut pm = button_at(Button::Idle, hover, k);
        let (x, y) = (54.0 * k, 54.0 * k);
        fill(&mut pm, &circle(x, y, 13.0 * k), BG, 255);
        fill(&mut pm, &circle(x, y, 11.0 * k), [138, 230, 196], 255);
        fill(&mut pm, &rounded(x - 2.5 * k, y - 7.0 * k, 5.0 * k, 9.0 * k, 2.5 * k), BG, 255);
        stroke(&mut pm, &arc(x, y - 1.0 * k, 5.0 * k, 0.0, 180.0), BG, 255, 1.6 * k);
        fill(&mut pm, &rounded(x - 0.8 * k, y + 3.5 * k, 1.6 * k, 4.0 * k, 0.8 * k), BG, 255);
        return pm;
    }
    let (s, pad) = (58.0 * k, 6.0 * k);
    let size = (BUTTON as f32 * k).round() as u32;
    let mut pm = Pixmap::new(size, size).unwrap();
    let mut shadow = Pixmap::new(size, size).unwrap();
    fill(&mut shadow, &oval(pad, pad + 2.0 * k, pad + s, pad + s + 2.0 * k), [0, 0, 0], 120);
    blur(&mut shadow, radius(3.0, k));
    layer(&mut pm, &shadow, 0, 0);
    let c = pad + s / 2.0;
    fill(&mut pm, &circle(c, c, s / 2.0), if hover { [34, 34, 42] } else { [24, 24, 30] }, 255);
    stroke(&mut pm, &circle(c, c, s / 2.0 - 0.7 * k), [255, 255, 255], if hover { 110 } else { 52 }, 1.3 * k);
    if state != Button::Idle {
        let colour = if state == Button::Listening { ACCENT } else { DEEP };
        stroke(&mut pm, &circle(c, c, s / 2.0 - 2.0 * k), colour, 222, 1.8 * k);
    }
    let mut glow = Pixmap::new(size, size).unwrap();
    fill(&mut glow, &sparkle(c, c, s * 0.33, 2.6, 0.0), ACCENT, if state == Button::Idle { 110 } else { 170 });
    blur(&mut glow, radius(3.0, k));
    layer(&mut pm, &glow, 0, 0);
    let core = if state == Button::Idle { ACCENT } else { [255, 214, 170] };
    if hover && state != Button::Idle {
        // The lit star is also the stop control.
        fill(&mut pm, &rounded(c - 8.0 * k, c - 8.0 * k, 16.0 * k, 16.0 * k, 4.0 * k), core, 255);
    } else {
        let star = if hover { 17.5 } else { 15.5 } * k;
        fill(&mut pm, &sparkle(c - 1.0 * k, c + 1.0 * k, star, 2.65, 0.0), core, 255);
        fill(&mut pm, &sparkle(c + 10.5 * k, c - 10.5 * k, 4.7 * k, 2.5, 0.0), [255, 235, 207], 255);
    }
    pm
}

/// The floating star alone (58 x 58). t: animation phase 0..1; voice: 0..1 (how loud you are).
pub fn presence_star(state: State, t: f32, voice: f32) -> Pixmap { presence_star_at(state, t, voice, 1.0) }

/// The floating star at `k` times its size (k = 1 on screen; larger only for pictures).
pub fn presence_star_at(state: State, t: f32, voice: f32, k: f32) -> Pixmap {
    let (s, w) = (30.0f32 * k, (STAR_BOX as f32 * k).round() as u32);
    let c = w as f32 / 2.0;
    let wave = (1.0 + (2.0 * PI * t).sin()) / 2.0;
    let colour = state.colour();
    let mut pm = Pixmap::new(w, w).unwrap();
    let mut shadow = Pixmap::new(w, w).unwrap();
    fill(&mut shadow, &oval(c - s * 0.42, c - s * 0.38, c + s * 0.42, c + s * 0.46), [0, 0, 0], 90);
    blur(&mut shadow, radius(4.0, k));
    layer(&mut pm, &shadow, 0, 0);
    match state {
        State::Hearing => {
            // sound rings; a louder voice makes them brighter
            for i in 0..2 {
                let f = (t + i as f32 / 2.0) % 1.0;
                let r = s * (0.40 + 0.50 * f);
                let a = ((1.0 - f).powf(1.5) * (130.0 + 125.0 * voice)).min(255.0) as u8;
                stroke(&mut pm, &circle(c, c, r), colour, a, 1.5 * k);
            }
        }
        State::Thinking => {
            // three dots circling, with a fading trail
            for (i, alpha) in [255u8, 160, 80].iter().enumerate() {
                let a = 2.0 * PI * t - i as f32 * 0.45;
                let (r, d) = (s * 0.64, 2.4 * k * (1.0 - i as f32 * 0.18));
                fill(&mut pm, &circle(c + r * a.cos(), c + r * a.sin(), d), colour, *alpha);
            }
        }
        State::Working => {
            // a spinning arc on a faint ring
            let r = s * 0.64;
            stroke(&mut pm, &circle(c, c, r), colour, 45, 1.5 * k);
            stroke(&mut pm, &arc(c, c, r, 360.0 * t, 110.0), [255, 176, 120], 255, 3.0 * k);
        }
        _ => {}
    }
    let (glow_alpha, glow_size) = match state {
        State::Ready => (90.0 + 120.0 * wave, 0.48 + 0.10 * wave),
        State::Listening => (80.0 + 100.0 * wave, 0.46 + 0.08 * wave),
        State::Hearing => (150.0 + 90.0 * voice, 0.50 + 0.16 * voice),
        State::Thinking => (150.0, 0.48),
        State::Working => (170.0 + 60.0 * wave, 0.54 + 0.05 * wave),
        State::Idle => (40.0, 0.40),
    };
    let angle = if state == State::Thinking { (PI / 2.0) * t } else { 0.0 };
    let mut glow = Pixmap::new(w, w).unwrap();
    fill(&mut glow, &sparkle(c, c, s * glow_size, 2.4, angle), colour, glow_alpha as u8);
    blur(&mut glow, radius(5.0, k));
    layer(&mut pm, &glow, 0, 0);
    let core = match state {
        State::Thinking => [226, 232, 255],
        State::Idle => [205, 190, 175],
        _ => [255, 230, 200],
    };
    fill(&mut pm, &sparkle(c, c, s * 0.46, 3.0, angle), colour, 255);
    fill(&mut pm, &sparkle(c, c, s * 0.22, 3.0, angle), core, 255);
    pm
}

/// One small icon per state. Keep the text readable without relying on colour.
pub fn label_pill(fonts: &mut Fonts, text: &str, colour: Rgb) -> Pixmap { label_pill_at(fonts, text, colour, 1.0) }

/// The label at `k` times its size (k = 1 on screen; larger only for pictures).
pub fn label_pill_at(fonts: &mut Fonts, text: &str, colour: Rgb, k: f32) -> Pixmap {
    let (h, dot, padx, px) = (24.0 * k, 12.0 * k, 10.0 * k, 14.0 * k);
    let w = (fonts.width(true, px, text) + 2.0 * padx + dot + 7.0 * k).min((PRESENCE_W as f32 - 2.0) * k).ceil();
    let mut pm = Pixmap::new(w as u32, h as u32).unwrap();
    let shape = rounded(0.5 * k, 0.5 * k, w - 1.0 * k, h - 1.0 * k, h / 2.0);
    fill(&mut pm, &shape, BG, 249);
    stroke(&mut pm, &shape, colour, 110, 1.0 * k);
    let (x, y) = (padx + dot / 2.0, h / 2.0);
    if text.starts_with("Listen") || text.starts_with("Hear") {
        for (i, height) in [4.0, 9.0, 13.0, 7.0, 4.0].iter().enumerate() {
            let height = height * k;
            fill(&mut pm, &rounded(x - 6.0 * k + i as f32 * 2.6 * k, y - height / 2.0, 1.8 * k, height, 0.9 * k), colour, 255);
        }
    } else if text.starts_with("Thinking") {
        for dx in [-4.4, 0.0, 4.4] { fill(&mut pm, &circle(x + dx * k, y, 1.5 * k), colour, 255); }
    } else if text.starts_with("Working") {
        stroke(&mut pm, &circle(x, y, 4.7 * k), colour, 95, 1.8 * k);
        stroke(&mut pm, &arc(x, y, 4.7 * k, -90.0, 225.0), colour, 255, 1.8 * k);
    } else {
        fill(&mut pm, &sparkle(x, y, 6.4 * k, 2.5, 0.0), colour, 255);
    }
    let top = (h - fonts.line_height(true, px)) / 2.0;
    fonts.draw(&mut pm, true, px, padx + dot + 6.0 * k, top, text, [TEXT[0], TEXT[1], TEXT[2], 255]);
    pm
}

/// One frame of the floating star with its label under it (150 x 96).
pub fn presence(star: &Pixmap, pill: &Pixmap) -> Pixmap { presence_at(star, pill, 1) }

/// The same at `k` times the size, for a star and label drawn at that size.
pub fn presence_at(star: &Pixmap, pill: &Pixmap, k: u32) -> Pixmap {
    let mut pm = Pixmap::new(PRESENCE_W * k, PRESENCE_H * k).unwrap();
    layer(&mut pm, star, STAR_X * k as i32, 0);
    layer(&mut pm, pill, ((PRESENCE_W * k) as i32 - pill.width() as i32) / 2, (STAR_BOX + 4) * k as i32);
    pm
}

pub fn pt(points: f32, dpi: u32) -> f32 { points * dpi as f32 / 72.0 }

/// The note beside the star: what was heard, the step, a short answer (Segoe UI 10 pt, up to 340 px wide).
pub fn note(fonts: &mut Fonts, text: &str, error: bool, dpi: u32) -> Pixmap {
    let px = pt(10.0, dpi);
    let lines = fonts.wrap(false, px, text, NOTE_W - 34.0);
    let lh = fonts.line_height(false, px).round();
    let widest = lines.iter().map(|l| fonts.width(false, px, l)).fold(0.0, f32::max);
    let w = (widest + 34.0).clamp(96.0, NOTE_W).ceil();
    let h = (lines.len() as f32 * lh + 24.0).ceil();
    let mut pm = Pixmap::new(w as u32, h as u32).unwrap();
    let shape = rounded(0.5, 0.5, w - 1.0, h - 1.0, 15.0);
    fill(&mut pm, &shape, BG, 253);
    stroke(&mut pm, &shape, BORDER, 255, 1.0);
    let colour = if error { BAD } else { TEXT };
    for (i, line) in lines.iter().enumerate() {
        fonts.draw(&mut pm, false, px, 17.0, 12.0 + i as f32 * lh, line, [colour[0], colour[1], colour[2], 255]);
    }
    pm
}

/// A short task timeline. The current command can take a second line.
/// This is rendered only when a step changes, not on every animation frame.
pub fn timeline(fonts: &mut Fonts, rows: &[(&str, &str)], dpi: u32) -> Pixmap {
    let scale = (dpi as f32 / 96.0).clamp(1.0, 1.65);
    let px = (14.0 * scale).round();
    let width = (256.0 * scale).min(366.0);
    let left = 40.0 * scale;
    let max = width - left - 14.0 * scale;
    let mut height = 9.0 * scale;
    let mut layout = Vec::new();
    for &(state, text) in rows.iter().take(6) {
        let active = state == "current";
        let mut lines = fonts.wrap(active, px, text, max);
        let limit = if active { 2 } else { 1 };
        if lines.len() > limit {
            lines.truncate(limit);
            let last = &mut lines[limit - 1];
            while !last.is_empty() && fonts.width(active, px, &format!("{last}…")) > max { last.pop(); }
            last.push('…');
        }
        let lh = fonts.line_height(active, px).ceil();
        let h = lines.len() as f32 * lh + 11.0 * scale;
        layout.push((state, lines, height, lh, h));
        height += h;
    }
    height = (height + 9.0 * scale).ceil();
    let mut pm = Pixmap::new(width as u32, height as u32).unwrap();
    let shape = rounded(0.6, 0.6, width - 1.2, height - 1.2, 16.0 * scale);
    fill(&mut pm, &shape, BG, 253);
    stroke(&mut pm, &shape, [78, 77, 88], 240, 1.2);
    let x = 23.0 * scale;
    let mut previous = None;
    for (state, lines, y, lh, h) in layout {
        let active = state == "current";
        let cy = y + h * 0.5;
        if active {
            fill(&mut pm, &rounded(7.0 * scale, y, width - 14.0 * scale, h, 9.0 * scale), ACCENT, 28);
        }
        if let Some(start) = previous {
            fill(&mut pm, &rounded(x-0.8, start, 1.6, cy - 9.0*scale - start, 0.8), [88, 88, 99], 255);
        }
        previous = Some(cy + 9.0 * scale);
        let ink = match state {
            "done" => {
                let mint = [134, 222, 186];
                fill(&mut pm, &circle(x, cy, 7.0*scale), mint, 255);
                let mut path = PathBuilder::new();
                path.move_to(x - 3.6*scale, cy);
                path.line_to(x - 0.9*scale, cy + 2.6*scale);
                path.line_to(x + 3.8*scale, cy - 2.8*scale);
                stroke(&mut pm, &path.finish().unwrap(), BG, 255, 1.6*scale);
                MUTED
            }
            "current" => {
                stroke(&mut pm, &circle(x, cy, 6.5*scale), ACCENT, 255, 1.6*scale);
                fill(&mut pm, &circle(x, cy, 3.0*scale), ACCENT, 255);
                [255, 230, 207]
            }
            "uncertain" => {
                stroke(&mut pm, &circle(x, cy, 5.0*scale), MUTED, 255, 1.5*scale);
                MUTED
            }
            _ => {
                fill(&mut pm, &circle(x, cy, 3.3*scale), [114, 115, 132], 255);
                [177, 178, 192]
            }
        };
        for (i, line) in lines.iter().enumerate() {
            fonts.draw(&mut pm, active, px, left, y + 5.5*scale + i as f32*lh, line,
                       [ink[0], ink[1], ink[2], 255]);
        }
    }
    pm
}

pub struct Card {
    pub pixmap: Pixmap,
    pub allow: (f32, f32, f32, f32), // x, y, w, h inside the card
    pub cancel: (f32, f32, f32, f32),
}

fn chip(fonts: &mut Fonts, label: &str, accent: bool) -> Pixmap {
    let (h, px) = (34.0, 14.0);
    let w = (fonts.width(true, px, label) + 28.0).ceil();
    let mut pm = Pixmap::new(w as u32, h as u32).unwrap();
    fill(&mut pm, &rounded(0.0, 0.0, w, h, h / 2.0), if accent { ACCENT } else { PANEL }, 255);
    let ink = if accent { BG } else { TEXT };
    let x = (w - fonts.width(true, px, label)) / 2.0;
    let y = (h - fonts.line_height(true, px)) / 2.0;
    fonts.draw(&mut pm, true, px, x, y, label, [ink[0], ink[1], ink[2], 255]);
    pm
}

/// The one clickable thing: an approval with Allow / Cancel (400 px wide, accent border).
pub fn card(fonts: &mut Fonts, title: &str, summary: &str, reason: &str, voice: bool, dpi: u32) -> Card {
    let (tpx, bpx, hpx) = (pt(11.0, dpi), pt(10.0, dpi), pt(9.0, dpi));
    let inner = CARD_W as f32 - 40.0;
    let title_lines = fonts.wrap(true, tpx, title, inner);
    let body: Vec<&str> = [summary, reason].into_iter().filter(|s| !s.is_empty()).collect();
    let body_lines = if body.is_empty() { vec![] } else { fonts.wrap(false, bpx, &body.join("\n"), inner) };
    let (tlh, blh) = (fonts.line_height(true, tpx).round(), fonts.line_height(false, bpx).round());
    let top = 18.0 + title_lines.len() as f32 * tlh + 8.0;
    let bottom = if body_lines.is_empty() { 40.0 } else { top + body_lines.len() as f32 * blh };
    let y = bottom + 34.0;
    let h = (y + 34.0).ceil();
    let w = CARD_W as f32;
    let mut pm = Pixmap::new(CARD_W, h as u32).unwrap();
    let shape = rounded(0.5, 0.5, w - 1.0, h - 1.0, 18.0);
    fill(&mut pm, &shape, BG, 255);
    stroke(&mut pm, &shape, ACCENT, 165, 1.2);
    for (i, line) in title_lines.iter().enumerate() {
        fonts.draw(&mut pm, true, tpx, 20.0, 16.0 + i as f32 * tlh, line, [TEXT[0], TEXT[1], TEXT[2], 255]);
    }
    for (i, line) in body_lines.iter().enumerate() {
        fonts.draw(&mut pm, false, bpx, 20.0, top + i as f32 * blh, line, [MUTED[0], MUTED[1], MUTED[2], 255]);
    }
    let allow = chip(fonts, "Allow", true);
    let cancel = chip(fonts, "Cancel", false);
    let ax = w - 20.0 - allow.width() as f32;
    let cx = ax - 8.0 - cancel.width() as f32;
    let cy = y - 17.0;
    layer(&mut pm, &allow, ax as i32, cy as i32);
    layer(&mut pm, &cancel, cx as i32, cy as i32);
    if voice {
        let hint = "Say yes or no";
        let size = hpx.min((cx - 26.0) / fonts.width(false, 1.0, hint));
        let hy = y - fonts.line_height(false, size) / 2.0;
        fonts.draw(&mut pm, false, size, 20.0, hy, hint, [DIM[0], DIM[1], DIM[2], 255]);
    }
    Card {
        allow: (ax, cy, allow.width() as f32, allow.height() as f32),
        cancel: (cx, cy, cancel.width() as f32, cancel.height() as f32),
        pixmap: pm,
    }
}

#[derive(Clone, Copy)]
pub enum Side { Top, Bottom, Left, Right }

/// One side of the glow round the screen: warm light fading inward, a thin bright line at the edge itself.
pub fn edge(length: u32, thickness: u32, side: Side) -> Pixmap {
    let (w, h) = match side { Side::Top | Side::Bottom => (length, thickness), _ => (thickness, length) };
    let mut pm = Pixmap::new(w, h).unwrap();
    let column: Vec<[u8; 4]> = (0..thickness)
        .map(|d| {
            if d < 2 {
                return [233, 141, 84, 235];
            }
            let k = d as f32 / thickness as f32;
            let a = 150.0 * (1.0 - k).powf(2.4);
            let mix: Vec<f32> = (0..3).map(|i| DEEP[i] as f32 + (ACCENT[i] as f32 - DEEP[i] as f32) * k).collect();
            [mix[0] as u8, mix[1] as u8, mix[2] as u8, a as u8]
        })
        .collect();
    let data = pm.data_mut();
    for y in 0..h {
        for x in 0..w {
            let d = match side {
                Side::Top => y, Side::Bottom => h - 1 - y, Side::Left => x, Side::Right => w - 1 - x,
            } as usize;
            let [r, g, b, a] = column[d];
            let i = ((y * w + x) * 4) as usize;
            let a32 = a as u32;
            data[i] = (r as u32 * a32 / 255) as u8;
            data[i + 1] = (g as u32 * a32 / 255) as u8;
            data[i + 2] = (b as u32 * a32 / 255) as u8;
            data[i + 3] = a;
        }
    }
    pm
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn state_names_round_trip() {
        for s in [State::Ready, State::Listening, State::Hearing, State::Thinking, State::Working, State::Idle] {
            assert_eq!(State::parse(s.name()), s);
        }
        assert_eq!(State::parse("acting"), State::Working);
        assert_eq!(State::parse("anything else"), State::Idle);
    }

    #[test]
    fn frames_have_their_window_sizes() {
        let mut fonts = Fonts::load();
        let pill = label_pill(&mut fonts, "Working · 2/4", State::Working.colour());
        assert!(pill.width() < PRESENCE_W && pill.height() == 24);
        let frame = presence(&presence_star(State::Hearing, 0.3, 0.8), &pill);
        assert_eq!((frame.width(), frame.height()), (PRESENCE_W, PRESENCE_H));
        assert_eq!(button(Button::Working, true).width(), BUTTON);
        let long = label_pill(&mut fonts, &"a very long label ".repeat(10), ACCENT);
        assert!(long.width() <= PRESENCE_W - 2, "a long label is cut to the window");
    }

    #[test]
    fn plan_fits_even_with_a_long_active_action() {
        let mut fonts = Fonts::load();
        let long = "search".repeat(40);
        for dpi in [96, 120, 144, 192] {
            let pm = timeline(&mut fonts, &[("done", "Open Chrome"), ("current", &long),
                ("pending", "Open the results"), ("pending", "Read the summary")], dpi);
            assert!(pm.width() <= 366 && pm.height() <= 300);
        }
    }

    #[test]
    fn notes_wrap_inside_their_width() {
        let mut fonts = Fonts::load();
        let text = "Click YouTube's search box, type MrBeast and press Enter, then open the channel and its latest video";
        for line in fonts.wrap(false, 17.0, text, NOTE_W - 28.0) {
            assert!(fonts.width(false, 17.0, &line) <= NOTE_W - 28.0, "{line}");
        }
        let pm = note(&mut fonts, text, false, 120);
        assert!(pm.width() as f32 <= NOTE_W && pm.height() > 40);
    }

    #[test]
    fn blur_spreads_without_creating_light() {
        let mut pm = Pixmap::new(21, 21).unwrap();
        let i = (10 * 21 + 10) * 4;
        pm.data_mut()[i..i + 4].copy_from_slice(&[255, 255, 255, 255]);
        let before: u32 = pm.data().iter().map(|&v| v as u32).sum();
        blur(&mut pm, 2);
        let after: u32 = pm.data().iter().map(|&v| v as u32).sum();
        assert!(pm.data()[i + 3] < 255 && pm.data()[(10 * 21 + 12) * 4 + 3] > 0, "it spread");
        assert!(after <= before + 64, "no light created: {before} -> {after}");
    }

    #[test]
    fn approval_buttons_sit_inside_the_card() {
        let mut fonts = Fonts::load();
        let c = card(&mut fonts, "Allow this action?", "press return", "the focused element is unknown", true, 120);
        for (x, y, w, h) in [c.allow, c.cancel] {
            assert!(x >= 0.0 && y >= 0.0 && x + w <= CARD_W as f32 && y + h <= c.pixmap.height() as f32);
        }
        assert!(c.cancel.0 + c.cancel.2 < c.allow.0, "Cancel is left of Allow");
    }
}
