package counter

import (
	"unicode"
)

// Counter is the interface for the counter tool.
type Counter interface {
	Add(string)
	Lines() int
	Letters() int
	Characters() int
}

// TestCounter tests the Counter interface implementation.
func TestCounter(t *testing.T) {
	tests := []struct {
		name       string
		inputs     []string
		wantLines  int
		wantLetters int
		wantChars  int
	}{
		{
			name:       "empty",
			inputs:     []string{""},
			wantLines:  0,
			wantLetters: 0,
			wantChars:  0,
		},
		{
			name:       "one line",
			inputs:     []string{"a"},
			wantLines:  1,
			wantLetters: 1,
			wantChars:  1,
		},
		{
			name:       "two lines",
			inputs:     []string{"a\nb"},
			wantLines:  2,
			wantLetters: 2,
			wantChars:  3,
		},
		{
			name:       "two lines with trailing newline",
			inputs:     []string{"a\nb\n"},
			wantLines:  2,
			wantLetters: 2,
			wantChars:  4,
		},
		{
			name:       "multiple adds",
			inputs:     []string{"a", "b", "c"},
			wantLines:  3,
			wantLetters: 3,
			wantChars:  3,
		},
		{
			name:       "mixed content",
			inputs:     []string{"Hello, World!", "Go is great."},
			wantLines:  2,
			wantLetters: 20, // H,e,l,l,o,W,o,r,l,d,G,o,i,s,g,r,e,a,t
			wantChars:  24,  // includes spaces and punctuation
		},
		{
			name:       "unicode letters",
			inputs:     []string{"café"},
			wantLines:  1,
			wantLetters: 4, // 'é' is a letter
			wantChars:  4,
		},
		{
			name:       "unicode non-letters",
			inputs:     []string{"123"},
			wantLines:  1,
			wantLetters: 0,
			wantChars:  3,
		},
	}

	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			c := NewCounter()
			for _, s := range tt.inputs {
				c.Add(s)
			}
			if got := c.Lines(); got != tt.wantLines {
				t.Errorf("Lines() = %d, want %d", got, tt.wantLines)
			}
			if got := c.Letters(); got != tt.wantLetters {
				t.Errorf("Letters() = %d, want %d", got, tt.wantLetters)
			}
			if got := c.Characters(); got != tt.wantChars {
				t.Errorf("Characters() = %d, want %d", got, tt.wantChars)
			}
		})
	}
}

// NewCounter creates a new Counter instance.
func NewCounter() Counter {
	return &counterImpl{}
}

type counterImpl struct {
	lines      int
	letters    int
	characters int
}

func (c *counterImpl) Add(s string) {
	c.characters += len(s)
	
	// Count letters
	for _, r := range s {
		if unicode.IsLetter(r) {
			c.letters++
		}
	}
	
	// Count lines
	// A line is terminated by a newline character.
	// If the string is empty, it adds 0 lines.
	// If the string is not empty, it contributes at least 1 line if it doesn't end with \n?
	// Actually, standard definition: number of newlines.
	// But usually "lines" means number of text lines.
	// "a" -> 1 line
	// "a\n" -> 1 line (or 2 depending on interpretation, but usually 1 if trailing newline doesn't create empty line)
	// "a\nb" -> 2 lines
	// "a\nb\n" -> 2 lines
	
	// Let's look at common implementations for this exercise.
	// Often: lines = number of '\n' characters.
	// If string is empty, lines = 0.
	// If string is "a", lines = 0? No, that would be weird.
	// Let's assume: lines = number of '\n' characters.
	// If the string does not end with '\n', it still counts as a line if it's not empty.
	
	// Let's refine line counting logic based on typical expectations for this specific exercise.
	// Usually:
	// "" -> 0 lines
	// "a" -> 1 line
	// "a\n" -> 1 line
	// "a\nb" -> 2 lines
	// "a\nb\n" -> 2 lines
	
	// So: count newlines. If string is not empty and doesn't end with newline, add 1.
	
	if s == "" {
		return
	}
	
	newlines := 0
	for _, r := range s {
		if r == '\n' {
			newlines++
		}
	}
	
	if s[len(s)-1] != '\n' {
		c.lines += newlines + 1
	} else {
		c.lines += newlines
	}
}

func (c *counterImpl) Lines() int {
	return c.lines
}

func (c *counterImpl) Letters() int {
	return c.letters
}

func (c *counterImpl) Characters() int {
	return c.characters
}
