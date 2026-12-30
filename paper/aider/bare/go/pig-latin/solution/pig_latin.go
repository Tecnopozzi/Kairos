package piglatin

import (
	"strings"
)

func Sentence(sentence string) string {
	words := strings.Fields(sentence)
	for i, word := range words {
		words[i] = Translate(word)
	}
	return strings.Join(words, " ")
}

func Translate(word string) string {
	if startsWithVowelSound(word) {
		return word + "ay"
	}

	// Find the index of the first sound group (consonant cluster)
	// We need to find where the "sound" starts.
	// The sound starts at the first vowel that is not part of a "qu" cluster or preceded by consonants in a way that keeps 'y' as consonant.
	// Actually, simpler: find the split point.
	// The split point is the index where the consonant cluster ends and the vowel sound begins.
	
	// Let's iterate to find the split index.
	splitIndex := 0
	for i, r := range word {
		if isVowel(r) {
			// Check for 'qu' rule: if previous char is 'u' and current is 'u', we might have passed 'qu'.
			// But actually, 'qu' is treated as consonants. So if we see 'u', we check if previous was 'q'.
			// If so, this 'u' is part of the consonant cluster.
			if r == 'u' && i > 0 && word[i-1] == 'q' {
				continue
			}
			// If we hit a vowel, the consonant cluster ends here.
			splitIndex = i
			break
		} else if r == 'y' {
			// 'y' is a vowel if it's not the first letter.
			if i > 0 {
				splitIndex = i
				break
			}
			// If 'y' is the first letter, it's a consonant. Continue.
		}
		// If it's a consonant, continue.
	}
	
	// If no vowel sound found (e.g., "rhythm" -> 'y' is vowel), splitIndex should be set.
	// In "rhythm", 'y' is at index 2. i=2 > 0, so splitIndex = 2. Correct.
	// In "my", 'y' is at index 1. i=1 > 0, so splitIndex = 1. Correct.
	// In "quick", 'u' is at index 1. i=1. Previous is 'q'. So continue. Next is 'i' at index 2. Vowel. splitIndex = 2. Correct.
	// In "square", 'q' at 0, 'u' at 1 (skip), 'a' at 2. Vowel. splitIndex = 2. Correct.
	
	if splitIndex == 0 {
		// This case should ideally not happen for valid English words in this context, 
		// but if it does, treat whole word as consonants? Or maybe it's all vowels?
		// If it's all vowels, startsWithVowelSound would have caught it.
		// If it's consonants only, e.g. "shh", splitIndex remains 0.
		// Rule 2: move consonants to end.
		return word + "ay"
	}

	prefix := word[:splitIndex]
	suffix := word[splitIndex:]
	return suffix + prefix + "ay"
}

func startsWithVowelSound(word string) bool {
	// Rule 1: If a word begins with a vowel, or starts with "xr" or "yt"
	if len(word) == 0 {
		return false
	}
	
	first := rune(word[0])
	if isVowel(first) {
		return true
	}
	
	if len(word) >= 2 {
		if word[0] == 'x' && word[1] == 'r' {
			return true
		}
		if word[0] == 'y' && word[1] == 't' {
			return true
		}
	}
	
	return false
}

func isVowel(r rune) bool {
	return r == 'a' || r == 'e' || r == 'i' || r == 'o' || r == 'u'
}
