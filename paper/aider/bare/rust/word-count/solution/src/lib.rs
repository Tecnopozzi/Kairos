use std::collections::HashMap;

/// Count occurrences of words.
pub fn word_count(words: &str) -> HashMap<String, u32> {
    let mut counts = HashMap::new();
    
    // Split by whitespace first to get potential words, then clean them up.
    // However, punctuation can be attached to words. 
    // A better approach is to iterate through characters and build words.
    
    let mut current_word = String::new();
    
    for c in words.chars() {
        if c.is_alphanumeric() || (c == '\'' && !current_word.is_empty()) {
            // If it's an apostrophe, we only keep it if it's part of a contraction (inside a word).
            // We need to be careful not to include leading/trailing apostrophes.
            // But since we are building the word char by char, we can just append.
            // We will handle stripping leading/trailing apostrophes later or during processing.
            // Actually, simpler: only keep alphanumeric and apostrophe.
            // But we must ensure apostrophes are only kept if they are "inside" the word.
            
            // Let's just collect all alphanumeric and apostrophe characters.
            current_word.push(c.to_ascii_lowercase());
        } else {
            // Separator encountered
            if !current_word.is_empty() {
                // Clean the word: remove leading and trailing apostrophes
                let cleaned = current_word.trim_matches('\'');
                if !cleaned.is_empty() {
                    *counts.entry(cleaned.to_string()).or_insert(0) += 1;
                }
                current_word.clear();
            }
        }
    }
    
    // Handle the last word if any
    if !current_word.is_empty() {
        let cleaned = current_word.trim_matches('\'');
        if !cleaned.is_empty() {
            *counts.entry(cleaned.to_string()).or_insert(0) += 1;
        }
    }
    
    counts
}
