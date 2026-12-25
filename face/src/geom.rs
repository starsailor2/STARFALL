//! Screen geometry for the pilot layer: rectangles, the monitor under a point, and where a chip or an answer card
//! goes so it never covers the target or the pointer and stays on that monitor. All in physical screen pixels
//! (the face is per-monitor DPI aware, like the engine that moves the pointer).
use windows_sys::Win32::Foundation::{POINT, RECT};
use windows_sys::Win32::Graphics::Gdi::{GetMonitorInfoW, MONITOR_DEFAULTTONEAREST, MONITORINFO, MonitorFromPoint};
use windows_sys::Win32::UI::HiDpi::{GetDpiForMonitor, MDT_EFFECTIVE_DPI};

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct R {
    pub l: f32,
    pub t: f32,
    pub r: f32,
    pub b: f32,
}

impl R {
    pub fn new(l: f32, t: f32, r: f32, b: f32) -> R {
        R { l: l.min(r), t: t.min(b), r: l.max(r), b: t.max(b) }
    }
    pub fn xywh(x: f32, y: f32, w: f32, h: f32) -> R {
        R::new(x, y, x + w, y + h)
    }
    pub fn w(&self) -> f32 { self.r - self.l }
    pub fn h(&self) -> f32 { self.b - self.t }
    pub fn inflate(&self, d: f32) -> R {
        R { l: self.l - d, t: self.t - d, r: self.r + d, b: self.b + d }
    }
    pub fn union(&self, o: &R) -> R {
        R { l: self.l.min(o.l), t: self.t.min(o.t), r: self.r.max(o.r), b: self.b.max(o.b) }
    }
    /// The area two rectangles share (0 when apart).
    pub fn overlap(&self, o: &R) -> f32 {
        let w = self.r.min(o.r) - self.l.max(o.l);
        let h = self.b.min(o.b) - self.t.max(o.t);
        if w > 0.0 && h > 0.0 { w * h } else { 0.0 }
    }
    #[cfg(test)]
    pub fn contains(&self, o: &R) -> bool {
        o.l >= self.l - 0.5 && o.t >= self.t - 0.5 && o.r <= self.r + 0.5 && o.b <= self.b + 0.5
    }
}

/// A monitor: the part not under the taskbar, and its scale (1.0 = 96 dpi).
#[derive(Clone, Copy, Debug)]
pub struct Monitor {
    pub work: R,
    pub scale: f32,
}

fn rect(r: RECT) -> R {
    R::new(r.left as f32, r.top as f32, r.right as f32, r.bottom as f32)
}

/// The monitor that contains (or is nearest to) a point.
pub fn monitor_at(x: f32, y: f32) -> Monitor {
    let point = POINT { x: x.round() as i32, y: y.round() as i32 };
    unsafe {
        let handle = MonitorFromPoint(point, MONITOR_DEFAULTTONEAREST);
        let mut info: MONITORINFO = std::mem::zeroed();
        info.cbSize = size_of::<MONITORINFO>() as u32;
        let (mut dx, mut dy) = (96u32, 96u32);
        let ok = GetMonitorInfoW(handle, &mut info) != 0;
        GetDpiForMonitor(handle, MDT_EFFECTIVE_DPI, &mut dx, &mut dy);
        if !ok {
            return Monitor { work: R::new(0.0, 0.0, 1920.0, 1080.0), scale: 1.0 };
        }
        Monitor { work: rect(info.rcWork), scale: (dx.max(96) as f32 / 96.0).min(3.0) }
    }
}

/// Keep a w x h box inside `area`, moving it as little as possible (its top-left).
pub fn clamp(x: f32, y: f32, w: f32, h: f32, area: R) -> (f32, f32) {
    let x = x.min(area.r - w).max(area.l);
    let y = y.min(area.b - h).max(area.t);
    (x, y)
}

/// The arrow pointer drawn at a point: its hotspot is the top-left tip, its body hangs down and right.
pub fn pointer_box(x: f32, y: f32, scale: f32) -> R {
    R::new(x - 4.0 * scale, y - 4.0 * scale, x + 22.0 * scale, y + 30.0 * scale)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Side { Above, Below, Right, Left }

/// Where a w x h box goes next to `avoid`, on one side, `gap` away; lined up with `align` (the target).
fn beside(w: f32, h: f32, avoid: R, align: R, gap: f32, side: Side) -> (f32, f32) {
    match side {
        Side::Above => (align.l, avoid.t - gap - h),
        Side::Below => (align.l, avoid.b + gap),
        Side::Right => (avoid.r + gap, (align.t + align.b) / 2.0 - h / 2.0),
        Side::Left => (avoid.l - gap - w, (align.t + align.b) / 2.0 - h / 2.0),
    }
}

/// Try each side in turn; the first that stays clear of `avoid` once kept inside `area` wins. If none does (the
/// target fills the monitor), the one that covers least. `prefer` is tried first, so a box that grows (the typing
/// chip) keeps its side instead of jumping.
pub fn place(w: f32, h: f32, target: R, avoid: R, area: R, gap: f32, order: &[Side], prefer: Option<Side>) -> (f32, f32, Side) {
    let mut sides: Vec<Side> = prefer.into_iter().collect();
    sides.extend(order.iter().copied().filter(|s| Some(*s) != prefer));
    let mut best: Option<(f32, f32, f32, Side)> = None;
    for side in sides {
        let (x, y) = beside(w, h, avoid, target, gap, side);
        let (x, y) = clamp(x, y, w, h, area);
        let covered = R::xywh(x, y, w, h).overlap(&avoid);
        if covered <= 0.0 { return (x, y, side); }
        if best.is_none_or(|b| covered < b.0) { best = Some((covered, x, y, side)); }
    }
    let (_, x, y, side) = best.unwrap();
    (x, y, side)
}

pub const CHIP_ORDER: [Side; 4] = [Side::Above, Side::Below, Side::Right, Side::Left];
pub const CARD_ORDER: [Side; 4] = [Side::Right, Side::Left, Side::Below, Side::Above];

/// The chip beside a target: never over the target or the pointer resting on it, always on the monitor.
pub fn place_chip(w: f32, h: f32, target: R, pointer: R, area: R, scale: f32, prefer: Option<Side>) -> (f32, f32, Side) {
    let avoid = target.inflate(6.0 * scale).union(&pointer);
    place(w, h, target, avoid, area, 8.0 * scale, &CHIP_ORDER, prefer)
}

/// The answer card beside a point (the pointer or a thing on screen): to its right, else left, below, above.
pub fn place_card(w: f32, h: f32, at: (f32, f32), area: R, scale: f32) -> (f32, f32) {
    let target = R::new(at.0, at.1 - 24.0 * scale, at.0, at.1 + 24.0 * scale);
    let avoid = pointer_box(at.0, at.1, scale).inflate(6.0 * scale);
    let (x, y, _) = place(w, h, target, avoid, area, 14.0 * scale, &CARD_ORDER, None);
    (x, y)
}

#[cfg(test)]
mod tests {
    use super::*;

    const SCREEN: R = R { l: 0.0, t: 0.0, r: 1920.0, b: 1040.0 };

    #[test]
    fn chip_sits_above_a_target_in_the_middle() {
        let target = R::xywh(800.0, 500.0, 200.0, 40.0);
        let pointer = pointer_box(900.0, 520.0, 1.25);
        let (x, y, side) = place_chip(180.0, 32.0, target, pointer, SCREEN, 1.25, None);
        assert_eq!(side, Side::Above);
        assert!(y + 32.0 <= target.t, "above the target");
        assert_eq!(x, target.l, "lined up with the target's left edge");
    }

    #[test]
    fn chip_never_covers_target_or_pointer_and_stays_on_screen() {
        let pointer_at = |t: R| pointer_box((t.l + t.r) / 2.0, (t.t + t.b) / 2.0, 1.0);
        for target in [
            R::xywh(0.0, 0.0, 120.0, 30.0),          // top-left corner: no room above
            R::xywh(1850.0, 1000.0, 70.0, 40.0),     // bottom-right corner
            R::xywh(1800.0, 400.0, 120.0, 30.0),     // right edge
            R::xywh(10.0, 3.0, 1900.0, 30.0),        // a full-width bar at the top
            R::xywh(900.0, 1010.0, 20.0, 20.0),      // just above the taskbar line
        ] {
            let pointer = pointer_at(target);
            let (x, y, _) = place_chip(260.0, 30.0, target, pointer, SCREEN, 1.0, None);
            let chip = R::xywh(x, y, 260.0, 30.0);
            assert!(SCREEN.contains(&chip), "{target:?} -> {chip:?} is on screen");
            assert_eq!(chip.overlap(&target), 0.0, "{target:?} -> {chip:?} clear of the target");
            assert_eq!(chip.overlap(&pointer), 0.0, "{target:?} -> {chip:?} clear of the pointer");
        }
    }

    #[test]
    fn chip_keeps_its_side_while_it_grows() {
        let target = R::xywh(800.0, 500.0, 200.0, 40.0);
        let pointer = pointer_box(900.0, 520.0, 1.0);
        let (_, _, side) = place_chip(100.0, 30.0, target, pointer, SCREEN, 1.0, Some(Side::Below));
        assert_eq!(side, Side::Below);
    }

    #[test]
    fn chip_clamps_to_the_monitor_of_its_target() {
        let second = R::new(1920.0, 0.0, 3840.0, 1080.0);
        let target = R::xywh(1925.0, 2.0, 60.0, 24.0);
        let (x, y, _) = place_chip(300.0, 30.0, target, pointer_box(1950.0, 14.0, 1.0), second, 1.0, None);
        assert!(second.contains(&R::xywh(x, y, 300.0, 30.0)));
    }

    #[test]
    fn a_huge_target_still_gives_a_spot_on_screen() {
        let target = SCREEN;
        let (x, y, _) = place_chip(200.0, 30.0, target, pointer_box(960.0, 520.0, 1.0), SCREEN, 1.0, None);
        assert!(SCREEN.contains(&R::xywh(x, y, 200.0, 30.0)));
    }

    #[test]
    fn card_goes_beside_the_point_not_on_it() {
        for at in [(100.0, 100.0), (1900.0, 500.0), (960.0, 1030.0), (1910.0, 1030.0)] {
            let (x, y) = place_card(420.0, 300.0, at, SCREEN, 1.0);
            let card = R::xywh(x, y, 420.0, 300.0);
            assert!(SCREEN.contains(&card), "{at:?} -> {card:?}");
            assert_eq!(card.overlap(&pointer_box(at.0, at.1, 1.0)), 0.0, "{at:?} -> {card:?}");
        }
        let (x, _) = place_card(420.0, 300.0, (500.0, 500.0), SCREEN, 1.0);
        assert!(x > 500.0, "to the right when there is room");
    }
}
