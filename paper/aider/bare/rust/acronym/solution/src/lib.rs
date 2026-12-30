pub fn abbreviate(phrase: &str) -> String {
    let mut acronym = String::new();

    // Split by whitespace and hyphens
    let words: Vec<&str> = phrase.split(|c: char| c.is_whitespace() || c == '-').collect();

    for word in words {
        if word.is_empty() {
            continue;
        }

        // Clean the word: remove all punctuation (non-alphanumeric)
        // We keep alphabetic and numeric characters.
        let cleaned_word: String = word.chars()
            .filter(|c| c.is_alphabetic() || c.is_numeric())
            .collect();
            
        if cleaned_word.is_empty() {
            continue;
        }

        let mut word_chars = cleaned_word.chars().peekable();

        if let Some(first) = word_chars.next() {
            acronym.push(first.to_ascii_uppercase());

            let mut prev_was_uppercase = first.is_uppercase();

            while let Some(c) = word_chars.next() {
                let is_upper = c.is_uppercase();

                if is_upper && !prev_was_uppercase {
                    // Transition from lower to upper indicates a new word in CamelCase
                    acronym.push(c);
                }

                prev_was_uppercase = is_upper;
            }
        }
    }

    acronym
}
