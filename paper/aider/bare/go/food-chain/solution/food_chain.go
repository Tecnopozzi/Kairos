package foodchain

import (
	"fmt"
	"strings"
)

type animal struct {
	name   string
	action string
}

var animals = []animal{
	{
		name:   "fly",
		action: "",
	},
	{
		name:   "spider",
		action: "It wriggled and jiggled and tickled inside her.",
	},
	{
		name:   "bird",
		action: "How absurd to swallow a bird!",
	},
	{
		name:   "cat",
		action: "Imagine that, to swallow a cat!",
	},
	{
		name:   "dog",
		action: "What a hog, to swallow a dog!",
	},
	{
		name:   "goat",
		action: "Just opened her throat and swallowed a goat!",
	},
	{
		name:   "cow",
		action: "I don't know how she swallowed a cow!",
	},
	{
		name:   "horse",
		action: "She's dead, of course!",
	},
}

func Verse(v int) string {
	if v < 1 || v > 8 {
		return ""
	}

	idx := v - 1
	animal := animals[idx]
	var sb strings.Builder

	sb.WriteString(fmt.Sprintf("I know an old lady who swallowed a %s.\n", animal.name))

	if animal.action != "" {
		sb.WriteString(fmt.Sprintf("%s\n", animal.action))
	}

	if v == 8 {
		return sb.String()
	}

	for i := idx; i > 0; i-- {
		sb.WriteString("She swallowed the ")
		sb.WriteString(animals[i].name)
		sb.WriteString(" to catch the ")
		sb.WriteString(animals[i-1].name)
		if i-1 == 1 {
			sb.WriteString(" that wriggled and jiggled and tickled inside her")
		}
		sb.WriteString(".\n")
	}

	sb.WriteString("I don't know why she swallowed the fly. Perhaps she'll die.")

	return sb.String()
}

func Verses(start, end int) string {
	var verses []string
	for i := start; i <= end; i++ {
		verses = append(verses, Verse(i))
	}
	return strings.Join(verses, "\n\n") + "\n"
}

func Song() string {
	return Verses(1, 8)
}
