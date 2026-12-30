package cryptosquare

import (
	"math"
	"strings"
	"unicode"
)

func Encode(pt string) string {
	// Normalize the input: remove spaces and punctuation, down-case
	var normalized strings.Builder
	for _, r := range pt {
		if unicode.IsLetter(r) || unicode.IsDigit(r) {
			normalized.WriteRune(unicode.ToLower(r))
		}
	}
	
	cleaned := normalized.String()
	length := len(cleaned)
	
	if length == 0 {
		return ""
	}
	
	// Calculate dimensions c (columns) and r (rows)
	// c >= r, c - r <= 1, r * c >= length
	c := int(math.Ceil(math.Sqrt(float64(length))))
	r := int(math.Ceil(float64(length) / float64(c)))
	
	// Pad the cleaned string with spaces to fit the rectangle r x c
	padded := cleaned
	for len(padded) < r*c {
		padded += " "
	}
	
	// Read down the columns to form chunks
	// The output consists of c chunks, each of length r
	var chunks []string
	for col := 0; col < c; col++ {
		var chunk strings.Builder
		for row := 0; row < r; row++ {
			chunk.WriteByte(padded[row*c+col])
		}
		chunks = append(chunks, chunk.String())
	}
	
	return strings.Join(chunks, " ")
}
