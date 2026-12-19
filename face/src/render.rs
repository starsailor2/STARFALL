//! `starfall-face --render <folder>`: draws every piece of artwork to PNG files, for a look without a screen,
//! and prints how long one floating-star frame takes to draw.
use std::path::Path;
use std::time::Instant;

use crate::art::{self, Button, Side, State};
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
        let label = match step { Some(s) => format!("{} · {s}", state.label()), None => state.label().to_string() };
        let pill = art::label_pill(&mut fonts, &label, state.colour());
        for (i, t) in [0.0, 0.25, 0.5, 0.75].iter().enumerate() {
            let frame = art::presence(&art::presence_star(state, *t, voice), &pill);
            save(&frame, &format!("presence-{}-{:.0}-{i}.png", state.name(), voice * 10.0));
        }
    }
    for (b, name) in [(Button::Idle, "idle"), (Button::Listening, "listening"), (Button::Working, "working")] {
        save(&art::button(b, false), &format!("button-{name}.png"));
    }
    save(&art::button(Button::Idle, true), "button-hover.png");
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
    Ok(())
}
