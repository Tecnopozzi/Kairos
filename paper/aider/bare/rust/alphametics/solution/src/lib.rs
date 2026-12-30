use std::collections::HashMap;

pub fn solve(input: &str) -> Option<HashMap<char, u8>> {
    let mut words = Vec::new();
    for word in input.split_whitespace() {
        let word = word.trim_matches(|c: char| !c.is_alphabetic());
        if !word.is_empty() {
            words.push(word);
        }
    }

    if words.len() < 3 {
        return None;
    }

    // The last word is on the right side of the equation
    let right_word = words.last().unwrap();
    let left_words = &words[..words.len() - 1];

    // Collect all unique letters
    let mut letters: Vec<char> = words
        .iter()
        .flat_map(|w| w.chars())
        .collect::<std::collections::HashSet<_>>()
        .into_iter()
        .collect();
    letters.sort();

    let num_letters = letters.len();
    if num_letters > 10 {
        return None;
    }

    // Identify leading letters (cannot be zero)
    let mut leading_letters = std::collections::HashSet::new();
    for word in &words {
        if word.len() > 1 {
            leading_letters.insert(word.chars().next().unwrap());
        }
    }

    // Calculate weights for each letter
    // Weight = sum of powers of 10 for left side - sum of powers of 10 for right side
    let mut weights = HashMap::new();
    for &c in &letters {
        weights.insert(c, 0i64);
    }

    for word in left_words {
        let mut weight = 1i64;
        for c in word.chars().rev() {
            if let Some(w) = weights.get_mut(&c) {
                *w += weight;
            }
            weight *= 10;
        }
    }

    for word in right_word.chars().rev() {
        if let Some(w) = weights.get_mut(&word) {
            *w -= 1i64;
        }
        // Note: The loop above iterates chars, but we need to process from right to left (least significant digit)
        // Actually, let's re-do the right side calculation properly
    }
    
    // Reset weights and calculate correctly
    for &c in &letters {
        weights.insert(c, 0i64);
    }

    for word in left_words {
        let mut multiplier = 1i64;
        for c in word.chars().rev() {
            if let Some(w) = weights.get_mut(&c) {
                *w += multiplier;
            }
            multiplier *= 10;
        }
    }

    let mut multiplier = 1i64;
    for c in right_word.chars().rev() {
        if let Some(w) = weights.get_mut(&c) {
            *w -= multiplier;
        }
        multiplier *= 10;
    }

    let mut mapping = HashMap::new();
    let mut used_digits = [false; 10];

    // Sort letters by absolute weight descending for better pruning
    let mut sorted_letters = letters.clone();
    sorted_letters.sort_by(|a, b| {
        let wa = weights.get(a).unwrap().abs();
        let wb = weights.get(b).unwrap().abs();
        wb.cmp(&wa)
    });

    if solve_recursive(
        &sorted_letters,
        0,
        &weights,
        &mut mapping,
        &mut used_digits,
        &leading_letters,
    ) {
        Some(mapping)
    } else {
        None
    }
}

fn solve_recursive(
    letters: &[char],
    index: usize,
    weights: &HashMap<char, i64>,
    mapping: &mut HashMap<char, u8>,
    used_digits: &mut [bool; 10],
    leading_letters: &std::collections::HashSet<char>,
) -> bool {
    if index == letters.len() {
        // Check if the sum is zero
        let sum: i64 = mapping
            .iter()
            .map(|(c, d)| weights.get(c).unwrap() * (*d as i64))
            .sum();
        return sum == 0;
    }

    let c = letters[index];
    let is_leading = leading_letters.contains(&c);

    for d in 0..=9 {
        if used_digits[d] {
            continue;
        }
        if d == 0 && is_leading {
            continue;
        }

        mapping.insert(c, d as u8);
        used_digits[d] = true;

        if solve_recursive(letters, index + 1, weights, mapping, used_digits, leading_letters) {
            return true;
        }

        used_digits[d] = false;
        mapping.remove(&c);
    }

    false
}
