package kindergarten

import (
	"errors"
	"sort"
	"strings"
)

// Define the Garden type here.
type Garden struct {
	plants map[string][]rune
}

// The diagram argument starts each row with a '\n'.  This allows Go's
// raw string literals to present diagrams in source code nicely as two
// rows flush left, for example,
//
//     diagram := `
//     VVCCGG
//     VVCCGG`

func NewGarden(diagram string, children []string) (*Garden, error) {
	// Validate children for duplicates
	seen := make(map[string]bool)
	for _, child := range children {
		if seen[child] {
			return nil, errors.New("duplicate child name")
		}
		seen[child] = true
	}

	// Sort children alphabetically to assign cups correctly
	sortedChildren := make([]string, len(children))
	copy(sortedChildren, children)
	sort.Strings(sortedChildren)

	// Parse diagram
	// The diagram string usually starts with a newline if using raw strings as per comment,
	// or might just contain the rows. The comment says "starts each row with a '\n'".
	// Let's split by newline and filter out empty lines if any.
	rows := strings.Split(diagram, "\n")
	var actualRows []string
	for _, row := range rows {
		if row != "" {
			actualRows = append(actualRows, row)
		}
	}

	if len(actualRows) != 2 {
		return nil, errors.New("invalid diagram format")
	}

	if len(actualRows[0]) != len(actualRows[1]) {
		return nil, errors.New("rows are not equal length")
	}

	// Validate diagram characters
	validChars := map[rune]bool{
		'G': true,
		'C': true,
		'R': true,
		'V': true,
	}

	for _, row := range actualRows {
		for _, char := range row {
			if !validChars[char] {
				return nil, errors.New("invalid cup code")
			}
		}
	}

	// Each child gets 2 cups per row.
	// Cups are assigned in order of sorted children names.
	// Child 0 (Alice) gets cups at index 0,1 in row 1 and 0,1 in row 2.
	// Child 1 (Bob) gets cups at index 2,3 in row 1 and 2,3 in row 2.
	// etc.

	garden := &Garden{
		plants: make(map[string][]rune),
	}

	for i, child := range sortedChildren {
		startIdx := i * 2
		if startIdx+2 > len(actualRows[0]) {
			return nil, errors.New("diagram too small for number of children")
		}

		plants := []rune{
			rune(actualRows[0][startIdx]),
			rune(actualRows[0][startIdx+1]),
			rune(actualRows[1][startIdx]),
			rune(actualRows[1][startIdx+1]),
		}
		garden.plants[child] = plants
	}

	return garden, nil
}

func (g *Garden) Plants(child string) ([]string, bool) {
	plants, ok := g.plants[child]
	if !ok {
		return nil, false
	}

	result := make([]string, len(plants))
	for i, p := range plants {
		switch p {
		case 'G':
			result[i] = "grass"
		case 'C':
			result[i] = "clover"
		case 'R':
			result[i] = "radishes"
		case 'V':
			result[i] = "violets"
		default:
			// Should not happen if input is valid
			result[i] = "unknown"
		}
	}

	return result, true
}
