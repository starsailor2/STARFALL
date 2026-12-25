//! The markdown an answer card shows: `#`/`##` headings, `-` and `1.` lists, **bold**, `code`, pipe tables and
//! plain lines. Anything else is shown as its text. Links show their words; fences show their lines as code.

#[derive(Clone, Debug, PartialEq)]
pub struct Span {
    pub text: String,
    pub bold: bool,
    pub code: bool,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Block {
    Heading(u8, Vec<Span>),
    Bullet(u8, Vec<Span>),
    Numbered(u8, String, Vec<Span>),
    Para(Vec<Span>),
    Code(String),
    Table { header: Vec<String>, rows: Vec<Vec<String>> },
    Gap,
}

fn push(spans: &mut Vec<Span>, text: &str, bold: bool, code: bool) {
    if text.is_empty() { return; }
    if let Some(last) = spans.last_mut() {
        if last.bold == bold && last.code == code {
            last.text.push_str(text);
            return;
        }
    }
    spans.push(Span { text: text.to_string(), bold, code });
}

/// Inline marks: **bold** (or __bold__), `code`, [words](link) and *emphasis* (shown plain).
pub fn spans(line: &str) -> Vec<Span> {
    let chars: Vec<char> = line.chars().collect();
    let mut out = Vec::new();
    let mut plain = String::new();
    let mut bold = false;
    let mut i = 0;
    let find = |from: usize, pat: &[char]| -> Option<usize> {
        (from..chars.len().saturating_sub(pat.len() - 1)).find(|&j| chars[j..j + pat.len()] == *pat)
    };
    while i < chars.len() {
        let c = chars[i];
        if c == '`' {
            if let Some(end) = find(i + 1, &['`']) {
                push(&mut out, &plain, bold, false);
                plain.clear();
                let code: String = chars[i + 1..end].iter().collect();
                push(&mut out, &code, bold, true);
                i = end + 1;
                continue;
            }
        }
        if (c == '*' || c == '_') && chars.get(i + 1) == Some(&c) {
            let closes = bold || find(i + 2, &[c, c]).is_some();
            if closes {
                push(&mut out, &plain, bold, false);
                plain.clear();
                bold = !bold;
                i += 2;
                continue;
            }
        }
        if c == '*' && chars.get(i + 1).is_some_and(|n| !n.is_whitespace()) {
            // *emphasis*: keep the words, drop the stars
            if let Some(end) = find(i + 1, &['*']) {
                if end > i + 1 && !chars[end - 1].is_whitespace() {
                    plain.extend(&chars[i + 1..end]);
                    i = end + 1;
                    continue;
                }
            }
        }
        if c == '[' {
            if let Some(close) = find(i + 1, &[']', '(']) {
                if let Some(end) = find(close + 2, &[')']) {
                    plain.extend(&chars[i + 1..close]);
                    i = end + 1;
                    continue;
                }
            }
        }
        plain.push(c);
        i += 1;
    }
    push(&mut out, &plain, bold, false);
    out
}

/// The words of a line without its marks (table cells).
pub fn plain(line: &str) -> String {
    spans(line).into_iter().map(|s| s.text).collect()
}

fn cells(line: &str) -> Vec<String> {
    let t = line.trim();
    let t = t.strip_prefix('|').unwrap_or(t);
    let t = t.strip_suffix('|').unwrap_or(t);
    t.split('|').map(|c| plain(c.trim())).collect()
}

fn is_rule_row(line: &str) -> bool {
    let row = cells(line);
    !row.is_empty() && row.iter().all(|c| {
        let c = c.trim();
        let core = c.trim_start_matches(':').trim_end_matches(':');
        core.len() >= 1 && core.chars().all(|ch| ch == '-')
    })
}

fn is_table_row(line: &str) -> bool {
    let t = line.trim();
    t.starts_with('|') && t.matches('|').count() >= 2
}

fn numbered(t: &str) -> Option<(String, &str)> {
    let digits = t.chars().take_while(char::is_ascii_digit).count();
    if digits == 0 || digits > 3 { return None; }
    let rest = &t[digits..];
    let mark = rest.chars().next()?;
    if (mark == '.' || mark == ')') && rest[1..].starts_with(' ') {
        return Some((format!("{}.", &t[..digits]), rest[1..].trim_start()));
    }
    None
}

pub fn parse(text: &str) -> Vec<Block> {
    let lines: Vec<&str> = text.lines().collect();
    let mut out: Vec<Block> = Vec::new();
    let mut i = 0;
    let mut fence = false;
    let gap = |out: &mut Vec<Block>| {
        if !out.is_empty() && out.last() != Some(&Block::Gap) { out.push(Block::Gap); }
    };
    while i < lines.len() {
        let raw = lines[i].trim_end();
        let t = raw.trim_start();
        let indent = ((raw.len() - t.len()) / 2).min(3) as u8;
        i += 1;
        if t.starts_with("```") {
            fence = !fence;
            continue;
        }
        if fence {
            out.push(Block::Code(raw.to_string()));
            continue;
        }
        if t.is_empty() {
            gap(&mut out);
            continue;
        }
        if is_table_row(t) {
            let mut rows = vec![cells(t)];
            let mut header_rule = false;
            while i < lines.len() && is_table_row(lines[i]) {
                if is_rule_row(lines[i]) { header_rule |= rows.len() == 1; } else { rows.push(cells(lines[i])); }
                i += 1;
            }
            let _ = header_rule; // with or without the |---| line, the first row is the header
            let header = rows.remove(0);
            let n = header.len().max(rows.iter().map(Vec::len).max().unwrap_or(0));
            let fit = |mut r: Vec<String>| { r.resize(n, String::new()); r };
            out.push(Block::Table { header: fit(header), rows: rows.into_iter().map(fit).collect() });
            continue;
        }
        if t.chars().all(|c| c == '-' || c == '*' || c == '_') && t.len() >= 3 {
            gap(&mut out); // a rule
            continue;
        }
        let hashes = t.chars().take_while(|&c| c == '#').count();
        if (1..=6).contains(&hashes) && t[hashes..].starts_with(' ') {
            out.push(Block::Heading(hashes.min(2) as u8, spans(t[hashes..].trim())));
            continue;
        }
        if let Some(rest) = ["- ", "* ", "+ ", "• "].iter().find_map(|m| t.strip_prefix(m)) {
            out.push(Block::Bullet(indent, spans(rest.trim_start())));
            continue;
        }
        if let Some((mark, rest)) = numbered(t) {
            out.push(Block::Numbered(indent, mark, spans(rest)));
            continue;
        }
        out.push(Block::Para(spans(t)));
    }
    while out.last() == Some(&Block::Gap) { out.pop(); }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    fn s(text: &str, bold: bool, code: bool) -> Span {
        Span { text: text.into(), bold, code }
    }

    #[test]
    fn inline_bold_code_links_and_emphasis() {
        assert_eq!(spans("Buy **AirPods Pro** at `amazon.in` now"), vec![
            s("Buy ", false, false), s("AirPods Pro", true, false), s(" at ", false, false),
            s("amazon.in", false, true), s(" now", false, false),
        ]);
        assert_eq!(spans("see [the page](https://x.y) and *this*"), vec![s("see the page and this", false, false)]);
        assert_eq!(spans("5 * 3 = 15"), vec![s("5 * 3 = 15", false, false)], "a lone star is text");
        assert_eq!(spans("**unclosed bold"), vec![s("**unclosed bold", false, false)]);
        assert_eq!(spans("`x` and __y__"), vec![s("x", false, true), s(" and ", false, false), s("y", true, false)]);
    }

    #[test]
    fn blocks_headings_lists_and_gaps() {
        let blocks = parse("# Prices\n\n\n## Today\n- one\n  - nested **two**\n1. first\n2) second\n\nplain line\n---\n");
        assert_eq!(blocks, vec![
            Block::Heading(1, vec![s("Prices", false, false)]),
            Block::Gap,
            Block::Heading(2, vec![s("Today", false, false)]),
            Block::Bullet(0, vec![s("one", false, false)]),
            Block::Bullet(1, vec![s("nested ", false, false), s("two", true, false)]),
            Block::Numbered(0, "1.".into(), vec![s("first", false, false)]),
            Block::Numbered(0, "2.".into(), vec![s("second", false, false)]),
            Block::Gap,
            Block::Para(vec![s("plain line", false, false)]),
        ]);
    }

    #[test]
    fn pipe_tables_like_the_composer_writes() {
        let text = "Cheapest first:\n| Store | Price |\n|---|---:|\n| Flipkart | ₹19,999 |\n| **Amazon** | ₹20,499 |\n| Croma | ₹21,900 | extra |\nDone.";
        let blocks = parse(text);
        assert_eq!(blocks.len(), 3);
        let Block::Table { header, rows } = &blocks[1] else { panic!("{blocks:?}") };
        assert_eq!(header, &vec!["Store".to_string(), "Price".into(), "".into()]);
        assert_eq!(rows.len(), 3);
        assert_eq!(rows[1], vec!["Amazon".to_string(), "₹20,499".into(), "".into()], "marks dropped in cells");
        assert_eq!(rows[2][2], "extra");
        assert_eq!(blocks[2], Block::Para(vec![s("Done.", false, false)]));
    }

    #[test]
    fn a_table_without_a_rule_row_and_code_fences() {
        let blocks = parse("| a | b |\n| 1 | 2 |\n```\nlet x = 1;\n```");
        assert_eq!(blocks[0], Block::Table { header: vec!["a".into(), "b".into()], rows: vec![vec!["1".into(), "2".into()]] });
        assert_eq!(blocks[1], Block::Code("let x = 1;".into()));
    }
}
