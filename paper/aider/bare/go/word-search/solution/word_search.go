package wordsearch

import (
	"errors"
)

func Solve(words []string, puzzle []string) (map[string][2][2]int, error) {
	if len(puzzle) == 0 {
		return nil, nil
	}

	rows := len(puzzle)
	cols := len(puzzle[0])

	result := make(map[string][2][2]int)

	// Directions: dx, dy
	// (1, 0) right
	// (-1, 0) left
	// (0, 1) down
	// (0, -1) up
	// (1, 1) down-right
	// (1, -1) up-right
	// (-1, 1) down-left
	// (-1, -1) up-left
	directions := [][2]int{
		{1, 0}, {-1, 0}, {0, 1}, {0, -1},
		{1, 1}, {1, -1}, {-1, 1}, {-1, -1},
	}

	for _, word := range words {
		found := false
		for r := 0; r < rows && !found; r++ {
			for c := 0; c < cols && !found; c++ {
				if puzzle[r][c] == word[0] {
					for _, d := range directions {
						if match(word, puzzle, r, c, d, rows, cols) {
							result[word] = [2][2]int{{c, r}, {c + (len(word)-1)*d[0], r + (len(word)-1)*d[1]}}
							found = true
							break
						}
					}
				}
			}
		}
		if !found {
			return nil, errors.New("word not found")
		}
	}

	return result, nil
}

func match(word string, puzzle []string, startR, startC int, dir [2]int, rows, cols int) bool {
	for i := 0; i < len(word); i++ {
		r := startR + i*dir[1]
		c := startC + i*dir[0]
		if r < 0 || r >= rows || c < 0 || c >= cols {
			return false
		}
		if puzzle[r][c] != word[i] {
			return false
		}
	}
	return true
}
