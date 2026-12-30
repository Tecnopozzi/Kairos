package say

import (
	"fmt"
)

func Say(n int64) (string, bool) {
	if n < 0 || n > 999999999999 {
		return "", false
	}
	if n == 0 {
		return "zero", true
	}

	var parts []string
	var scales = []string{"", "thousand", "million", "billion"}

	for i := 0; i < 4; i++ {
		chunk := n % 1000
		n = n / 1000
		
		if chunk == 0 && n == 0 {
			break
		}
		
		if chunk > 0 {
			word := chunkToWords(chunk)
			if scales[i] != "" {
				word = word + " " + scales[i]
			}
			parts = append([]string{word}, parts...)
		}
	}

	return fmt.Sprintf("%s", parts[0]), true
}

func chunkToWords(n int64) string {
	if n == 0 {
		return ""
	}

	var parts []string
	
	// Handle hundreds
	if n >= 100 {
		digit := n / 100
		parts = append(parts, smallNumbers[digit]+" hundred")
		n = n % 100
		if n == 0 {
			return parts[0]
		}
	}

	// Handle tens and ones
	if n > 0 {
		if n < 20 {
			parts = append(parts, smallNumbers[n])
		} else {
			tensDigit := n / 10
			onesDigit := n % 10
			tensWord := tens[tensDigit]
			if onesDigit == 0 {
				parts = append(parts, tensWord)
			} else {
				parts = append(parts, tensWord+"-"+smallNumbers[onesDigit])
			}
		}
	}

	return parts[0]
}

var smallNumbers = []string{
	"",
	"one",
	"two",
	"three",
	"four",
	"five",
	"six",
	"seven",
	"eight",
	"nine",
	"ten",
	"eleven",
	"twelve",
	"thirteen",
	"fourteen",
	"fifteen",
	"sixteen",
	"seventeen",
	"eighteen",
	"nineteen",
}

var tens = []string{
	"",
	"",
	"twenty",
	"thirty",
	"forty",
	"fifty",
	"sixty",
	"seventy",
	"eighty",
	"ninety",
}
