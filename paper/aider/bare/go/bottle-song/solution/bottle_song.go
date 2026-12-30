package bottlesong

import (
	"fmt"
)

func Recite(startBottles, takeDown int) []string {
	verses := []string{}
	for i := 0; i < takeDown; i++ {
		if i > 0 {
			verses = append(verses, "")
		}
		verses = append(verses, verse(startBottles-i))
	}
	return verses
}

func verse(n int) string {
	bottleCountWord := numberToWord(n)
	bottleSingular := "bottle"
	bottlePlural := "bottles"
	if n == 1 {
		bottlePlural = "bottle"
	}
	
	nextBottleCountWord := numberToWord(n - 1)
	
	return fmt.Sprintf("%s green %s hanging on the wall,\n%s green %s hanging on the wall,\nAnd if one green bottle should accidentally fall,\nThere'll be %s green %s hanging on the wall.",
		bottleCountWord, bottlePlural,
		bottleCountWord, bottlePlural,
		nextBottleCountWord, bottleSingular)
}

func numberToWord(n int) string {
	words := []string{
		"no",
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
	}
	if n >= 0 && n < len(words) {
		return words[n]
	}
	return fmt.Sprintf("%d", n)
}
