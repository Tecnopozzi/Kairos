def recite(start, take=1):
    numbers = [
        "no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"
    ]
    
    def number_to_word(n):
        if n < len(numbers):
            return numbers[n]
        return str(n)

    def capitalize(word):
        return word.capitalize()

    def plural_bottles(count):
        return "bottle" if count == 1 else "bottles"

    verses = []
    for i in range(take):
        current_bottles = start - i
        next_bottles = current_bottles - 1
        
        current_word = number_to_word(current_bottles)
        next_word = number_to_word(next_bottles)
        
        current_capitalized = capitalize(current_word)
        next_lower = next_word  # The next line uses lowercase for the count in "There'll be..."
        
        current_bottle_word = plural_bottles(current_bottles)
        next_bottle_word = plural_bottles(next_bottles)
        
        verse_lines = [
            f"{current_capitalized} green {current_bottle_word} hanging on the wall,",
            f"{current_capitalized} green {current_bottle_word} hanging on the wall,",
            "And if one green bottle should accidentally fall,",
            f"There'll be {next_lower} green {next_bottle_word} hanging on the wall."
        ]
        
        verses.append("\n".join(verse_lines))
        
    return verses
