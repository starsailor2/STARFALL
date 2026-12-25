//! The pilot layer: what you see while Starfall works the real pointer. A falling-star trail behind the pointer
//! while Starfall moves it, a lock-on marker with a chip naming the next action, a ripple where it clicks, the
//! typed text appearing in the chip, the engine's drawings, and answer cards anywhere on screen.
//!
//! Cheap by design: every piece is its own click-through layered window sized to what it shows. Only the trail,
//! the ripple and the marker while it settles are redrawn per frame; fades move or dim a window without sending
//! its pixels again; nothing is shown, drawn or timed when nothing is happening.
use std::collections::VecDeque;
use std::time::{Duration, Instant};

use serde_json::{Value, json};
use tiny_skia::Pixmap;

use crate::geom::{self, Monitor, R, Side};
use crate::ink;
use crate::text::Fonts;
use crate::win::{Layer, Which};

const TRAIL_LIFE: f32 = 0.35; // seconds a trail sample lasts
const AFTER_GLIDE: f32 = 0.15; // keep sampling a little after the glide should have ended
const SETTLE: f32 = 0.28; // the marker closing in
const FADE_IN: f32 = 0.16;
const FADE_OUT: f32 = 0.25;
const PULSE: f32 = 0.30;
const AIM_IDLE: f32 = 9.0; // an aim nobody follows up fades by itself
const DRAWING_S: f32 = 6.0;
const MAX_DRAWINGS: usize = 32;
const TRAIL_POOL: usize = 28; // pieces alive at once: 0.35 s at 60 fps, and some room

fn secs(d: Duration) -> f32 { d.as_secs_f32() }

fn ease(k: f32) -> f32 {
    let k = k.clamp(0.0, 1.0);
    k * k * (3.0 - 2.0 * k)
}

fn point(v: Option<&Value>) -> Option<(f32, f32)> {
    let a = v?.as_array()?;
    let (x, y) = (a.first()?.as_f64()? as f32, a.get(1)?.as_f64()? as f32);
    (x.is_finite() && y.is_finite()).then_some((x, y))
}

fn rect(v: Option<&Value>) -> Option<R> {
    let a = v?.as_array()?;
    let n: Vec<f32> = a.iter().filter_map(Value::as_f64).map(|v| v as f32).collect();
    (n.len() == 4 && n.iter().all(|v| v.is_finite()) && n[2] > n[0] && n[3] > n[1]).then(|| R::new(n[0], n[1], n[2], n[3]))
}

fn new_layer() -> Layer { Layer::new(Which::Pilot, true) }

/// Fading in, steady, or fading out by a given moment: the window's opacity (0..255) and whether it is gone.
fn opacity(born: Instant, ending: Option<Instant>, now: Instant, full: f32) -> (u8, bool) {
    let mut a = full * ease(secs(now.saturating_duration_since(born)) / FADE_IN);
    if let Some(end) = ending {
        let k = secs(now.saturating_duration_since(end)) / FADE_OUT;
        if k >= 1.0 { return (0, true); }
        a *= 1.0 - ease(k);
    }
    (a.round() as u8, false)
}

struct Trail {
    last: (f32, f32),          // the pointer at the last piece
    before: (f32, f32),        // and the point before it, for the curve
    normal: Option<(f32, f32)>, // across the path where the last piece ended
    sample_until: Instant,
    to: (f32, f32),
    seq: u32,
    arrived: u32,
    pieces: VecDeque<(Layer, Instant)>,
}

struct Typing {
    target: Vec<char>,
    shown: usize,
    last_step: Instant,
}

struct Aim {
    at: (f32, f32),
    rect: Option<R>,
    marker: bool, // false: a chip alone (typing with nothing aimed at)
    verb: String,
    label: String,
    monitor: Monitor,
    born: Instant,
    touched: Instant,
    settled: bool,
    side: Option<Side>,
    corners: [(f32, f32); 4], // where each bracket's corner is inside its picture
    chip_xy: (i32, i32),
    typing: Option<Typing>,
    pulse: Option<Instant>,
    ending: Option<Instant>,
}

struct Ripple {
    at: (f32, f32),
    verb: String,
    born: Instant,
    scale: f32,
    pixmap: Pixmap,
}

struct Drawing {
    id: Option<String>,
    layer: Layer,
    born: Instant,
    keep: bool,
    ending: Option<Instant>,
}

struct Answer {
    id: String,
    at: Option<(f32, f32)>,
    born: Instant,
    until: Option<Instant>,
    ending: Option<Instant>,
}

pub struct Pilot {
    trail: Option<Trail>,
    trail_pool: Vec<Layer>,
    aim: Option<Aim>,
    bracket_layers: Vec<Layer>,
    ring_layer: Option<Layer>,
    ring_pixmap: Option<Pixmap>,
    chip_layer: Option<Layer>,
    chip_text: String,
    ripple: Option<Ripple>,
    ripple_layer: Option<Layer>,
    drawings: Vec<Drawing>,
    pool: Vec<Layer>,
    answer: Option<Answer>,
    answer_layer: Option<Layer>,
    // a glide played without the real pointer (`pilot_demo`: tests and demos; the mouse never moves)
    demo: Option<((f32, f32), (f32, f32), Instant, f32)>,
    // per-frame cost while it animates, for the status reply
    work_s: f64,
    work_max: f64,
    work_frames: u32,
}

impl Pilot {
    pub fn new() -> Pilot {
        Pilot {
            trail: None, trail_pool: Vec::new(), aim: None, bracket_layers: Vec::new(), ring_layer: None, ring_pixmap: None,
            chip_layer: None, chip_text: String::new(),
            ripple: None, ripple_layer: None, drawings: Vec::new(), pool: Vec::new(), answer: None, answer_layer: None,
            demo: None, work_s: 0.0, work_max: 0.0, work_frames: 0,
        }
    }

    /// The brain's pilot messages. `cursor` is where the real pointer is; `beside_star` places a box of the given
    /// size where the note goes. Returns false when the message is not the pilot's.
    pub fn message(&mut self, kind: &str, m: &Value, fonts: &mut Fonts, cursor: (i32, i32),
                   beside_star: &dyn Fn(i32, i32) -> (i32, i32)) -> bool {
        let now = Instant::now();
        let s = |key: &str| m.get(key).and_then(Value::as_str).unwrap_or("").to_string();
        match kind {
            "glide" => {
                let Some(to) = point(m.get("to")) else { return true };
                let ms = m.get("ms").and_then(Value::as_f64).unwrap_or(450.0).clamp(0.0, 3000.0) as f32;
                let until = now + Duration::from_secs_f32(ms / 1000.0 + AFTER_GLIDE);
                let c = (cursor.0 as f32, cursor.1 as f32);
                let trail = self.trail.get_or_insert_with(|| Trail {
                    last: c, before: c, normal: None, sample_until: now, to, seq: 0, arrived: 0, pieces: VecDeque::new(),
                });
                if now >= trail.sample_until { (trail.last, trail.before, trail.normal) = (c, c, None); }
                trail.sample_until = until;
                trail.to = to;
                trail.arrived = 0;
                if let Some(aim) = &mut self.aim { aim.touched = now; }
            }
            "aim" => {
                let at = point(m.get("at"));
                let rect = rect(m.get("rect"));
                let Some(at) = at.or(rect.map(|r| ((r.l + r.r) / 2.0, (r.t + r.b) / 2.0))) else { return true };
                let verb = s("verb");
                let label = s("label").trim().to_string();
                self.warm();
                self.set_aim(fonts, at, rect, true, if verb.is_empty() { "click".into() } else { verb }, label, now);
            }
            "act" => {
                let verb = s("verb");
                if let Some(at) = point(m.get("at")).filter(|_| matches!(verb.as_str(), "click" | "double" | "right")) {
                    let scale = geom::monitor_at(at.0, at.1).scale;
                    let size = ink::ripple_size(scale);
                    self.ripple = Some(Ripple { at, verb: verb.clone(), born: now, scale, pixmap: Pixmap::new(size, size).unwrap() });
                }
                if let Some(aim) = &mut self.aim {
                    if aim.ending.is_none() {
                        aim.pulse = Some(now);
                        aim.touched = now;
                    }
                }
            }
            "typing" => {
                let text = s("text");
                if self.aim.as_ref().is_none_or(|a| a.ending.is_some()) {
                    let at = (cursor.0 as f32, cursor.1 as f32);
                    self.set_aim(fonts, at, None, false, "type".into(), String::new(), now);
                }
                let aim = self.aim.as_mut().unwrap();
                aim.verb = "type".into();
                aim.touched = now;
                let target: Vec<char> = text.chars().collect();
                let shown = match &aim.typing {
                    // more of the same text: carry on from what is shown; anything else starts over
                    Some(t) if target.starts_with(&t.target[..t.shown.min(t.target.len())]) => t.shown,
                    _ => 0,
                };
                aim.typing = Some(Typing { target, shown, last_step: now - Duration::from_millis(100) });
                self.draw_chip(fonts, now);
            }
            "pilot_demo" => {
                // a glide like desktop/worker.py's, played on a pretend pointer: the trail draws, the mouse stays put
                let (Some(from), Some(to)) = (point(m.get("from")), point(m.get("to"))) else { return true };
                let ms = m.get("ms").and_then(Value::as_f64).unwrap_or(450.0).clamp(50.0, 3000.0) as f32;
                self.demo = Some((from, to, now, ms / 1000.0));
                self.trail = None;
                self.warm();
                let glide = json!({"to": [to.0, to.1], "ms": ms});
                return self.message("glide", &glide, fonts, (from.0 as i32, from.1 as i32), beside_star);
            }
            "pilot_end" => {
                if let Some(aim) = &mut self.aim { if aim.ending.is_none() { aim.ending = Some(now); } }
                if let Some(trail) = &mut self.trail { trail.sample_until = trail.sample_until.min(now); }
            }
            "draw" => self.draw(fonts, m, now),
            "answer" => {
                let id = s("id");
                let text = s("text");
                let error = s("kind") == "error";
                let keep = m.get("keep").and_then(Value::as_bool).unwrap_or(false);
                let at = point(m.get("at"));
                let anchor = at.unwrap_or((cursor.0 as f32, cursor.1 as f32));
                let mon = geom::monitor_at(anchor.0, anchor.1);
                let scale = mon.scale;
                let max_h = (560.0 * scale).min(mon.work.h() * 0.78);
                let (pm, lay) = ink::answer_card(fonts, &text, error, scale, max_h);
                let margin = (pm.width() as f32 - lay.w) / 2.0;
                let (x, y) = match at {
                    Some(at) => {
                        let (x, y) = geom::place_card(lay.w, lay.h, at, mon.work, scale);
                        ((x - margin).round() as i32, (y - margin).round() as i32)
                    }
                    None => {
                        let (x, y) = beside_star(lay.w as i32, lay.h as i32);
                        (x - margin as i32, y - margin as i32)
                    }
                };
                // the same id again (the answer still streaming in): update that card where it is
                let same = self.answer.as_ref().filter(|a| a.id == id && a.ending.is_none() && a.at == at);
                let born = same.map_or(now, |a| a.born);
                let layer = self.answer_layer.get_or_insert_with(new_layer);
                let (x, y) = match same {
                    Some(_) if layer.visible => {
                        let (cx, cy) = geom::clamp(layer.x as f32 + margin, layer.y as f32 + margin, lay.w, lay.h, mon.work);
                        ((cx - margin).round() as i32, (cy - margin).round() as i32)
                    }
                    _ => (x, y),
                };
                let alpha = if same.is_some() && layer.visible { layer.alpha } else { 0 };
                layer.set(&pm);
                layer.place(x, y, alpha);
                let seconds = m.get("seconds").and_then(Value::as_f64).map(|v| v as f32)
                    .filter(|v| v.is_finite() && *v > 0.0).unwrap_or_else(|| ink::answer_seconds(&lay)).min(600.0);
                let until = (!keep).then(|| now + Duration::from_secs_f32(seconds));
                self.answer = Some(Answer { id, at, born, until, ending: None });
            }
            "answer_hide" => {
                let id = s("id");
                if let Some(a) = &mut self.answer {
                    if (id.is_empty() || a.id == id) && a.ending.is_none() { a.ending = Some(now); }
                }
            }
            _ => return false,
        }
        true
    }

    /// Make the trail's windows before the glide that follows an aim, so no frame waits for a new window.
    fn warm(&mut self) {
        while self.trail_pool.len() < TRAIL_POOL { self.trail_pool.push(new_layer()); }
    }

    fn set_aim(&mut self, fonts: &mut Fonts, at: (f32, f32), rect: Option<R>, marker: bool, verb: String, label: String,
               now: Instant) {
        let monitor = geom::monitor_at(at.0, at.1);
        let scale = monitor.scale;
        let mut corners = [(0.0, 0.0); 4];
        match (marker, rect) {
            (true, Some(r)) => {
                // four small brackets; closing in on the target only moves their windows
                if let Some(l) = &mut self.ring_layer { l.release(); }
                let len = ink::bracket_len(r, scale);
                while self.bracket_layers.len() < 4 { self.bracket_layers.push(new_layer()); }
                for (i, layer) in self.bracket_layers.iter_mut().enumerate() {
                    let (pm, corner) = ink::bracket(i, len, scale);
                    layer.hide();
                    layer.set(&pm);
                    corners[i] = corner;
                }
            }
            (true, None) => {
                for l in &mut self.bracket_layers { l.release(); }
                let size = ink::ring_size(scale);
                if self.ring_pixmap.as_ref().is_none_or(|p| p.width() != size) { self.ring_pixmap = Pixmap::new(size, size); }
            }
            _ => {
                for l in &mut self.bracket_layers { l.release(); }
                if let Some(l) = &mut self.ring_layer { l.release(); }
            }
        }
        self.aim = Some(Aim {
            at, rect, marker, verb, label, monitor, born: now, touched: now, settled: !marker, side: None,
            corners, chip_xy: (0, 0), typing: None, pulse: None, ending: None,
        });
        self.draw_chip(fonts, now);
    }

    /// Draw the chip for the current aim and put it beside the target.
    fn draw_chip(&mut self, fonts: &mut Fonts, now: Instant) {
        let Some(aim) = &mut self.aim else { return };
        let scale = aim.monitor.scale;
        let pulse = aim.pulse.map_or(0.0, |p| {
            let k = secs(now.saturating_duration_since(p)) / PULSE;
            if k < 1.0 { (k * std::f32::consts::PI).sin() } else { 0.0 }
        });
        let (label, typing) = match &aim.typing {
            Some(t) => (ink::typing_tail(&t.target[..t.shown].iter().collect::<String>()), true),
            None => (aim.label.clone(), false),
        };
        let look = ink::chip(fonts, &aim.verb, &label, typing, pulse, scale);
        let target = match (aim.rect, aim.marker) {
            (Some(r), _) => r,
            (None, true) => R::new(aim.at.0, aim.at.1, aim.at.0, aim.at.1).inflate(16.0 * scale),
            (None, false) => R::new(aim.at.0, aim.at.1, aim.at.0, aim.at.1),
        };
        let pointer = geom::pointer_box(aim.at.0, aim.at.1, scale);
        let (x, y, side) = geom::place_chip(look.w, look.h, target, pointer, aim.monitor.work, scale, aim.side);
        aim.side = Some(side);
        aim.chip_xy = ((x - look.margin).round() as i32, (y - look.margin).round() as i32);
        self.chip_text = format!("{} · {}", ink::verb_word(&aim.verb), label).trim_end_matches(" · ").to_string();
        let layer = self.chip_layer.get_or_insert_with(new_layer);
        let alpha = if layer.visible { layer.alpha } else { 0 };
        layer.set(&look.pixmap);
        layer.place(aim.chip_xy.0, aim.chip_xy.1, alpha);
    }

    fn draw(&mut self, fonts: &mut Fonts, m: &Value, now: Instant) {
        let verb = m.get("verb").and_then(Value::as_str).unwrap_or("");
        let verb = match verb.strip_prefix("el_").unwrap_or(verb) { "highlight" => "box", v => v };
        let args = m.get("args").cloned().unwrap_or(json!({}));
        let id = m.get("id").and_then(Value::as_str).map(String::from)
            .or_else(|| args.get("id").and_then(Value::as_str).map(String::from));
        match verb {
            "clear" => {
                for d in &mut self.drawings { if d.ending.is_none() { d.ending = Some(now); } }
                return;
            }
            "erase" => {
                // by id, or everything drawn over a rectangle
                let num = |k: &str| args.get(k).and_then(Value::as_f64).map(|v| v as f32);
                let area = match (num("x"), num("y"), num("w"), num("h")) {
                    (Some(x), Some(y), Some(w), Some(h)) => Some(R::xywh(x, y, w.max(1.0), h.max(1.0))),
                    _ => None,
                };
                for d in &mut self.drawings {
                    let hit = (d.id.is_some() && d.id == id)
                        || area.is_some_and(|a| a.overlap(&R::xywh(d.layer.x as f32, d.layer.y as f32, d.layer.w as f32, d.layer.h as f32)) > 0.0);
                    if hit && d.ending.is_none() { d.ending = Some(now); }
                }
                return;
            }
            _ => {}
        }
        let colour = ink::colour(m.get("color").and_then(Value::as_str));
        let anchor = ["x", "x1"].iter().find_map(|k| args.get(*k).and_then(Value::as_f64))
            .zip(["y", "y1"].iter().find_map(|k| args.get(*k).and_then(Value::as_f64)))
            .or_else(|| point(args.get("points").and_then(|p| p.get(0))).map(|(x, y)| (x as f64, y as f64)))
            .unwrap_or((0.0, 0.0));
        let scale = geom::monitor_at(anchor.0 as f32, anchor.1 as f32).scale;
        let Some(drawn) = ink::drawing(fonts, verb, &args, colour, scale) else { return };
        if id.is_some() {
            // the same id: the new one replaces the old at once
            let (old, keep): (Vec<Drawing>, Vec<Drawing>) = self.drawings.drain(..).partition(|d| d.id == id);
            self.drawings = keep;
            for mut d in old { d.layer.release(); self.pool.push(d.layer); }
        }
        if self.drawings.len() >= MAX_DRAWINGS {
            let mut d = self.drawings.remove(0);
            d.layer.release();
            self.pool.push(d.layer);
        }
        let mut layer = self.pool.pop().unwrap_or_else(new_layer);
        layer.set(&drawn.pixmap);
        layer.place(drawn.x, drawn.y, 0);
        let keep = m.get("keep").and_then(Value::as_bool).unwrap_or(false);
        self.drawings.push(Drawing { id, layer, born: now, keep, ending: None });
    }

    /// One frame. Returns true while anything moves (the loop then runs at the screen's refresh).
    pub fn tick(&mut self, fonts: &mut Fonts, now: Instant, cursor: (i32, i32)) -> bool {
        let started = Instant::now();
        let cursor = match self.demo {
            Some((from, to, t0, dur)) => {
                let t = secs(now.saturating_duration_since(t0));
                if t > dur + 0.2 { self.demo = None; }
                let k = ease(t / dur);
                let d = (to.0 - from.0).hypot(to.1 - from.1).max(1.0);
                let bend = (d * 0.08).min(60.0) * (std::f32::consts::PI * k).sin();
                let (nx, ny) = (-(to.1 - from.1) / d, (to.0 - from.0) / d);
                ((from.0 + (to.0 - from.0) * k + nx * bend) as i32, (from.1 + (to.1 - from.1) * k + ny * bend) as i32)
            }
            None => cursor,
        };
        let mut moving = false;
        moving |= self.tick_trail(now, cursor) || self.demo.is_some();
        moving |= self.tick_aim(fonts, now);
        moving |= self.tick_ripple(now);
        // drawings: fade in, wait, fade out
        let mut gone = Vec::new();
        for (i, d) in self.drawings.iter_mut().enumerate() {
            if !d.keep && d.ending.is_none() && secs(now.saturating_duration_since(d.born)) > DRAWING_S {
                d.ending = Some(now);
            }
            let (a, done) = opacity(d.born, d.ending, now, 255.0);
            if done { gone.push(i); continue; }
            if a != d.layer.alpha { d.layer.shift(d.layer.x, d.layer.y, a); }
            moving |= a < 255 || d.ending.is_some();
        }
        for i in gone.into_iter().rev() {
            let mut d = self.drawings.remove(i);
            d.layer.release();
            self.pool.push(d.layer);
        }
        if let Some(a) = &mut self.answer {
            if a.ending.is_none() && a.until.is_some_and(|u| now > u) { a.ending = Some(now); }
            let (alpha, done) = opacity(a.born, a.ending, now, 255.0);
            let layer = self.answer_layer.as_mut().unwrap();
            if done {
                layer.release();
                self.answer = None;
            } else {
                layer.shift(layer.x, layer.y, alpha);
                moving |= alpha < 255 || a.ending.is_some();
            }
        }
        if moving {
            let spent = started.elapsed().as_secs_f64();
            self.work_s += spent;
            self.work_max = self.work_max.max(spent);
            self.work_frames += 1;
        }
        moving
    }

    fn tick_trail(&mut self, now: Instant, cursor: (i32, i32)) -> bool {
        let Some(trail) = &mut self.trail else { return false };
        let c = (cursor.0 as f32, cursor.1 as f32);
        if now < trail.sample_until {
            let (dx, dy) = (c.0 - trail.last.0, c.1 - trail.last.1);
            let far = dx.hypot(dy);
            if far > 700.0 {
                (trail.last, trail.before, trail.normal) = (c, c, None); // the pointer jumped: no streak across the screen
            } else if far >= 1.5 {
                trail.seq += 1;
                let scale = geom::monitor_at(c.0, c.1).scale;
                if let Some(piece) = ink::trail_piece(trail.before, trail.last, c, trail.normal, trail.seq, scale) {
                    let mut layer = self.trail_pool.pop().unwrap_or_else(new_layer);
                    layer.set(&piece.pixmap);
                    layer.place_quiet(piece.x, piece.y, 255);
                    trail.pieces.push_back((layer, now));
                    trail.normal = Some(piece.normal);
                }
                (trail.before, trail.last) = (trail.last, c);
            }
            // there: once the pointer rests on the target, what moves it next is you, not Starfall
            if (c.0 - trail.to.0).abs() <= 2.5 && (c.1 - trail.to.1).abs() <= 2.5 {
                trail.arrived += 1;
                if trail.arrived >= 2 { trail.sample_until = now; }
            }
        }
        // older pieces only dim (no pixels are sent again), then go back to the pool
        while let Some((_, born)) = trail.pieces.front() {
            if secs(now.saturating_duration_since(*born)) < TRAIL_LIFE { break; }
            // spent: invisible but still shown, so the next piece reuses it without showing a window again
            let (mut layer, _) = trail.pieces.pop_front().unwrap();
            layer.shift(layer.x, layer.y, 0);
            self.trail_pool.push(layer);
        }
        for (layer, born) in trail.pieces.iter_mut() {
            // dim in steps the eye cannot tell apart from a smooth fade: far fewer window updates per frame
            let a = ink::trail_alpha(secs(now.saturating_duration_since(*born)), TRAIL_LIFE);
            if layer.alpha.abs_diff(a) >= 14 || a < 14 { layer.shift(layer.x, layer.y, a); }
        }
        if trail.pieces.is_empty() && now >= trail.sample_until {
            self.trail = None;
            for layer in self.trail_pool.iter_mut() { layer.hide(); } // nothing shown while idle
            // keep the pool's windows and their small bitmaps (about 2 MB in all) for the next glide
            self.trail_pool.truncate(TRAIL_POOL);
            return false;
        }
        true
    }

    fn tick_aim(&mut self, fonts: &mut Fonts, now: Instant) -> bool {
        let Some(aim) = &mut self.aim else { return false };
        if aim.ending.is_none() && secs(now.saturating_duration_since(aim.touched)) > AIM_IDLE {
            aim.ending = Some(now);
        }
        let (alpha, done) = opacity(aim.born, aim.ending, now, 255.0);
        if done {
            for l in [&mut self.ring_layer, &mut self.chip_layer].into_iter().flatten() { l.release(); }
            for l in &mut self.bracket_layers { l.release(); }
            self.aim = None;
            self.chip_text.clear();
            return false;
        }
        let mut moving = alpha < 255 || aim.ending.is_some();
        // the marker closes in, then stays as it is
        let k = secs(now.saturating_duration_since(aim.born)) / SETTLE;
        let scale = aim.monitor.scale;
        if aim.marker && (!aim.settled || aim.ending.is_some()) {
            let lit = (255.0 * (1.0 - (1.0 - k.clamp(0.0, 1.0)).powi(2))) as u8;
            match aim.rect {
                Some(r) => {
                    let b = ink::bracket_box(r, k, scale);
                    for (i, layer) in self.bracket_layers.iter_mut().enumerate() {
                        let (cx, cy) = [(b.l, b.t), (b.r, b.t), (b.r, b.b), (b.l, b.b)][i];
                        let (vx, vy) = aim.corners[i];
                        layer.shift((cx - vx).round() as i32, (cy - vy).round() as i32, lit.min(alpha));
                    }
                }
                None => {
                    if let Some(pm) = &mut self.ring_pixmap {
                        let layer = self.ring_layer.get_or_insert_with(new_layer);
                        if !aim.settled { ink::ring(pm, k, scale); layer.set(pm); }
                        let half = pm.width() as f32 / 2.0;
                        layer.place((aim.at.0 - half).round() as i32, (aim.at.1 - half).round() as i32, alpha);
                    }
                }
            }
            if k >= 1.0 { aim.settled = true; } else { moving = true; }
        }
        // the typed text appears a few letters at a time
        let mut redraw = false;
        if let Some(t) = &mut aim.typing {
            if t.shown < t.target.len() {
                let behind = t.target.len() - t.shown;
                if now.saturating_duration_since(t.last_step) >= Duration::from_millis(28) {
                    t.shown += if behind > 16 { behind / 4 } else { 1 };
                    t.last_step = now;
                    redraw = true;
                }
                moving = true;
            }
        }
        if let Some(p) = aim.pulse {
            if secs(now.saturating_duration_since(p)) < PULSE { redraw = true; moving = true; } else {
                aim.pulse = None;
                redraw = true; // back to rest
            }
        }
        if redraw && aim.ending.is_none() { self.draw_chip(fonts, now); }
        if let Some(l) = &mut self.chip_layer {
            if l.alpha != alpha { l.shift(l.x, l.y, alpha); }
        }
        moving
    }

    fn tick_ripple(&mut self, now: Instant) -> bool {
        let Some(r) = &mut self.ripple else { return false };
        let ms = secs(now.saturating_duration_since(r.born)) * 1000.0;
        let layer = self.ripple_layer.get_or_insert_with(new_layer);
        if ms >= ink::RIPPLE_MS * if r.verb == "double" { 1.0 } else { 0.8 } {
            layer.release();
            self.ripple = None;
            return false;
        }
        ink::ripple(&mut r.pixmap, ms, &r.verb, r.scale);
        let half = r.pixmap.width() as f32 / 2.0;
        layer.show(&r.pixmap, (r.at.0 - half).round() as i32, (r.at.1 - half).round() as i32, 255);
        true
    }

    /// Stay above other topmost windows that came up later.
    pub fn raise(&self) {
        if let Some(t) = &self.trail { for (l, _) in &t.pieces { l.raise(); } }
        for l in [&self.ring_layer, &self.chip_layer, &self.ripple_layer, &self.answer_layer]
            .into_iter().flatten() { l.raise(); }
        for l in &self.bracket_layers { l.raise(); }
        for d in &self.drawings { d.layer.raise(); }
    }

    /// The session closed: everything fades out (a click still finishes its ripple).
    pub fn fade_all(&mut self) {
        let now = Instant::now();
        if let Some(t) = &mut self.trail { t.sample_until = t.sample_until.min(now); }
        if let Some(a) = &mut self.aim { a.ending.get_or_insert(now); }
        if let Some(a) = &mut self.answer { a.ending.get_or_insert(now); }
        for d in &mut self.drawings { d.ending.get_or_insert(now); }
    }

    /// What the pilot layer shows, for the status reply; reading it resets the frame-cost figures.
    pub fn status(&mut self) -> Value {
        let visible = self.trail.as_ref().map_or(0, |t| t.pieces.iter().filter(|(l, _)| l.visible).count())
            + [&self.ring_layer, &self.chip_layer, &self.ripple_layer, &self.answer_layer]
            .into_iter().flatten().filter(|l| l.visible).count()
            + self.bracket_layers.iter().filter(|l| l.visible).count()
            + self.drawings.iter().filter(|d| d.layer.visible).count();
        let avg = if self.work_frames > 0 { self.work_s / self.work_frames as f64 * 1000.0 } else { 0.0 };
        let out = json!({
            "trail": self.trail.is_some(),
            "trail_pieces": self.trail.as_ref().map_or(0, |t| t.pieces.len()),
            "aim": self.aim.as_ref().filter(|a| a.ending.is_none()).map(|a| json!({
                "at": [a.at.0, a.at.1], "rect": a.rect.map(|r| [r.l, r.t, r.r, r.b]), "verb": a.verb, "chip": a.chip_xy,
            })),
            "chip": if self.chip_text.is_empty() { None } else { Some(self.chip_text.clone()) },
            "chip_box": self.chip_layer.as_ref().filter(|l| l.visible).map(|l| [l.x, l.y, l.w, l.h]),
            "ripple": self.ripple.is_some(),
            "drawings": self.drawings.iter().filter(|d| d.ending.is_none()).map(|d| d.id.clone()).collect::<Vec<_>>(),
            "answer": self.answer.as_ref().filter(|a| a.ending.is_none()).map(|a| a.id.clone()),
            "answer_box": self.answer_layer.as_ref().filter(|l| l.visible).map(|l| [l.x, l.y, l.w, l.h]),
            "windows": visible,
            "frame_ms": [(avg * 1000.0).round() / 1000.0, (self.work_max * 1e6).round() / 1000.0, self.work_frames],
        });
        self.work_s = 0.0;
        self.work_max = 0.0;
        self.work_frames = 0;
        out
    }
}
