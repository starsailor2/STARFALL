//! `starfall-face --render <folder>`: draws every piece of artwork to PNG files, for a look without a screen,
//! and prints how long one floating-star frame and each pilot-layer frame take to draw.
use std::path::Path;
use std::time::Instant;

use tiny_skia::{Pixmap, PathBuilder};

use crate::art::{self, Button, Side, State};
use crate::geom::{self, R};
use crate::ink;
use crate::text::Fonts;

pub fn run(folder: &Path) -> std::io::Result<()> {
    std::fs::create_dir_all(folder)?;
    let mut fonts = Fonts::load();
    let save = |pm: &tiny_skia::Pixmap, name: &str| pm.save_png(folder.join(name)).expect("png");
    for (state, voice, step) in [
        (State::Ready, 0.0, None), (State::Listening, 0.0, None), (State::Hearing, 0.2, None),
        (State::Hearing, 0.9, None), (State::Thinking, 0.0, None), (State::Working, 0.0, Some("2/4")),
        (State::Idle, 0.0, None),
    ] {
        let label = state.label().to_string();
        if step.is_some() {
            let plan = art::timeline(&mut fonts, &[("done", "Open Chrome"), ("current", "Search for train tickets"),
                ("pending", "Compare departure times"), ("pending", "Show the fastest route")], 120);
            save(&plan, "steps.png");
        }
        let pill = art::label_pill(&mut fonts, &label, state.colour());
        let pill2 = art::label_pill_at(&mut fonts, &label, state.colour(), 2.0);
        for (i, t) in [0.0, 0.25, 0.5, 0.75].iter().enumerate() {
            let frame = art::presence(&art::presence_star(state, *t, voice), &pill);
            save(&frame, &format!("presence-{}-{:.0}-{i}.png", state.name(), voice * 10.0));
            // the same at twice the size, for sharp pictures (docs/tools/make_assets.py)
            let frame = art::presence_at(&art::presence_star_at(state, *t, voice, 2.0), &pill2, 2);
            save(&frame, &format!("presence-{}-{:.0}-{i}@2x.png", state.name(), voice * 10.0));
        }
        // the star alone at eight times its size, for the README's banner
        save(&art::presence_star_at(state, 0.25, voice, 8.0), &format!("star-{}-{:.0}@8x.png", state.name(), voice * 10.0));
    }
    for (b, name) in [(Button::Idle, "idle"), (Button::Listening, "listening"), (Button::Working, "working")] {
        save(&art::button(b, false), &format!("button-{name}.png"));
        save(&art::button_at(b, false, 2.0), &format!("button-{name}@2x.png"));
    }
    save(&art::button(Button::Idle, true), "button-hover.png");
    save(&art::button(Button::Standby, false), "button-standby.png");
    save(&art::note(&mut fonts, "Search for MrBeast on Youtube and open his channel. …", false, 120), "note.png");
    save(&art::note(&mut fonts, "The browser control changed or is covered. Nothing was sent.", true, 120), "note-error.png");
    let card = art::card(&mut fonts, "Allow this action?", "press return", "the focused element is unknown", true, 120);
    save(&card.pixmap, "card.png");
    save(&art::edge(800, 90, Side::Top), "edge-top.png");
    // speed: one full floating-star frame (star + glow blur + label)
    let pill = art::label_pill(&mut fonts, "Working · 2/4", State::Working.colour());
    let started = Instant::now();
    let n = 600;
    for i in 0..n {
        let _ = art::presence(&art::presence_star(State::Working, i as f32 / 60.0 % 1.0, 0.5), &pill);
    }
    println!("{:.3} ms per floating-star frame", started.elapsed().as_secs_f64() * 1000.0 / n as f64);
    pilot(folder, &mut fonts);
    Ok(())
}

const SCALE: f32 = 1.25; // this machine: 1920 x 1080 at 125 %

/// A plain light web page to show the pilot layer on (only for these pictures).
fn backdrop(w: u32, h: u32) -> Pixmap {
    let mut pm = Pixmap::new(w, h).unwrap();
    pm.fill(tiny_skia::Color::from_rgba8(238, 240, 244, 255));
    art::fill(&mut pm, &art::rounded(0.0, 0.0, w as f32, 56.0, 0.0), [255, 255, 255], 255);
    art::fill(&mut pm, &art::rounded(24.0, 18.0, 120.0, 20.0, 6.0), [210, 214, 222], 255);
    for i in 0..6 {
        let y = 250.0 + i as f32 * 46.0;
        art::fill(&mut pm, &art::rounded(120.0, y, 520.0 - (i * 47 % 160) as f32, 14.0, 7.0), [214, 218, 226], 255);
    }
    art::fill(&mut pm, &art::rounded(660.0, 240.0, 280.0, 250.0, 12.0), [255, 255, 255], 255);
    pm
}

fn search_box(pm: &mut Pixmap) -> R {
    let r = R::xywh(120.0, 120.0, 460.0, 48.0);
    let shape = art::rounded(r.l, r.t, r.w(), r.h(), 24.0);
    art::fill(pm, &shape, [255, 255, 255], 255);
    let s = tiny_skia::Stroke { width: 1.5, ..Default::default() };
    pm.stroke_path(&shape, &art::paint([190, 196, 206], 255), &s, tiny_skia::Transform::identity(), None);
    r
}

/// The real pointer, drawn into these pictures only so you can see where it is (the face never draws one).
fn pointer(pm: &mut Pixmap, x: f32, y: f32) {
    let k = SCALE;
    let mut pb = PathBuilder::new();
    pb.move_to(x, y);
    for (dx, dy) in [(0.0, 17.0), (4.0, 13.0), (7.0, 20.0), (10.0, 19.0), (7.0, 12.0), (12.5, 12.0)] {
        pb.line_to(x + dx * k, y + dy * k);
    }
    pb.close();
    let path = pb.finish().unwrap();
    art::fill(pm, &path, [0, 0, 0], 255);
    let s = tiny_skia::Stroke { width: 1.2, ..Default::default() };
    pm.stroke_path(&path, &art::paint([255, 255, 255], 255), &s, tiny_skia::Transform::identity(), None);
}

/// A glide like desktop/worker.py's GlidingBackend: eased, on a slight arc; position at time t of `dur`.
fn glide_at(from: (f32, f32), to: (f32, f32), t: f32, dur: f32) -> (f32, f32) {
    let k = (t / dur).clamp(0.0, 1.0);
    let k = k * k * (3.0 - 2.0 * k);
    let d = ((to.0 - from.0).powi(2) + (to.1 - from.1).powi(2)).sqrt();
    let bend = (d * 0.08).min(60.0);
    let (nx, ny) = (-(to.1 - from.1) / d, (to.0 - from.0) / d);
    let arc = (std::f32::consts::PI * k).sin() * bend;
    (from.0 + (to.0 - from.0) * k + nx * arc, from.1 + (to.1 - from.1) * k + ny * arc)
}

/// The trail at `now` seconds into a glide sampled at 60 fps: each frame's piece and its age.
fn trail_pieces(from: (f32, f32), to: (f32, f32), dur: f32, now: f32, scale: f32) -> Vec<(ink::Piece, f32)> {
    let mut out = Vec::new();
    let (mut before, mut last, mut normal) = (from, from, None);
    for i in 1..=(now * 60.0) as usize {
        let t = i as f32 / 60.0;
        let p = glide_at(from, to, t, dur);
        if let Some(piece) = ink::trail_piece(before, last, p, normal, i as u32, scale) {
            normal = Some(piece.normal);
            out.push((piece, now - t));
        }
        (before, last) = (last, p);
    }
    out
}

fn ms_since(t: Instant) -> f64 { t.elapsed().as_secs_f64() * 1000.0 }

fn pilot(folder: &Path, fonts: &mut Fonts) {
    let save = |pm: &Pixmap, name: &str| pm.save_png(folder.join(name)).expect("png");
    let (w, h) = (1000, 560);
    let area = R::new(0.0, 0.0, w as f32, h as f32);

    // 1. the trail mid-glide
    let mut page = backdrop(w, h);
    search_box(&mut page);
    let (from, to, dur) = ((140.0, 500.0), (780.0, 150.0), 0.45);
    let mut head = from;
    for (piece, age) in trail_pieces(from, to, dur, 0.30, SCALE) {
        let paint = tiny_skia::PixmapPaint { opacity: ink::trail_alpha(age, 0.35) as f32 / 255.0, ..Default::default() };
        page.draw_pixmap(piece.x, piece.y, piece.pixmap.as_ref(), &paint, tiny_skia::Transform::identity(), None);
        head = glide_at(from, to, 0.30, dur);
    }
    pointer(&mut page, head.0, head.1);
    save(&page, "pilot-trail.png");

    // 2. the aim locked on a search box, with its chip; 4. the same while typing
    for (name, typing) in [("pilot-aim.png", None), ("pilot-typing.png", Some("airpods pro 2nd generation price"))] {
        let mut page = backdrop(w, h);
        let target = search_box(&mut page);
        let at = ((target.l + target.r) / 2.0, (target.t + target.b) / 2.0);
        let b = ink::bracket_box(target, 1.0, SCALE);
        for (i, (cx, cy)) in [(b.l, b.t), (b.r, b.t), (b.r, b.b), (b.l, b.b)].into_iter().enumerate() {
            let (pm, (vx, vy)) = ink::bracket(i, ink::bracket_len(target, SCALE), SCALE);
            art::layer(&mut page, &pm, (cx - vx).round() as i32, (cy - vy).round() as i32);
        }
        let label = typing.map(ink::typing_tail).unwrap_or_else(|| "Search box".into());
        let chip = ink::chip(fonts, if typing.is_some() { "type" } else { "click" }, &label, typing.is_some(), 0.0, SCALE);
        let (x, y, _) = geom::place_chip(chip.w, chip.h, target, geom::pointer_box(at.0, at.1, SCALE), area, SCALE, None);
        art::layer(&mut page, &chip.pixmap, (x - chip.margin) as i32, (y - chip.margin) as i32);
        pointer(&mut page, at.0, at.1);
        save(&page, name);
    }

    // 3. the ripple: a click at three moments, and a double-click
    let mut page = backdrop(w, 260);
    let size = ink::ripple_size(SCALE);
    let mut pm = Pixmap::new(size, size).unwrap();
    for (i, (ms, verb)) in [(60.0, "click"), (160.0, "click"), (300.0, "click"), (260.0, "double")].iter().enumerate() {
        ink::ripple(&mut pm, *ms, verb, SCALE);
        let (cx, cy) = (150.0 + i as f32 * 220.0, 130.0);
        art::layer(&mut page, &pm, (cx - size as f32 / 2.0) as i32, (cy - size as f32 / 2.0) as i32);
        pointer(&mut page, cx, cy);
    }
    save(&page, "pilot-ripple.png");

    // 5. drawings: a box with a label, an arrow, numbered steps and a tag
    let mut page = backdrop(w, h);
    search_box(&mut page);
    let set = [
        ("box", serde_json::json!({"x": 660, "y": 240, "w": 280, "h": 250, "text": "Cheapest offer"})),
        ("arrow", serde_json::json!({"x1": 560, "y1": 420, "x2": 650, "y2": 360})),
        ("step", serde_json::json!({"x": 100, "y": 144, "k": 1})),
        ("step", serde_json::json!({"x": 610, "y": 470, "k": 2, "text": "Compare"})),
        ("point", serde_json::json!({"x": 560, "y": 144, "text": "Search"})),
        ("label", serde_json::json!({"x": 340, "y": 470, "text": "Free delivery tomorrow"})),
        ("circle", serde_json::json!({"x": 70, "y": 28, "r": 22})),
    ];
    for (verb, args) in set.iter() {
        let d = ink::drawing(fonts, verb, args, art::ACCENT, SCALE).unwrap();
        art::layer(&mut page, &d.pixmap, d.x, d.y);
    }
    save(&page, "pilot-drawings.png");

    // 6. an answer card with a table, beside the pointer
    let text = "## AirPods Pro (2nd gen)\n**Flipkart** is cheapest today.\n\n| Store | Price | Delivery |\n|---|---:|---|\n| Flipkart | ₹19,999 | Tomorrow |\n| Amazon | ₹20,499 | Today |\n| Croma | ₹21,900 | 3 days |\n\n- Prices include GST\n- Checked on `amazon.in` and `flipkart.com`";
    let mut page = backdrop(w, h);
    search_box(&mut page);
    let (card, lay) = ink::answer_card(fonts, text, false, SCALE, 520.0);
    save(&card, "pilot-answer-card.png");
    let at = (150.0, 140.0);
    let (x, y) = geom::place_card(lay.w, lay.h, at, area, SCALE);
    let margin = (card.width() as f32 - lay.w) / 2.0;
    art::layer(&mut page, &card, (x - margin) as i32, (y - margin) as i32);
    pointer(&mut page, at.0, at.1);
    save(&page, "pilot-answer.png");
    let (err, _) = ink::answer_card(fonts, "Couldn't open **Flipkart**: the page did not load.", true, SCALE, 520.0);
    save(&err, "pilot-answer-error.png");

    // speed: per-frame work while it moves, on 1080p (draw + the copy into the window's bitmap)
    let (from, to, dur): ((f32, f32), (f32, f32), f32) = ((200.0, 950.0), (1750.0, 150.0), 0.45);
    let (mut sum, mut max, mut frames) = (0.0f64, 0.0f64, 0);
    let mut window = Vec::new();
    let (mut before, mut last, mut normal) = (from, from, None);
    for i in 1..=(dur * 60.0).ceil() as usize {
        let p = glide_at(from, to, i as f32 / 60.0, dur);
        let started = Instant::now();
        if let Some(piece) = ink::trail_piece(before, last, p, normal, i as u32, 1.25) {
            normal = Some(piece.normal);
            window.resize(piece.pixmap.data().len(), 0);
            crate::win::swizzle(piece.pixmap.data(), &mut window);
        }
        let ms = ms_since(started);
        (before, last) = (last, p);
        sum += ms;
        max = max.max(ms);
        frames += 1;
    }
    println!("{:.3} ms per trail frame on average, {:.3} ms at most ({frames} frames, a 1740 px glide on 1080p; \
              older pieces only change their window's opacity)", sum / frames as f64, max);
    let mut pm = Pixmap::new(ink::ring_size(1.25), ink::ring_size(1.25)).unwrap();
    let started = Instant::now();
    for i in 0..17 {
        ink::ring(&mut pm, i as f32 / 16.0, 1.25);
        window.resize(pm.data().len(), 0);
        crate::win::swizzle(pm.data(), &mut window);
    }
    println!("{:.3} ms per ring frame while it closes in (a box target only moves four small windows)", ms_since(started) / 17.0);
    let mut pm = Pixmap::new(ink::ripple_size(1.25), ink::ripple_size(1.25)).unwrap();
    let started = Instant::now();
    for i in 0..37 { ink::ripple(&mut pm, i as f32 * 16.7, "double", 1.25); }
    println!("{:.3} ms per ripple frame", ms_since(started) / 37.0);
    let started = Instant::now();
    for i in 0..40 { let _ = ink::chip(fonts, "type", &ink::typing_tail(&"airpods pro price ".repeat(3)[..i + 5]), true, 0.0, 1.25); }
    println!("{:.3} ms per typing-chip redraw", ms_since(started) / 40.0);
    let started = Instant::now();
    let _ = ink::answer_card(fonts, text, false, 1.25, 560.0);
    println!("{:.3} ms to draw the answer card once", ms_since(started));
}
