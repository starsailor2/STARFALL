//! The pilot layer's artwork: the falling-star trail behind the real pointer while Starfall moves it, the lock-on
//! marker and its chip ("Click · Search box"), the click ripple, the engine's drawings and the answer card.
//! Everything here is drawn once per change (or per frame only while it moves) into small pixmaps.
use serde_json::Value;
use tiny_skia::{Color, FillRule, LineCap, LineJoin, Path, PathBuilder, Pixmap, Stroke, Transform};

use crate::art::{self, ACCENT, BAD, BG, DEEP, DIM, MUTED, PANEL, Rgb, TEXT, fill, rounded};
use crate::geom::R;
use crate::md::{self, Block, Span};
use crate::text::Fonts;

pub const CORE: Rgb = [255, 236, 214]; // the star's warm white
const CODE_BG: Rgb = [54, 44, 38];

fn rgba(c: Rgb, a: u8) -> [u8; 4] { [c[0], c[1], c[2], a] }

fn mix(a: Rgb, b: Rgb, k: f32) -> Rgb {
    let k = k.clamp(0.0, 1.0);
    [0, 1, 2].map(|i| (a[i] as f32 + (b[i] as f32 - a[i] as f32) * k) as u8)
}

pub fn colour(value: Option<&str>) -> Rgb {
    let hex = value.unwrap_or("").trim_start_matches('#');
    if hex.len() == 6 {
        if let Ok(v) = u32::from_str_radix(hex, 16) {
            return [(v >> 16) as u8, (v >> 8) as u8, v as u8];
        }
    }
    ACCENT
}

fn round_stroke(pm: &mut Pixmap, path: &Path, rgb: Rgb, alpha: u8, width: f32) {
    let s = Stroke { width, line_cap: LineCap::Round, line_join: LineJoin::Round, ..Stroke::default() };
    pm.stroke_path(path, &art::paint(rgb, alpha), &s, Transform::identity(), None);
}

/// A small four-pointed star (✦) from four curves: cheap enough for the trail's dust.
fn twinkle(cx: f32, cy: f32, r: f32) -> Path {
    let mut pb = PathBuilder::new();
    pb.move_to(cx, cy - r);
    pb.quad_to(cx, cy, cx + r, cy);
    pb.quad_to(cx, cy, cx, cy + r);
    pb.quad_to(cx, cy, cx - r, cy);
    pb.quad_to(cx, cy, cx, cy - r);
    pb.close();
    pb.finish().unwrap()
}

fn line(x1: f32, y1: f32, x2: f32, y2: f32) -> Path {
    let mut pb = PathBuilder::new();
    pb.move_to(x1, y1);
    pb.line_to(x2, y2);
    pb.finish().unwrap_or_else(|| art::circle(x1, y1, 0.1))
}

/// Cut a single line of text to `max` pixels with "…".
pub fn fit(fonts: &Fonts, bold: bool, px: f32, text: &str, max: f32) -> String {
    if fonts.width(bold, px, text) <= max { return text.to_string(); }
    let mut s: String = text.to_string();
    while !s.is_empty() && fonts.width(bold, px, &format!("{s}…")) > max { s.pop(); }
    format!("{}…", s.trim_end())
}

// ---- the trail ---------------------------------------------------------------------------------------------

/// A point on a drawn stroke, with a value carried along the curve.
#[derive(Clone, Copy, Debug)]
pub struct Sample { pub x: f32, pub y: f32, pub life: f32 }

fn catmull(p0: f32, p1: f32, p2: f32, p3: f32, t: f32) -> f32 {
    let (t2, t3) = (t * t, t * t * t);
    0.5 * (2.0 * p1 + (-p0 + p2) * t + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2 + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3)
}

/// The points joined by a smooth curve (Catmull-Rom), so a stroke of a few points does not look angular.
pub fn smooth(samples: &[Sample]) -> Vec<(f32, f32, f32)> {
    let n = samples.len();
    let mut out = Vec::new();
    if n == 0 { return out; }
    for i in 0..n.saturating_sub(1) {
        let (p0, p1, p2) = (samples[i.saturating_sub(1)], samples[i], samples[i + 1]);
        let p3 = samples[(i + 2).min(n - 1)];
        let d = ((p2.x - p1.x).powi(2) + (p2.y - p1.y).powi(2)).sqrt();
        let steps = ((d / 9.0).ceil() as usize).clamp(1, 10);
        for k in 0..steps {
            let t = k as f32 / steps as f32;
            out.push((catmull(p0.x, p1.x, p2.x, p3.x, t), catmull(p0.y, p1.y, p2.y, p3.y, t), p1.life + (p2.life - p1.life) * t));
        }
    }
    let last = samples[n - 1];
    out.push((last.x, last.y, last.life));
    out
}

/// How bright a piece of the trail is `age` seconds after it was drawn (it lasts `life` seconds).
pub fn trail_alpha(age: f32, life: f32) -> u8 {
    let k = (1.0 - age / life).clamp(0.0, 1.0);
    (255.0 * k.powf(1.6)).round() as u8
}

pub struct Piece {
    pub pixmap: Pixmap,
    pub x: i32, // its top-left on screen
    pub y: i32,
    pub normal: (f32, f32), // across the path at its end: the next piece starts with it, so they meet exactly
}

fn unit(dx: f32, dy: f32) -> Option<(f32, f32)> {
    let len = (dx * dx + dy * dy).sqrt();
    (len > 1e-3).then(|| (dx / len, dy / len))
}

/// One frame's stretch of the falling-star trail, from `a` to `b` on screen (`before` is the point before `a`, for
/// the curve). A warm core inside a soft glow, with now and then a spark beside it. Each piece is drawn once into
/// its own small window and then only dimmed as it ages, so the trail costs the same however far the pointer
/// travels. No dot at the pointer itself.
pub fn trail_piece(before: (f32, f32), a: (f32, f32), b: (f32, f32), start_normal: Option<(f32, f32)>, seq: u32,
                   scale: f32) -> Option<Piece> {
    let after = (b.0 + (b.0 - a.0), b.1 + (b.1 - a.1));
    let d = ((b.0 - a.0).powi(2) + (b.1 - a.1).powi(2)).sqrt();
    if d < 0.5 { return None; }
    let steps = ((d / 8.0).ceil() as usize).clamp(1, 12);
    let pts: Vec<(f32, f32)> = (0..=steps).map(|k| {
        let t = k as f32 / steps as f32;
        (catmull(before.0, a.0, b.0, after.0, t), catmull(before.1, a.1, b.1, after.1, t))
    }).collect();
    let n = pts.len();
    let normal_at = |i: usize| -> (f32, f32) {
        let (p, q) = (pts[i.saturating_sub(1)], pts[(i + 1).min(n - 1)]);
        unit(q.0 - p.0, q.1 - p.1).map(|(tx, ty)| (-ty, tx)).unwrap_or((0.0, 1.0))
    };
    let mut normals: Vec<(f32, f32)> = (0..n).map(normal_at).collect();
    if let Some(start) = start_normal { normals[0] = start; }
    let (core, glow) = (4.4 * scale, 15.0 * scale);
    let reach = glow / 2.0 + 14.0 * scale;
    let (l, t) = pts.iter().fold((f32::MAX, f32::MAX), |m, p| (m.0.min(p.0), m.1.min(p.1)));
    let (r, btm) = pts.iter().fold((f32::MIN, f32::MIN), |m, p| (m.0.max(p.0), m.1.max(p.1)));
    let (ox, oy) = ((l - reach).floor(), (t - reach).floor());
    let mut pm = Pixmap::new((r - l + 2.0 * reach).ceil() as u32 + 1, (btm - t + 2.0 * reach).ceil() as u32 + 1)?;
    // warm on light pages and dark ones alike: a soft deep glow, an accent halo, a deep core with a bright seam
    for (width, rgb, alpha) in [(glow, DEEP, 58u8), (core * 2.0, ACCENT, 120), (core, DEEP, 255), (core * 0.38, CORE, 230)] {
        let h = width / 2.0;
        let mut pb = PathBuilder::new();
        for (i, (p, nn)) in pts.iter().zip(&normals).enumerate() {
            let (x, y) = (p.0 - ox + nn.0 * h, p.1 - oy + nn.1 * h);
            if i == 0 { pb.move_to(x, y) } else { pb.line_to(x, y) }
        }
        for (p, nn) in pts.iter().zip(&normals).rev() { pb.line_to(p.0 - ox - nn.0 * h, p.1 - oy - nn.1 * h); }
        pb.close();
        if let Some(path) = pb.finish() {
            pm.fill_path(&path, &art::paint(rgb, alpha), FillRule::Winding, Transform::identity(), None);
        }
    }
    if seq % 3 == 1 {
        // a spark that has come off the star
        let h = seq.wrapping_mul(2654435761);
        let side = if h & 1 == 0 { 1.0 } else { -1.0 };
        let (mx, my) = pts[n / 2];
        let nn = normals[n / 2];
        let off = (7.0 + (h >> 8 & 7) as f32) * scale * side;
        let r = (2.4 + (h >> 12 & 3) as f32 * 0.6) * scale;
        fill(&mut pm, &twinkle(mx - ox + nn.0 * off, my - oy + nn.1 * off + 4.0 * scale, r), mix(ACCENT, CORE, 0.7), 235);
    }
    Some(Piece { pixmap: pm, x: ox as i32, y: oy as i32, normal: normals[n - 1] })
}

// ---- the lock-on marker ------------------------------------------------------------------------------------

/// The length of the lock-on brackets for a target.
pub fn bracket_len(rect: R, scale: f32) -> f32 {
    (16.0 * scale).min((rect.w() + 10.0 * scale) / 2.6).min((rect.h() + 10.0 * scale) / 2.6).max(5.0 * scale)
}

/// The bracket box round a target, k: 0 far and faint .. 1 locked on.
pub fn bracket_box(rect: R, k: f32, scale: f32) -> R {
    let e = 1.0 - (1.0 - k.clamp(0.0, 1.0)).powi(3); // ease out
    rect.inflate(5.0 * scale + (1.0 - e) * 18.0 * scale)
}

/// One lock-on bracket (an L), for corner `i` (0 top-left, 1 top-right, 2 bottom-right, 3 bottom-left). Each is its
/// own tiny window, so closing in on the target only moves windows. Returns the picture and where its corner is.
pub fn bracket(i: usize, len: f32, scale: f32) -> (Pixmap, (f32, f32)) {
    let pad = (6.0 * scale).ceil();
    let size = (len + 2.0 * pad).ceil();
    let mut pm = Pixmap::new(size as u32, size as u32).unwrap();
    let (dx, dy) = [(1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0), (1.0, -1.0)][i % 4];
    let cx = if dx > 0.0 { pad } else { size - pad };
    let cy = if dy > 0.0 { pad } else { size - pad };
    let mut pb = PathBuilder::new();
    pb.move_to(cx + dx * len, cy);
    pb.line_to(cx, cy);
    pb.line_to(cx, cy + dy * len);
    let path = pb.finish().unwrap();
    round_stroke(&mut pm, &path, DEEP, 60, 7.0 * scale);
    round_stroke(&mut pm, &path, ACCENT, 255, 2.6 * scale);
    (pm, (cx, cy))
}

pub fn ring_size(scale: f32) -> u32 { (96.0 * scale).ceil() as u32 }

/// The ring that closes in on a point when there is no box to lock onto (k: 0 .. 1), centred in its pixmap.
pub fn ring(pm: &mut Pixmap, k: f32, scale: f32) {
    pm.fill(Color::TRANSPARENT);
    let e = 1.0 - (1.0 - k.clamp(0.0, 1.0)).powi(3);
    let alpha = |a: f32| (a * e) as u8;
    let c = pm.width() as f32 / 2.0;
    let r = (13.0 + 18.0 * (1.0 - e)) * scale;
    fill(pm, &art::circle(c, c, r), ACCENT, alpha(22.0));
    round_stroke(pm, &art::circle(c, c, r + 5.0 * scale), DEEP, alpha(70.0), 1.4 * scale);
    round_stroke(pm, &art::circle(c, c, r), ACCENT, alpha(255.0), 2.4 * scale);
}

// ---- the chip ----------------------------------------------------------------------------------------------

pub fn verb_word(verb: &str) -> &'static str {
    match verb {
        "double" => "Double-click", "right" => "Right-click", "type" => "Type", "scroll" => "Scroll",
        "drag" => "Drag", "press" => "Press", "open" => "Open", _ => "Click",
    }
}

/// The verb's little sign, drawn in a box of `s` pixels centred on (x, y).
fn glyph(pm: &mut Pixmap, verb: &str, x: f32, y: f32, s: f32) {
    let w = s * 0.13;
    match verb {
        "type" => {
            let mut pb = PathBuilder::new();
            pb.move_to(x - s * 0.22, y - s * 0.4); pb.line_to(x + s * 0.22, y - s * 0.4);
            pb.move_to(x, y - s * 0.4); pb.line_to(x, y + s * 0.4);
            pb.move_to(x - s * 0.22, y + s * 0.4); pb.line_to(x + s * 0.22, y + s * 0.4);
            round_stroke(pm, &pb.finish().unwrap(), ACCENT, 255, w);
        }
        "scroll" => {
            let mut pb = PathBuilder::new();
            for dir in [-1.0f32, 1.0] {
                pb.move_to(x - s * 0.28, y + dir * s * 0.1); pb.line_to(x, y + dir * s * 0.38); pb.line_to(x + s * 0.28, y + dir * s * 0.1);
            }
            round_stroke(pm, &pb.finish().unwrap(), ACCENT, 255, w);
        }
        "press" => {
            round_stroke(pm, &rounded(x - s * 0.4, y - s * 0.4, s * 0.8, s * 0.8, s * 0.18), ACCENT, 255, w);
            fill(pm, &rounded(x - s * 0.2, y + s * 0.08, s * 0.4, s * 0.1, s * 0.05), ACCENT, 255);
        }
        "open" | "drag" => {
            let mut pb = PathBuilder::new();
            pb.move_to(x - s * 0.32, y + s * 0.32); pb.line_to(x + s * 0.32, y - s * 0.32);
            pb.move_to(x - s * 0.05, y - s * 0.32); pb.line_to(x + s * 0.32, y - s * 0.32); pb.line_to(x + s * 0.32, y + s * 0.05);
            round_stroke(pm, &pb.finish().unwrap(), ACCENT, 255, w);
        }
        _ => {
            // the star's own sparkle: Starfall's hand
            fill(pm, &art::sparkle(x, y, s * 0.48, 2.6, 0.0), ACCENT, 255);
            if verb == "double" { fill(pm, &twinkle(x + s * 0.42, y - s * 0.38, s * 0.2), CORE, 255); }
            if verb == "right" { fill(pm, &art::circle(x + s * 0.4, y + s * 0.36, s * 0.12), CORE, 255); }
        }
    }
}

pub struct ChipLook {
    pub pixmap: Pixmap,
    pub margin: f32, // room for the pulse round the pill, on every side
    pub w: f32,      // the pill itself
    pub h: f32,
}

/// What the typing chip shows: the last ~40 characters, with a leading ellipsis when cut.
pub fn typing_tail(text: &str) -> String {
    let flat: String = text.chars().map(|c| if c == '\n' || c == '\t' { ' ' } else { c }).collect();
    let n = flat.chars().count();
    if n <= 40 { flat } else { format!("…{}", flat.chars().skip(n - 39).collect::<String>()) }
}

/// "✦ Click · Search box" in a dark pill; `typing` adds a caret after the text; `pulse` (0..1) lights it up.
pub fn chip(fonts: &mut Fonts, verb: &str, label: &str, typing: bool, pulse: f32, scale: f32) -> ChipLook {
    let (h, padx, px, icon) = (28.0 * scale, 11.0 * scale, 13.5 * scale, 13.0 * scale);
    let word = verb_word(verb);
    let max = 360.0 * scale;
    let head = fonts.width(true, px, word);
    let dot = if label.is_empty() { 0.0 } else { fonts.width(false, px, " · ") };
    let caret = if typing { 5.0 * scale } else { 0.0 };
    let room = max - (padx * 2.0 + icon + 7.0 * scale + head + dot + caret);
    let label = if label.is_empty() { String::new() } else { fit(fonts, false, px, label, room.max(20.0)) };
    let text_w = fonts.width(false, px, &label);
    let w = (padx * 2.0 + icon + 7.0 * scale + head + dot + text_w + caret).ceil();
    let margin = (6.0 * scale).ceil();
    let mut pm = Pixmap::new((w + 2.0 * margin) as u32, (h + 2.0 * margin) as u32).unwrap();
    let (ox, oy) = (margin, margin);
    let shape = rounded(ox + 0.5, oy + 0.5, w - 1.0, h - 1.0, h / 2.0);
    if pulse > 0.0 {
        let glow = rounded(ox - 2.0 * scale, oy - 2.0 * scale, w + 4.0 * scale, h + 4.0 * scale, h / 2.0 + 2.0 * scale);
        round_stroke(&mut pm, &glow, ACCENT, (150.0 * pulse) as u8, 3.0 * scale);
    }
    fill(&mut pm, &shape, BG, 246);
    round_stroke(&mut pm, &shape, ACCENT, (120.0 + 135.0 * pulse) as u8, 1.1 * scale);
    let mut x = ox + padx;
    glyph(&mut pm, verb, x + icon / 2.0, oy + h / 2.0, icon);
    x += icon + 7.0 * scale;
    let top = oy + (h - fonts.line_height(true, px)) / 2.0;
    fonts.draw(&mut pm, true, px, x, top, word, rgba(ACCENT, 255));
    x += head;
    if !label.is_empty() {
        fonts.draw(&mut pm, false, px, x, top, " · ", rgba(DIM, 255));
        x += dot;
        fonts.draw(&mut pm, false, px, x, top, &label, rgba(TEXT, 255));
        x += text_w;
    }
    if typing {
        let ch = fonts.line_height(false, px) * 0.72;
        fill(&mut pm, &rounded(x + 1.5 * scale, oy + (h - ch) / 2.0, 1.6 * scale, ch, 0.8 * scale), ACCENT, 255);
    }
    ChipLook { pixmap: pm, margin, w, h }
}

// ---- the click ripple --------------------------------------------------------------------------------------

pub const RIPPLE_MS: f32 = 620.0;

pub fn ripple_size(scale: f32) -> u32 { (80.0 * scale).ceil() as u32 }

/// Rings spreading from where Starfall clicked; `ms` since the click. Double-click: two rounds.
pub fn ripple(pm: &mut Pixmap, ms: f32, verb: &str, scale: f32) {
    pm.fill(Color::TRANSPARENT);
    let c = pm.width() as f32 / 2.0;
    let colour = if verb == "right" { [214, 110, 60] } else { DEEP };
    let rounds: &[f32] = if verb == "double" { &[0.0, 150.0] } else { &[0.0] };
    for &start in rounds {
        let flash = (ms - start) / 180.0;
        if (0.0..1.0).contains(&flash) {
            fill(pm, &art::circle(c, c, 7.0 * scale), ACCENT, (170.0 * (1.0 - flash)) as u8);
        }
        for delay in [0.0, 90.0] {
            let k = (ms - start - delay) / 380.0;
            if !(0.0..1.0).contains(&k) { continue; }
            let e = 1.0 - (1.0 - k).powi(3);
            let r = (5.0 + 28.0 * e) * scale;
            let a = (1.0 - k).powf(1.5);
            round_stroke(pm, &art::circle(c, c, r), ACCENT, (110.0 * a) as u8, (6.0 - 3.0 * k) * scale);
            round_stroke(pm, &art::circle(c, c, r), colour, (245.0 * a) as u8, (2.6 - 1.4 * k) * scale);
        }
    }
}

// ---- the engine's drawings ---------------------------------------------------------------------------------

fn num(args: &Value, key: &str) -> Option<f32> {
    args.get(key).and_then(Value::as_f64).map(|v| v as f32).filter(|v| v.is_finite() && v.abs() < 100_000.0)
}

/// A short tag: dark pill, coloured edge, light text.
pub fn tag(fonts: &mut Fonts, text: &str, colour: Rgb, scale: f32) -> Pixmap {
    let (h, padx, px) = (26.0 * scale, 10.0 * scale, 13.0 * scale);
    let text = fit(fonts, true, px, text, 320.0 * scale);
    let w = (fonts.width(true, px, &text) + 2.0 * padx).ceil();
    let mut pm = Pixmap::new(w as u32, h.ceil() as u32).unwrap();
    let shape = rounded(0.5, 0.5, w - 1.0, h - 1.0, h / 2.0);
    fill(&mut pm, &shape, BG, 240);
    round_stroke(&mut pm, &shape, colour, 200, 1.2 * scale);
    fonts.draw(&mut pm, true, px, padx, (h - fonts.line_height(true, px)) / 2.0, &text, rgba(TEXT, 255));
    pm
}

/// A short card of wrapped text (`card X Y "text"`), at most `max_w` wide.
fn text_card(fonts: &mut Fonts, text: &str, colour: Rgb, max_w: f32, scale: f32) -> Pixmap {
    let (px, pad) = (13.5 * scale, 13.0 * scale);
    let lines: Vec<String> = fonts.wrap(false, px, &text.replace("\\n", "\n"), max_w - 2.0 * pad).into_iter().take(14).collect();
    let lh = fonts.line_height(false, px).ceil();
    let widest = lines.iter().map(|l| fonts.width(false, px, l)).fold(0.0, f32::max);
    let (w, h) = ((widest + 2.0 * pad).ceil().max(40.0), (lines.len() as f32 * lh + 2.0 * pad - 4.0 * scale).ceil());
    let mut pm = Pixmap::new(w as u32, h as u32).unwrap();
    let shape = rounded(0.5, 0.5, w - 1.0, h - 1.0, 12.0 * scale);
    fill(&mut pm, &shape, BG, 244);
    round_stroke(&mut pm, &shape, colour, 150, 1.2 * scale);
    for (i, l) in lines.iter().enumerate() {
        fonts.draw(&mut pm, false, px, pad, pad - 2.0 * scale + i as f32 * lh, l, rgba(TEXT, 255));
    }
    pm
}

/// Plain text with a dark halo so it reads on any background.
fn halo_text(fonts: &mut Fonts, text: &str, colour: Rgb, scale: f32) -> Pixmap {
    let px = 16.0 * scale;
    let text = fit(fonts, true, px, text, 600.0 * scale);
    let m = 3.0 * scale;
    let (w, h) = ((fonts.width(true, px, &text) + 2.0 * m).ceil(), (fonts.line_height(true, px) + 2.0 * m).ceil());
    let mut pm = Pixmap::new(w as u32, h as u32).unwrap();
    for (dx, dy) in [(-1.5, 0.0), (1.5, 0.0), (0.0, -1.5), (0.0, 1.5), (-1.1, -1.1), (1.1, 1.1), (-1.1, 1.1), (1.1, -1.1)] {
        fonts.draw(&mut pm, true, px, m + dx * scale, m + dy * scale, &text, rgba(BG, 200));
    }
    fonts.draw(&mut pm, true, px, m, m, &text, rgba(colour, 255));
    pm
}

pub struct Drawn {
    pub pixmap: Pixmap,
    pub x: i32, // its top-left on screen
    pub y: i32,
}

/// One drawing from the engine, in screen pixels. None when the arguments do not make a shape.
pub fn drawing(fonts: &mut Fonts, verb: &str, args: &Value, colour: Rgb, scale: f32) -> Option<Drawn> {
    let g = |k: &str| num(args, k);
    let text = args.get("text").and_then(Value::as_str).unwrap_or("").trim().to_string();
    let main = g("width").map_or(3.0 * scale, |w| w.clamp(1.0, 24.0));
    let glow = main * 3.0;
    let pad = (14.0 * scale).max(glow / 2.0 + 2.0);
    // the shape's box on screen, and a painter given the pixmap and its origin
    let (bounds, label_at): (R, Option<(f32, f32)>) = match verb {
        "box" | "ellipse" => {
            let r = R::xywh(g("x")?, g("y")?, g("w")?.max(2.0), g("h")?.max(2.0));
            (r, Some((r.l, r.t - 32.0 * scale)))
        }
        "circle" => {
            let (x, y, r) = (g("x")?, g("y")?, g("r")?.max(2.0));
            (R::new(x - r, y - r, x + r, y + r), Some((x + r + 8.0 * scale, y - 13.0 * scale)))
        }
        "arrow" | "line" => {
            let (x1, y1, x2, y2) = (g("x1")?, g("y1")?, g("x2")?, g("y2")?);
            (R::new(x1, y1, x2, y2).inflate(10.0 * scale), Some((x1 + 6.0 * scale, y1 - 32.0 * scale)))
        }
        "stroke" => {
            let pts = args.get("points").or_else(|| args.get("pts"))?.as_array()?;
            let mut b: Option<R> = None;
            for p in pts {
                let (x, y) = (p.get(0)?.as_f64()? as f32, p.get(1)?.as_f64()? as f32);
                let r = R::new(x, y, x, y);
                b = Some(b.map_or(r, |b| b.union(&r)));
            }
            (b?, None)
        }
        "step" => {
            let (x, y) = (g("x")?, g("y")?);
            let r = 14.0 * scale;
            (R::new(x - r, y - r, x + r, y + r), Some((x + r + 6.0 * scale, y - 13.0 * scale)))
        }
        "point" => {
            let (x, y) = (g("x")?, g("y")?);
            (R::new(x, y, x, y).inflate(12.0 * scale), Some((x + 16.0 * scale, y - 13.0 * scale)))
        }
        "label" | "card" | "text" => {
            if text.is_empty() { return None; }
            let pm = match verb {
                "label" => tag(fonts, &text, colour, scale),
                "card" => text_card(fonts, &text, colour, g("w").unwrap_or(300.0 * scale).clamp(120.0 * scale, 520.0 * scale), scale),
                _ => halo_text(fonts, &text, colour, scale),
            };
            return Some(Drawn { pixmap: pm, x: g("x")?.round() as i32, y: g("y")?.round() as i32 });
        }
        _ => return None,
    };
    if bounds.w() > 12_000.0 || bounds.h() > 12_000.0 { return None; }
    let tag_pm = if text.is_empty() { None } else { Some(tag(fonts, &text, colour, scale)) };
    let mut all = bounds.inflate(pad);
    if let (Some(t), Some((lx, ly))) = (&tag_pm, label_at) {
        all = all.union(&R::xywh(lx, ly, t.width() as f32, t.height() as f32));
    }
    let (ox, oy) = (all.l.floor(), all.t.floor());
    let mut pm = Pixmap::new(all.w().ceil() as u32 + 1, all.h().ceil() as u32 + 1)?;
    let (l, t, r, b) = (bounds.l - ox, bounds.t - oy, bounds.r - ox, bounds.b - oy);
    match verb {
        "box" => {
            let shape = rounded(l, t, r - l, b - t, 6.0 * scale);
            fill(&mut pm, &shape, colour, 18);
            round_stroke(&mut pm, &shape, colour, 50, glow);
            round_stroke(&mut pm, &shape, colour, 255, main);
        }
        "ellipse" | "circle" => {
            let mut pb = PathBuilder::new();
            pb.push_oval(tiny_skia::Rect::from_ltrb(l, t, r, b)?);
            let shape = pb.finish()?;
            fill(&mut pm, &shape, colour, 18);
            round_stroke(&mut pm, &shape, colour, 50, glow);
            round_stroke(&mut pm, &shape, colour, 255, main);
        }
        "arrow" | "line" => {
            let (x1, y1, x2, y2) = (g("x1")? - ox, g("y1")? - oy, g("x2")? - ox, g("y2")? - oy);
            let len = ((x2 - x1).powi(2) + (y2 - y1).powi(2)).sqrt().max(1.0);
            let (ux, uy) = ((x2 - x1) / len, (y2 - y1) / len);
            let head = if verb == "arrow" { (15.0 * scale).min(len * 0.5) } else { 0.0 };
            let (ex, ey) = (x2 - ux * head * 0.8, y2 - uy * head * 0.8);
            let shaft = line(x1, y1, ex, ey);
            round_stroke(&mut pm, &shaft, colour, 50, glow);
            round_stroke(&mut pm, &shaft, colour, 255, main + 0.5 * scale);
            if head > 0.0 {
                let (px, py) = (-uy, ux);
                let mut pb = PathBuilder::new();
                pb.move_to(x2, y2);
                pb.line_to(x2 - ux * head + px * head * 0.55, y2 - uy * head + py * head * 0.55);
                pb.line_to(x2 - ux * head - px * head * 0.55, y2 - uy * head - py * head * 0.55);
                pb.close();
                let tip = pb.finish()?;
                round_stroke(&mut pm, &tip, colour, 255, 2.0 * scale);
                pm.fill_path(&tip, &art::paint(colour, 255), FillRule::Winding, Transform::identity(), None);
            }
        }
        "stroke" => {
            let pts = args.get("points").or_else(|| args.get("pts"))?.as_array()?;
            let samples: Vec<Sample> = pts.iter().filter_map(|p| {
                Some(Sample { x: p.get(0)?.as_f64()? as f32 - ox, y: p.get(1)?.as_f64()? as f32 - oy, life: 1.0 })
            }).collect();
            let mut pb = PathBuilder::new();
            for (i, (x, y, _)) in smooth(&samples).into_iter().enumerate() {
                if i == 0 { pb.move_to(x, y) } else { pb.line_to(x, y) }
            }
            if let Some(path) = pb.finish() {
                round_stroke(&mut pm, &path, colour, 50, glow);
                round_stroke(&mut pm, &path, colour, 255, main);
            }
        }
        "step" => {
            let (cx, cy) = ((l + r) / 2.0, (t + b) / 2.0);
            let rr = (r - l) / 2.0;
            round_stroke(&mut pm, &art::circle(cx, cy, rr + 2.0 * scale), colour, 70, 3.0 * scale);
            fill(&mut pm, &art::circle(cx, cy, rr), colour, 255);
            let k = args.get("k").or_else(|| args.get("n")).map(|v| match v {
                Value::String(s) => s.clone(),
                other => other.to_string(),
            }).unwrap_or_default();
            let k: String = k.chars().take(3).collect();
            let px = if k.chars().count() > 1 { 13.0 * scale } else { 15.0 * scale };
            let (tw, th) = (fonts.width(true, px, &k), fonts.line_height(true, px));
            fonts.draw(&mut pm, true, px, cx - tw / 2.0, cy - th / 2.0, &k, rgba(BG, 255));
        }
        "point" => {
            let (cx, cy) = ((l + r) / 2.0, (t + b) / 2.0);
            round_stroke(&mut pm, &art::circle(cx, cy, 10.0 * scale), colour, 130, 1.6 * scale);
            fill(&mut pm, &art::circle(cx, cy, 4.5 * scale), colour, 255);
        }
        _ => {}
    }
    if let (Some(tp), Some((lx, ly))) = (tag_pm, label_at) {
        art::layer(&mut pm, &tp, (lx - ox).round() as i32, (ly - oy).round() as i32);
    }
    Some(Drawn { pixmap: pm, x: ox as i32, y: oy as i32 })
}

// ---- the answer card ---------------------------------------------------------------------------------------

#[derive(Clone, Debug)]
pub enum Op {
    Text { x: f32, y: f32, px: f32, bold: bool, rgb: Rgb, text: String },
    Fill { x: f32, y: f32, w: f32, h: f32, r: f32, rgb: Rgb, a: u8 },
    Line { x1: f32, y1: f32, x2: f32, y2: f32, rgb: Rgb, a: u8, w: f32 },
}

#[derive(Clone, Debug, Default)]
pub struct Row {
    pub h: f32,
    pub w: f32, // how far right it reaches (its natural width)
    pub ops: Vec<Op>,
}

#[derive(Debug)]
pub struct AnswerLayout {
    pub w: f32,
    pub h: f32,
    pub rows: Vec<Row>,
    #[cfg_attr(not(test), allow(dead_code))]
    pub truncated: bool,
    pub pad: f32,
}

struct Word { text: String, bold: bool, code: bool, space: bool }

fn words(spans: &[Span]) -> Vec<Word> {
    let mut out = Vec::new();
    let mut space = false; // whitespace came before the next word
    for s in spans {
        let mut cur = String::new();
        for c in s.text.chars() {
            if c.is_whitespace() {
                if !cur.is_empty() {
                    out.push(Word { text: std::mem::take(&mut cur), bold: s.bold, code: s.code, space });
                }
                space = true;
            } else {
                cur.push(c); // with no space before it, it is glued to the previous span: "**x**,"
            }
        }
        if !cur.is_empty() {
            out.push(Word { text: cur, bold: s.bold, code: s.code, space });
            space = false;
        }
    }
    if let Some(first) = out.first_mut() { first.space = false; }
    out
}

/// Lay spans out in lines from x0 to max_x; one row per line.
fn flow(fonts: &Fonts, spans: &[Span], px: f32, x0: f32, max_x: f32, ink: Rgb, scale: f32) -> Vec<Row> {
    let lh = (fonts.line_height(false, px) + 2.0 * scale).ceil();
    let cpad = 3.5 * scale;
    let space_w = fonts.width(false, px, " ");
    let mut rows = vec![Row { h: lh, w: x0, ops: vec![] }];
    let mut x = x0;
    let mut last_code: Option<usize> = None; // index of the open code background in the current row
    for word in words(spans) {
        let pieces: Vec<String> = {
            let full = fonts.width(word.bold, px, &word.text) + if word.code { 2.0 * cpad } else { 0.0 };
            if full <= max_x - x0 { vec![word.text.clone()] } else {
                // too long for any line (a link): break it by characters
                let mut out = vec![String::new()];
                for c in word.text.chars() {
                    let cur = out.last_mut().unwrap();
                    if !cur.is_empty() && fonts.width(word.bold, px, &format!("{cur}{c}")) + 2.0 * cpad > max_x - x0 { out.push(String::new()); }
                    out.last_mut().unwrap().push(c);
                }
                out
            }
        };
        for (pi, piece) in pieces.iter().enumerate() {
            let w = fonts.width(word.bold, px, piece) + if word.code { 2.0 * cpad } else { 0.0 };
            let mut sw = if word.space && pi == 0 { space_w } else { 0.0 };
            if x > x0 && x + sw + w > max_x {
                rows.push(Row { h: lh, w: x0, ops: vec![] });
                x = x0;
                sw = 0.0;
                last_code = None;
            }
            let row = rows.last_mut().unwrap();
            let start = x + sw;
            if word.code {
                let extend = sw > 0.0 && last_code.is_some();
                if extend {
                    if let Some(Op::Fill { x: fx, w: fw, .. }) = row.ops.get_mut(last_code.unwrap()) { *fw = start + w - *fx; }
                } else {
                    row.ops.push(Op::Fill { x: start, y: 1.0 * scale, w, h: lh - 3.0 * scale, r: 4.0 * scale, rgb: CODE_BG, a: 255 });
                    last_code = Some(row.ops.len() - 1);
                }
                row.ops.push(Op::Text { x: start + cpad, y: 0.0, px, bold: word.bold, rgb: ACCENT, text: piece.clone() });
            } else {
                last_code = None;
                let rgb = if word.bold { [255, 250, 244] } else { ink };
                row.ops.push(Op::Text { x: start, y: 0.0, px, bold: word.bold, rgb, text: piece.clone() });
            }
            x = start + w;
            row.w = row.w.max(x);
        }
    }
    rows
}

fn numeric(cell: &str) -> bool {
    let t = cell.trim();
    t.starts_with(|c: char| c.is_ascii_digit() || "₹$€£¥+-−~≈".contains(c)) && t.chars().any(|c| c.is_ascii_digit())
}

fn table(fonts: &Fonts, header: &[String], rows: &[Vec<String>], x0: f32, avail: f32, scale: f32) -> Vec<Row> {
    let px = 13.5 * scale;
    let cx = 10.0 * scale;
    let lh = fonts.line_height(false, px).ceil();
    let rh = (lh + 9.0 * scale).ceil();
    let n = header.len().max(1);
    let mut natural = vec![0.0f32; n];
    for (i, h) in header.iter().enumerate() { natural[i] = natural[i].max(fonts.width(true, px, h) + 2.0 * cx); }
    for row in rows {
        for (i, c) in row.iter().enumerate().take(n) { natural[i] = natural[i].max(fonts.width(false, px, c) + 2.0 * cx); }
    }
    // too wide: the narrow columns keep their width, the wide ones share what is left
    let mut widths = natural.clone();
    if natural.iter().sum::<f32>() > avail {
        let mut left = avail;
        let mut open: Vec<usize> = (0..n).collect();
        loop {
            let share = left / open.len() as f32;
            let (fits, wide): (Vec<usize>, Vec<usize>) = open.iter().partition(|&&i| natural[i] <= share);
            if fits.is_empty() {
                for &i in &wide { widths[i] = share; }
                break;
            }
            for &i in &fits { widths[i] = natural[i]; left -= natural[i]; }
            open = wide;
            if open.is_empty() { break; }
        }
    }
    let right: Vec<bool> = (0..n).map(|i| {
        let body: Vec<&String> = rows.iter().filter_map(|r| r.get(i)).filter(|c| !c.trim().is_empty()).collect();
        !body.is_empty() && body.iter().filter(|c| numeric(c)).count() * 2 > body.len()
    }).collect();
    let total: f32 = widths.iter().sum();
    let mut out = Vec::new();
    let cells = |fonts: &Fonts, row: &[String], bold: bool, rgb: Rgb, ops: &mut Vec<Op>| {
        let mut x = x0;
        for i in 0..n {
            let text = fit(fonts, bold, px, row.get(i).map(String::as_str).unwrap_or(""), widths[i] - 2.0 * cx);
            let tw = fonts.width(bold, px, &text);
            let tx = if right[i] { x + widths[i] - cx - tw } else { x + cx };
            ops.push(Op::Text { x: tx, y: (rh - lh) / 2.0, px, bold, rgb, text });
            x += widths[i];
        }
    };
    let mut head = Row { h: rh, w: x0 + total, ops: vec![] };
    cells(fonts, header, true, MUTED, &mut head.ops);
    head.ops.push(Op::Line { x1: x0, y1: rh - 0.5, x2: x0 + total, y2: rh - 0.5, rgb: [86, 84, 96], a: 255, w: 1.0 * scale });
    out.push(head);
    for (k, r) in rows.iter().enumerate() {
        let mut row = Row { h: rh, w: x0 + total, ops: vec![] };
        if k % 2 == 1 {
            row.ops.push(Op::Fill { x: x0, y: 1.0, w: total, h: rh - 2.0, r: 6.0 * scale, rgb: PANEL, a: 170 });
        }
        cells(fonts, r, false, TEXT, &mut row.ops);
        out.push(row);
    }
    out
}

/// Lay out an answer: sized to its content, at most `max_w` x `max_h`, ending in "…" when cut.
pub fn answer_layout(fonts: &Fonts, text: &str, error: bool, scale: f32, max_h: f32) -> AnswerLayout {
    let text: String = text.chars().take(6000).collect();
    let (pad, max_w, min_w) = (17.0 * scale, 460.0 * scale, 170.0 * scale);
    let (body, h1, h2) = (14.0 * scale, 17.5 * scale, 15.0 * scale);
    let ink = if error { [255, 196, 190] } else { TEXT };
    let (x0, max_x) = (pad, max_w - pad);
    let mut rows: Vec<Row> = Vec::new();
    let spacer = |h: f32| Row { h, w: 0.0, ops: vec![] };
    let blocks = md::parse(&text);
    for (i, block) in blocks.iter().enumerate() {
        let after_gap = i == 0 || blocks[i - 1] == Block::Gap;
        match block {
            Block::Gap => rows.push(spacer(7.0 * scale)),
            Block::Heading(level, spans) => {
                if !after_gap { rows.push(spacer(5.0 * scale)); }
                let (px, rgb) = if *level == 1 { (h1, TEXT) } else { (h2, ACCENT) };
                let bold: Vec<Span> = spans.iter().map(|s| Span { bold: true, ..s.clone() }).collect();
                let mut lines = flow(fonts, &bold, px, x0, max_x, rgb, scale);
                for l in lines.iter_mut() {
                    for op in l.ops.iter_mut() { if let Op::Text { rgb: c, .. } = op { *c = rgb; } }
                }
                rows.extend(lines);
                rows.push(spacer(3.0 * scale));
            }
            Block::Para(spans) => rows.extend(flow(fonts, spans, body, x0, max_x, ink, scale)),
            Block::Code(line) => {
                let px = 13.0 * scale;
                let lh = (fonts.line_height(false, px) + 4.0 * scale).ceil();
                let t = fit(fonts, false, px, line, max_x - x0 - 16.0 * scale);
                rows.push(Row { h: lh, w: max_x, ops: vec![
                    Op::Fill { x: x0, y: 0.0, w: max_x - x0, h: lh, r: 0.0, rgb: CODE_BG, a: 255 },
                    Op::Text { x: x0 + 8.0 * scale, y: 2.0 * scale, px, bold: false, rgb: ACCENT, text: t },
                ]});
            }
            Block::Bullet(level, spans) | Block::Numbered(level, _, spans) => {
                let ind = x0 + *level as f32 * 14.0 * scale;
                let (mark_w, mark) = match block {
                    Block::Numbered(_, m, _) => ((fonts.width(true, body, m) + 6.0 * scale).max(19.0 * scale), Some(m.clone())),
                    _ => (15.0 * scale, None),
                };
                let mut lines = flow(fonts, spans, body, ind + mark_w, max_x, ink, scale);
                if let Some(first) = lines.first_mut() {
                    match mark {
                        Some(m) => first.ops.push(Op::Text { x: ind, y: 0.0, px: body, bold: true, rgb: ACCENT, text: m }),
                        None => {
                            let cy = fonts.line_height(false, body) / 2.0 + 0.5 * scale;
                            first.ops.push(Op::Fill { x: ind + 3.0 * scale, y: cy - 2.6 * scale, w: 5.2 * scale, h: 5.2 * scale, r: 2.6 * scale, rgb: ACCENT, a: 255 });
                        }
                    }
                }
                rows.extend(lines);
                rows.push(spacer(2.0 * scale));
            }
            Block::Table { header, rows: body_rows } => {
                if !after_gap { rows.push(spacer(4.0 * scale)); }
                rows.extend(table(fonts, header, body_rows, x0, max_x - x0, scale));
                rows.push(spacer(4.0 * scale));
            }
        }
    }
    while rows.last().is_some_and(|r| r.ops.is_empty()) { rows.pop(); }
    if rows.is_empty() { rows.push(Row { h: 1.0, w: 0.0, ops: vec![] }); }
    // cut to the height, ending in an ellipsis
    let room = max_h - 2.0 * pad;
    let mut truncated = false;
    let total: f32 = rows.iter().map(|r| r.h).sum();
    if total > room {
        let lh = (fonts.line_height(false, body) + 2.0 * scale).ceil();
        let mut used = 0.0;
        let mut keep = 0;
        for r in &rows {
            if used + r.h > room - lh { break; }
            used += r.h;
            keep += 1;
        }
        rows.truncate(keep.max(1));
        while rows.len() > 1 && rows.last().is_some_and(|r| r.ops.is_empty()) { rows.pop(); }
        rows.push(Row { h: lh, w: x0 + 20.0 * scale, ops: vec![Op::Text { x: x0, y: 0.0, px: body, bold: true, rgb: DIM, text: "…".into() }] });
        truncated = true;
    }
    let natural = rows.iter().map(|r| r.w).fold(0.0, f32::max) + pad;
    let w = natural.clamp(min_w, max_w).ceil();
    let h = (rows.iter().map(|r| r.h).sum::<f32>() + 2.0 * pad - 2.0 * scale).ceil();
    AnswerLayout { w, h, rows, truncated, pad }
}

/// The answer card: dark glass with a warm edge (red for an error) and the star's sparkle in its corner.
pub fn answer_card(fonts: &mut Fonts, text: &str, error: bool, scale: f32, max_h: f32) -> (Pixmap, AnswerLayout) {
    let lay = answer_layout(fonts, text, error, scale, max_h);
    let m = (8.0 * scale).ceil(); // room for the soft shadow
    let (w, h) = (lay.w, lay.h);
    let mut pm = Pixmap::new((w + 2.0 * m) as u32, (h + 2.0 * m) as u32).unwrap();
    let rad = 15.0 * scale;
    for (i, a) in [(3.0, 14u8), (2.0, 20), (1.0, 28)] {
        let d = i * 2.2 * scale;
        fill(&mut pm, &rounded(m - d, m - d + 2.0 * scale, w + 2.0 * d, h + 2.0 * d, rad + d), [0, 0, 0], a);
    }
    let shape = rounded(m + 0.5, m + 0.5, w - 1.0, h - 1.0, rad);
    fill(&mut pm, &shape, BG, 250);
    let edge = if error { BAD } else { ACCENT };
    round_stroke(&mut pm, &shape, edge, if error { 170 } else { 105 }, 1.2 * scale);
    fill(&mut pm, &art::sparkle(m + w - 13.0 * scale, m + 13.0 * scale, 5.0 * scale, 2.6, 0.0), edge, 210);
    let mut y = m + lay.pad - 1.0 * scale;
    for row in &lay.rows {
        for op in &row.ops {
            match op {
                Op::Text { x, y: dy, px, bold, rgb, text } => fonts.draw(&mut pm, *bold, *px, m + x, y + dy, text, rgba(*rgb, 255)),
                Op::Fill { x, y: dy, w, h, r, rgb, a } => {
                    if *r > 0.0 { fill(&mut pm, &rounded(m + x, y + dy, *w, *h, *r), *rgb, *a); }
                    else if let Some(rect) = tiny_skia::Rect::from_xywh(m + x, y + dy, *w, *h) {
                        pm.fill_rect(rect, &art::paint(*rgb, *a), Transform::identity(), None);
                    }
                }
                Op::Line { x1, y1, x2, y2, rgb, a, w } => {
                    round_stroke(&mut pm, &line(m + x1, y + y1, m + x2, y + y2), *rgb, *a, *w);
                }
            }
        }
        y += row.h;
    }
    (pm, lay)
}

/// How long an answer stays: 12 s, plus reading time for each line.
pub fn answer_seconds(lay: &AnswerLayout) -> f32 {
    let lines = lay.rows.iter().filter(|r| !r.ops.is_empty()).count() as f32;
    (12.0 + 1.1 * lines).min(45.0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn colours_parse_with_a_warm_default() {
        assert_eq!(colour(Some("#ff0000")), [255, 0, 0]);
        assert_eq!(colour(Some("bad")), ACCENT);
        assert_eq!(colour(None), ACCENT);
    }

    #[test]
    fn typing_tail_is_capped_with_a_leading_ellipsis() {
        assert_eq!(typing_tail("hello"), "hello");
        let long = "abcdefghij".repeat(6);
        let tail = typing_tail(&long);
        assert!(tail.starts_with('…') && tail.chars().count() == 40 && long.ends_with(&tail[3..]));
    }

    #[test]
    fn chip_is_compact_and_cuts_long_labels() {
        let mut fonts = Fonts::load();
        let short = chip(&mut fonts, "click", "Search box", false, 0.0, 1.0);
        assert!(short.w < 200.0 && short.h == 28.0, "{}", short.w);
        let long = chip(&mut fonts, "click", &"A very long button name ".repeat(8), false, 0.0, 1.0);
        assert!(long.w <= 361.0, "{}", long.w);
        assert_eq!(long.pixmap.width() as f32, long.w + 2.0 * long.margin);
    }

    #[test]
    fn answer_card_sizes_to_its_content() {
        let fonts = Fonts::load();
        let small = answer_layout(&fonts, "Yes.", false, 1.0, 600.0);
        assert!(small.w <= 171.0 && small.h < 70.0, "{} x {}", small.w, small.h);
        let wide = answer_layout(&fonts, &"words that wrap ".repeat(40), false, 1.0, 600.0);
        assert!(wide.w <= 460.0 && wide.w > 400.0 && wide.rows.len() > 3);
        for row in &wide.rows {
            for op in &row.ops {
                if let Op::Text { x, px, bold, text, .. } = op { assert!(x + fonts.width(*bold, *px, text) <= 460.0 - 16.0); }
            }
        }
    }

    #[test]
    fn long_answers_end_with_an_ellipsis() {
        let fonts = Fonts::load();
        let text = (1..80).map(|i| format!("- item {i}")).collect::<Vec<_>>().join("\n");
        let lay = answer_layout(&fonts, &text, false, 1.25, 500.0);
        assert!(lay.truncated && lay.h <= 500.0, "{}", lay.h);
        let last = lay.rows.last().unwrap();
        assert!(matches!(&last.ops[0], Op::Text { text, .. } if text == "…"));
    }

    #[test]
    fn tables_fit_and_right_align_prices() {
        let fonts = Fonts::load();
        let text = "| Store | Price |\n|---|---|\n| Amazon | ₹24,900 |\n| Flipkart | ₹23,499 |\n| Croma | ₹25,990 |";
        let lay = answer_layout(&fonts, text, false, 1.0, 600.0);
        assert_eq!(lay.rows.len(), 4, "a header and three rows");
        let price_x: Vec<f32> = lay.rows[1..].iter().map(|r| {
            r.ops.iter().filter_map(|o| match o { Op::Text { x, text, px, bold, .. } if text.starts_with('₹') => Some(x + fonts.width(*bold, *px, text)), _ => None }).next().unwrap()
        }).collect();
        assert!(price_x.windows(2).all(|p| (p[0] - p[1]).abs() < 0.5), "prices end at the same x: {price_x:?}");
        let many = format!("| {} |\n| {} |", vec!["a long header"; 9].join(" | "), vec!["some cell text"; 9].join(" | "));
        let lay = answer_layout(&fonts, &many, false, 1.0, 600.0);
        assert!(lay.w <= 460.0 && lay.rows.iter().all(|r| r.w <= 460.0 - 17.0 + 0.5));
    }

    #[test]
    fn drawings_make_shapes_where_asked() {
        let mut fonts = Fonts::load();
        let args = serde_json::json!({"x": 100, "y": 200, "w": 300, "h": 80, "text": "Price"});
        let d = drawing(&mut fonts, "box", &args, ACCENT, 1.0).unwrap();
        assert!(d.x <= 100 && d.y <= 200 - 32 && d.x + d.pixmap.width() as i32 >= 400);
        assert!(drawing(&mut fonts, "box", &serde_json::json!({"x": 1}), ACCENT, 1.0).is_none(), "missing args");
        assert!(drawing(&mut fonts, "zigzag", &args, ACCENT, 1.0).is_none());
        let stroke = serde_json::json!({"points": [[10, 10], [50, 40], [90, 10]]});
        assert!(drawing(&mut fonts, "stroke", &stroke, ACCENT, 1.0).is_some());
        let step = serde_json::json!({"x": 10, "y": 10, "k": 3});
        assert!(drawing(&mut fonts, "step", &step, ACCENT, 1.0).is_some());
    }

    #[test]
    fn trail_pieces_meet_and_cover_their_stretch() {
        let first = trail_piece((0.0, 0.0), (0.0, 0.0), (80.0, 30.0), None, 0, 1.0).unwrap();
        let second = trail_piece((0.0, 0.0), (80.0, 30.0), (170.0, 40.0), Some(first.normal), 1, 1.0).unwrap();
        for (p, (x, y)) in [(&first, (80.0, 30.0)), (&second, (80.0, 30.0)), (&second, (170.0, 40.0))] {
            let inside = x >= p.x as f32 && y >= p.y as f32 && x < (p.x + p.pixmap.width() as i32) as f32
                && y < (p.y + p.pixmap.height() as i32) as f32;
            assert!(inside, "({x}, {y}) inside its piece");
        }
        assert!(first.pixmap.width() < 200 && first.pixmap.height() < 120, "a piece is small");
        assert!(trail_piece((0.0, 0.0), (5.0, 5.0), (5.1, 5.0), None, 2, 1.0).is_none(), "no motion, no piece");
        assert_eq!(trail_alpha(0.0, 0.35), 255);
        assert_eq!(trail_alpha(0.35, 0.35), 0);
        assert!(smooth(&[Sample { x: 0.0, y: 0.0, life: 1.0 }, Sample { x: 90.0, y: 0.0, life: 1.0 }]).len() > 2);
    }
}
