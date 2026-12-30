package scale

import (
	"strings"
)

func Scale(tonic, interval string) []string {
	// Determine if we use sharps or flats based on the tonic
	// Flats: F, Bb, Eb, Ab, Db, Gb, d, g, c, f, bb, eb
	// Sharps: C, G, D, A, E, B, F#, e, b, f#, c#, g#, d#, a (and others not in flat list)
	
	flatTonics := map[string]bool{
		"F":  true,
		"Bb": true,
		"Eb": true,
		"Ab": true,
		"Db": true,
		"Gb": true,
		"d":  true,
		"g":  true,
		"c":  true,
		"f":  true,
		"bb": true,
		"eb": true,
	}
	
	var chromatic []string
	if flatTonics[tonic] {
		chromatic = []string{
			"A", "Bb", "B", "C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab",
		}
	} else {
		chromatic = []string{
			"A", "A#", "B", "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#",
		}
	}
	
	// Normalize tonic to match the case in the chromatic scale for finding the start index
	// The chromatic scales above start with 'A'.
	// We need to find where the tonic appears in the chromatic scale.
	// However, the tonic might be 'A' or 'a'.
	// The chromatic scales are fixed relative to A.
	// We need to rotate the chromatic scale so it starts with the tonic.
	
	// Find index of tonic in chromatic
	// Note: The tonic in the input might be lowercase 'a' or uppercase 'A'.
	// The chromatic arrays use uppercase 'A'.
	// We should look for the normalized version.
	
	normalizedTonic := strings.ToUpper(tonic)
	
	// Special case: if tonic is 'a' (lowercase), it corresponds to 'A' in our sharp scale logic usually,
	// but let's check if it's in the flat list. 'a' is not in flatTonics map keys (which are 'a' lowercase? No, keys are 'd', 'g' etc).
	// Wait, 'a' is not in flatTonics. So 'a' uses sharps.
	// 'A' is not in flatTonics. So 'A' uses sharps.
	
	// Let's find the index of the note in the chromatic scale.
	// We need to handle the case where the tonic is 'A' or 'a'.
	// In the chromatic arrays, the first element is "A".
	
	startIndex := -1
	for i, note := range chromatic {
		// Compare normalized tonic with the note
		// The notes in chromatic are like "A", "A#", "Bb".
		// The tonic is like "A", "A#", "Bb", "a", "a#", "bb".
		
		// Simple string comparison might fail if case differs.
		// But our chromatic arrays use specific casing.
		// Let's assume the tonic matches the note exactly if we normalize properly?
		// Actually, the chromatic arrays are fixed.
		// "A" matches "A". "A#" matches "A#". "Bb" matches "Bb".
		// If tonic is "a", it should match "A" in the sharp scale?
		// The instructions say: "Return all notes in uppercase letters (except for the b for flats) irrespective of the casing of the given tonic."
		// This implies the output notes are standardized.
		// The starting note in the output should be the tonic, but standardized?
		// "Return all notes in uppercase letters... irrespective of the casing of the given tonic."
		// This suggests the output list should have standardized casing.
		// But the first note is the tonic. If tonic is "a", should the first note be "A" or "a"?
		// "irrespective of the casing of the given tonic" usually means the output is normalized.
		// Let's look at the example: "starting with G". Output starts with "G".
		// If tonic is "a", output likely starts with "A".
		
		// Let's check if the note in chromatic matches the tonic (case-insensitive for the letter part, but sharps/flats are specific).
		// Actually, since we selected the chromatic scale based on the tonic, the tonic MUST be in that scale.
		// We just need to find which index it is at.
		
		// Normalize tonic for comparison:
		// If tonic is "bb", it matches "Bb" in flat scale?
		// "bb" -> "Bb"? No, "bb" is B flat. "Bb" is B flat.
		// The string representation in the array is "Bb".
		// The input tonic is "bb".
		// They are not equal.
		
		// Let's create a map of normalized tonic to index?
		// Or just handle the matching logic.
		
		// Since we know the tonic is in the scale, we can just rotate the scale.
		// But we need the correct starting index.
		
		// Let's assume the tonic provided matches the note in the chromatic scale if we normalize the tonic to the format in the chromatic scale.
		// Format in chromatic: Uppercase letter, optional # or b (lowercase b).
		// Input tonic: Can be mixed case.
		
		// Helper to normalize tonic to chromatic format
		normalizeNote := func(t string) string {
			if len(t) == 0 {
				return ""
			}
			first := strings.ToUpper(string(t[0]))
			if len(t) > 1 {
				rest := t[1:]
				// If rest is 'b' or 'B', make it 'b'
				if rest == "B" || rest == "b" {
					return first + "b"
				}
				// If rest is '#', keep it
				if rest == "#" {
					return first + "#"
				}
				// If rest is empty? No, len > 1.
				// If rest is something else?
				return first + rest
			}
			return first
		}
		
		normalizedNote := normalizeNote(tonic)
		if chromatic[i] == normalizedNote {
			startIndex = i
			break
		}
	}
	
	if startIndex == -1 {
		// Should not happen if logic is correct
		return nil
	}
	
	// Rotate the chromatic scale to start with the tonic
	rotatedChromatic := make([]string, len(chromatic))
	for i := 0; i < len(chromatic); i++ {
		rotatedChromatic[i] = chromatic[(startIndex+i)%len(chromatic)]
	}
	
	if interval == "" {
		return rotatedChromatic
	}
	
	// Diatonic scale generation
	var result []string
	result = append(result, rotatedChromatic[0]) // Start with tonic
	
	currentIndex := 0
	for _, char := range interval {
		switch char {
		case 'm':
			currentIndex += 1
		case 'M':
			currentIndex += 2
		case 'A':
			currentIndex += 3
		default:
			continue
		}
		if currentIndex < len(rotatedChromatic) {
			result = append(result, rotatedChromatic[currentIndex])
		} else {
			// Wrap around
			currentIndex = currentIndex % len(rotatedChromatic)
			result = append(result, rotatedChromatic[currentIndex])
		}
	}
	
	return result
}
