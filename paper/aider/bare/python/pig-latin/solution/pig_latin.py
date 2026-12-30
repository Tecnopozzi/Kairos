def translate(text):
    def translate_word(word):
        if word.startswith(('xr', 'yt')):
            return word + 'ay'
        
        vowels = 'aeiou'
        
        # Rule 1: Starts with a vowel sound
        if word[0] in vowels:
            return word + 'ay'
        
        # Find the index where the consonant cluster ends
        # We need to handle 'qu' and 'y' specially
        
        i = 0
        while i < len(word):
            char = word[i]
            
            # Rule 3: Handle 'qu'
            if char == 'q' and i + 1 < len(word) and word[i+1] == 'u':
                # 'qu' is treated as a consonant block
                # Move everything up to and including 'u' to the end
                return word[i+2:] + word[:i+2] + 'ay'
            
            # Rule 4: Handle 'y'
            # 'y' acts as a vowel if it's not the first letter
            if char == 'y' and i > 0:
                # The consonant cluster is everything before this 'y'
                return word[i:] + word[:i] + 'ay'
            
            # If we hit a standard vowel, the consonant cluster is everything before it
            if char in vowels:
                return word[i:] + word[:i] + 'ay'
            
            i += 1
            
        # If no vowel found (shouldn't happen for valid English words in this context),
        # treat whole word as consonant cluster? Or just return as is + ay?
        # Based on rules, if it starts with consonants, move them.
        # If the loop finishes, it means we went through all chars without finding a vowel or 'y' acting as vowel.
        # This implies the word is all consonants.
        return word + 'ay'

    words = text.split()
    translated_words = [translate_word(w) for w in words]
    return ' '.join(translated_words)
