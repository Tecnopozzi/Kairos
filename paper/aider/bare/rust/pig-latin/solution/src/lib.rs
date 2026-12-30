pub fn translate(input: &str) -> String {
    input
        .split_whitespace()
        .map(translate_word)
        .collect::<Vec<_>>()
        .join(" ")
}

fn translate_word(word: &str) -> String {
    let chars: Vec<char> = word.chars().collect();
    let len = chars.len();

    if len == 0 {
        return String::new();
    }

    // Rule 1: Starts with vowel sound
    // Vowels: a, e, i, o, u
    // Special cases: "xr" or "yt" at start
    let is_vowel_start = match chars[0] {
        'a' | 'e' | 'i' | 'o' | 'u' => true,
        _ => false,
    };

    let is_xr_yt_start = if len >= 2 {
        let first_two: String = chars[0..2].iter().collect();
        first_two == "xr" || first_two == "yt"
    } else {
        false
    };

    if is_vowel_start || is_xr_yt_start {
        return format!("{}ay", word);
    }

    // Find the split point for consonant cluster
    // We need to find the first "vowel sound".
    // A vowel sound is:
    // - a, e, i, o, u (unless preceded by 'q' which makes 'qu' a unit)
    // - 'y' if it's not the first letter (Rule 4 implies y acts as vowel after consonants)
    
    let mut split_index = len;
    
    for i in 0..len {
        let c = chars[i];
        
        // Check for 'qu' rule (Rule 3)
        // If we encounter 'u' and the previous char is 'q', then 'u' is not a vowel sound here, 
        // it's part of the consonant cluster 'qu'.
        if c == 'u' && i > 0 && chars[i-1] == 'q' {
            continue;
        }
        
        // Check if current char is a vowel sound
        let is_vowel_sound = match c {
            'a' | 'e' | 'i' | 'o' | 'u' => true,
            'y' if i > 0 => true, // 'y' acts as vowel if not at start
            _ => false,
        };

        if is_vowel_sound {
            split_index = i;
            break;
        }
    }

    // If no vowel sound found, split_index remains len (whole word is consonants?)
    // Actually, if no vowel sound found, it means all chars were treated as consonants.
    // But 'y' at index 0 is a consonant. 'q' is consonant.
    // If word is "rhythm", chars: r, h, y, t, h, m
    // i=0 'r' no
    // i=1 'h' no
    // i=2 'y' yes (i>0). split_index = 2.
    // Prefix: "rh", Suffix: "ythm" -> "ythmrhay". Correct.
    
    // If word is "squ", chars: s, q, u
    // i=0 's' no
    // i=1 'q' no
    // i=2 'u' yes, but prev is 'q'. So continue.
    // Loop ends. split_index = 3.
    // Prefix: "squ", Suffix: "" -> "squay". Correct.
    
    // If word is "quick", chars: q, u, i, c, k
    // i=0 'q' no
    // i=1 'u' yes, but prev is 'q'. continue.
    // i=2 'i' yes. split_index = 2.
    // Prefix: "qu", Suffix: "ick" -> "ickquay". Correct.

    let prefix = &word[..split_index];
    let suffix = &word[split_index..];
    
    format!("{}{}ay", suffix, prefix)
}
