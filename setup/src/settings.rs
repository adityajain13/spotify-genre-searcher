//! The settings file the app reads: UTF-8, a [settings] section, and the keys the app needs.
//! Only the lines this changes are touched. Every other line, comment and byte order mark stays.

const SECTION: &str = "settings";
const BOM: char = '\u{feff}';

/// A Spotify Client ID: 32 hexadecimal characters.
pub fn is_client_id(text: &str) -> bool {
    text.len() == 32 && text.bytes().all(|b| b.is_ascii_hexdigit())
}

/// The Client ID in settings text, or None when it is missing or blank.
pub fn client_id_in(text: &str) -> Option<String> {
    let lines: Vec<&str> = text.strip_prefix(BOM).unwrap_or(text).lines().collect();
    let start = lines.iter().position(|l| is_section(l))?;
    lines[start + 1..]
        .iter()
        .take_while(|l| !l.trim_start().starts_with('['))
        .find(|l| key_of(l).as_deref() == Some("client_id"))
        .and_then(|l| l.split_once('=').map(|(_, v)| v.trim().to_string()))
        .filter(|v| !v.is_empty())
}

/// Puts the Client ID in the settings text. `None` keeps the one already there. A missing
/// section is added at the end, and missing keys are added at the top of the section, with the
/// values the app uses when they are not set: a blank device name and the window.
pub fn with_client_id(text: &str, client_id: Option<&str>) -> String {
    let had_bom = text.starts_with(BOM);
    let body = text.strip_prefix(BOM).unwrap_or(text);
    let eol = if body.contains("\r\n") { "\r\n" } else { "\n" };
    let mut lines: Vec<String> = body.lines().map(str::to_string).collect();

    let start = match lines.iter().position(|l| is_section(l)) {
        Some(at) => at,
        None => {
            if lines.last().is_some_and(|l| !l.trim().is_empty()) {
                lines.push(String::new());
            }
            lines.push(format!("[{SECTION}]"));
            lines.len() - 1
        }
    };
    let end = start
        + 1
        + lines[start + 1..]
            .iter()
            .take_while(|l| !l.trim_start().starts_with('['))
            .count();

    // Keys already in the section: the Client ID is replaced, the others keep their values.
    let mut found = Vec::new();
    for line in &mut lines[start + 1..end] {
        let Some(key) = key_of(line) else { continue };
        match key.as_str() {
            "client_id" => {
                if let Some(id) = client_id {
                    *line = format!("client_id = {id}");
                }
                found.push("client_id");
            }
            "device_name" => found.push("device_name"),
            "open_in" => found.push("open_in"),
            _ => {}
        }
    }

    let mut added = Vec::new();
    if let Some(id) = client_id {
        if !found.contains(&"client_id") {
            added.push(format!("client_id = {id}"));
        }
    }
    if !found.contains(&"device_name") {
        added.push("device_name =".to_string());
    }
    if !found.contains(&"open_in") {
        added.push("open_in = window".to_string());
    }
    lines.splice(start + 1..start + 1, added);

    let mut out = String::new();
    if had_bom {
        out.push(BOM);
    }
    for line in &lines {
        out.push_str(line);
        out.push_str(eol);
    }
    out
}

fn is_section(line: &str) -> bool {
    let t = line.trim();
    t.starts_with('[') && t.ends_with(']') && t[1..t.len() - 1].trim().eq_ignore_ascii_case(SECTION)
}

/// The lower-cased key of a `key = value` line, or None for a comment, a blank line or other text.
fn key_of(line: &str) -> Option<String> {
    let t = line.trim_start();
    if t.starts_with(';') || t.starts_with('#') {
        return None;
    }
    let (key, _) = t.split_once('=')?;
    Some(key.trim().to_ascii_lowercase())
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "0123456789abcdef0123456789abcdef";
    const OTHER: &str = "fedcba9876543210fedcba9876543210";

    #[test]
    fn an_empty_file_gets_the_section_and_its_keys() {
        assert_eq!(
            with_client_id("", Some(ID)),
            format!("[settings]\nclient_id = {ID}\ndevice_name =\nopen_in = window\n")
        );
        assert_eq!(
            client_id_in(&with_client_id("", Some(ID))).as_deref(),
            Some(ID)
        );
    }

    #[test]
    fn an_existing_file_keeps_its_other_lines() {
        let before = "; my note\n[settings]\nclient_id = old\ndevice_name = Desk\nopen_in = browser\n\n[other]\nkeep = yes\n";
        let after = with_client_id(before, Some(ID));
        assert_eq!(
            after,
            format!("; my note\n[settings]\nclient_id = {ID}\ndevice_name = Desk\nopen_in = browser\n\n[other]\nkeep = yes\n")
        );
    }

    #[test]
    fn crlf_line_endings_stay_crlf() {
        let before = "[settings]\r\n; keep me\r\nclient_id = old\r\ndevice_name = Desk\r\nopen_in = browser\r\n";
        let after = with_client_id(before, Some(ID));
        assert_eq!(
            after,
            format!("[settings]\r\n; keep me\r\nclient_id = {ID}\r\ndevice_name = Desk\r\nopen_in = browser\r\n")
        );
        assert!(!after.replace("\r\n", "").contains('\n'));
    }

    #[test]
    fn a_byte_order_mark_stays_and_the_keys_are_still_found() {
        let before = "\u{feff}[settings]\nopen_in = browser\n";
        let after = with_client_id(before, Some(ID));
        assert!(after.starts_with('\u{feff}'));
        assert_eq!(client_id_in(&after).as_deref(), Some(ID));
        assert!(after.contains("open_in = browser\n"), "{after}");
        assert!(after.contains("device_name =\n"), "{after}");
    }

    #[test]
    fn a_missing_section_is_added_after_what_is_there() {
        let after = with_client_id("[other]\nkeep = 1\n", Some(ID));
        assert_eq!(
            after,
            format!("[other]\nkeep = 1\n\n[settings]\nclient_id = {ID}\ndevice_name =\nopen_in = window\n")
        );
    }

    #[test]
    fn no_id_keeps_the_one_there() {
        let before = "[settings]\nclient_id = keep\n";
        assert_eq!(
            client_id_in(&with_client_id(before, None)).as_deref(),
            Some("keep")
        );
        assert_eq!(client_id_in(&with_client_id("", None)), None);
    }

    #[test]
    fn a_new_id_replaces_the_old_one() {
        let once = with_client_id(&with_client_id("", Some(ID)), Some(OTHER));
        assert_eq!(client_id_in(&once).as_deref(), Some(OTHER));
        assert_eq!(once.matches("client_id").count(), 1);
    }

    #[test]
    fn only_a_real_id_is_accepted() {
        assert!(is_client_id(ID));
        assert!(is_client_id("ABCDEF0123456789ABCDEF0123456789"));
        assert!(!is_client_id(""));
        assert!(!is_client_id("0123456789abcdef0123456789abcde"));
        assert!(!is_client_id("0123456789abcdef0123456789abcdeg"));
    }
}
