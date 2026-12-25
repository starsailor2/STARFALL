//! Text in Segoe UI (the system font): measuring, wrapping and drawing onto a pixmap.
use std::collections::HashMap;

use fontdue::{Font, FontSettings, Metrics};
use tiny_skia::Pixmap;

pub struct Fonts {
    pub regular: Font,
    pub semibold: Font,
    cache: HashMap<(bool, char, u32), (Metrics, Vec<u8>)>,
}

fn load(names: &[&str]) -> Font {
    let dir = std::env::var("WINDIR").unwrap_or_else(|_| "C:\\Windows".into());
    for name in names {
        if let Ok(bytes) = std::fs::read(format!("{dir}\\Fonts\\{name}")) {
            if let Ok(font) = Font::from_bytes(bytes, FontSettings::default()) {
                return font;
            }
        }
    }
    panic!("no system font found ({names:?})");
}

impl Fonts {
    pub fn load() -> Fonts {
        Fonts {
            regular: load(&["segoeui.ttf", "arial.ttf"]),
            semibold: load(&["seguisb.ttf", "segoeuib.ttf", "segoeui.ttf"]),
            cache: HashMap::new(),
        }
    }

    fn font(&self, bold: bool) -> &Font {
        if bold { &self.semibold } else { &self.regular }
    }

    /// Height of one line of text at `px`.
    pub fn line_height(&self, bold: bool, px: f32) -> f32 {
        self.font(bold).horizontal_line_metrics(px).map(|m| m.new_line_size).unwrap_or(px * 1.33)
    }

    pub fn ascent(&self, bold: bool, px: f32) -> f32 {
        self.font(bold).horizontal_line_metrics(px).map(|m| m.ascent).unwrap_or(px)
    }

    pub fn width(&self, bold: bool, px: f32, text: &str) -> f32 {
        let font = self.font(bold);
        let mut w = 0.0;
        let mut last = None;
        for ch in text.chars() {
            if let Some(prev) = last {
                w += font.horizontal_kern(prev, ch, px).unwrap_or(0.0);
            }
            w += font.metrics(ch, px).advance_width;
            last = Some(ch);
        }
        w
    }

    /// Keep long, unbroken labels and URLs inside the card too.
    pub fn wrap(&self, bold: bool, px: f32, text: &str, max: f32) -> Vec<String> {
        let mut lines = Vec::new();
        for para in text.split('\n') {
            let mut line = String::new();
            for word in para.split(' ') {
                if self.width(bold, px, word) > max {
                    if !line.is_empty() { lines.push(std::mem::take(&mut line)); }
                    for c in word.chars() {
                        if !line.is_empty() && self.width(bold, px, &format!("{line}{c}")) > max {
                            lines.push(std::mem::take(&mut line));
                        }
                        line.push(c);
                    }
                    continue;
                }
                let trial = if line.is_empty() { word.to_string() } else { format!("{line} {word}") };
                if line.is_empty() || self.width(bold, px, &trial) <= max {
                    line = trial;
                } else {
                    lines.push(std::mem::take(&mut line));
                    line = word.to_string();
                }
            }
            lines.push(line);
        }
        lines
    }

    /// Draw one line; (x, y) is the top-left of the line box.
    pub fn draw(&mut self, pixmap: &mut Pixmap, bold: bool, px: f32, x: f32, y: f32, text: &str, rgba: [u8; 4]) {
        let baseline = y + self.ascent(bold, px);
        let mut pen = x;
        let mut last = None;
        let (pw, ph) = (pixmap.width() as i32, pixmap.height() as i32);
        for ch in text.chars() {
            if let Some(prev) = last {
                pen += self.font(bold).horizontal_kern(prev, ch, px).unwrap_or(0.0);
            }
            last = Some(ch);
            let key = (bold, ch, (px * 4.0) as u32);
            if !self.cache.contains_key(&key) {
                let glyph = self.font(bold).rasterize(ch, px);
                self.cache.insert(key, glyph);
            }
            let (metrics, coverage) = &self.cache[&key];
            let gx = (pen + metrics.xmin as f32).round() as i32;
            let gy = (baseline - metrics.height as f32 - metrics.ymin as f32).round() as i32;
            let data = pixmap.data_mut();
            for row in 0..metrics.height as i32 {
                let py = gy + row;
                if py < 0 || py >= ph { continue; }
                for col in 0..metrics.width as i32 {
                    let px_ = gx + col;
                    if px_ < 0 || px_ >= pw { continue; }
                    let c = coverage[(row * metrics.width as i32 + col) as usize] as u32;
                    if c == 0 { continue; }
                    let a = c * rgba[3] as u32 / 255; // source alpha
                    let i = ((py * pw + px_) * 4) as usize;
                    for k in 0..3 {
                        let src = rgba[k] as u32 * a / 255; // premultiplied
                        data[i + k] = (src + data[i + k] as u32 * (255 - a) / 255) as u8;
                    }
                    data[i + 3] = (a + data[i + 3] as u32 * (255 - a) / 255) as u8;
                }
            }
            pen += metrics.advance_width;
        }
    }
}
