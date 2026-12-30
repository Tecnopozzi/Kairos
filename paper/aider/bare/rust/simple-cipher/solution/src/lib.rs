use rand::Rng;

pub fn encode(key: &str, s: &str) -> Option<String> {
    if key.is_empty() || !key.chars().all(|c| c.is_ascii_lowercase()) {
        return None;
    }
    let key_chars: Vec<char> = key.chars().collect();
    let key_len = key_chars.len();
    let mut key_index = 0;
    let result: String = s
        .chars()
        .filter(|c| c.is_ascii_alphabetic())
        .map(|c| {
            let shift = key_chars[key_index % key_len] as usize - 'a' as usize;
            key_index += 1;
            let base = if c.is_ascii_lowercase() { 'a' } else { 'A' };
            let offset = (c as usize - base as usize + shift) % 26;
            (base as usize + offset) as u8 as char
        })
        .collect();
    Some(result)
}

pub fn decode(key: &str, s: &str) -> Option<String> {
    if key.is_empty() || !key.chars().all(|c| c.is_ascii_lowercase()) {
        return None;
    }
    let key_chars: Vec<char> = key.chars().collect();
    let key_len = key_chars.len();
    let mut key_index = 0;
    let result: String = s
        .chars()
        .filter(|c| c.is_ascii_alphabetic())
        .map(|c| {
            let shift = key_chars[key_index % key_len] as usize - 'a' as usize;
            key_index += 1;
            let base = if c.is_ascii_lowercase() { 'a' } else { 'A' };
            let offset = (c as usize - base as usize + 26 - shift) % 26;
            (base as usize + offset) as u8 as char
        })
        .collect();
    Some(result)
}

pub fn encode_random(s: &str) -> (String, String) {
    let mut rng = rand::thread_rng();
    let key: String = (0..100)
        .map(|_| rng.gen_range('a'..='z'))
        .collect();
    let encoded = encode(&key, s).unwrap_or_default();
    (key, encoded)
}
