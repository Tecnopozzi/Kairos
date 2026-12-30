package connect

import (
	"strings"
)

func ResultOf(lines []string) (string, error) {
	if len(lines) == 0 {
		return "", nil
	}

	// Parse the board into a 2D slice of runes for easier access
	var board [][]rune
	for _, line := range lines {
		// Remove leading spaces to align columns
		cleaned := strings.TrimSpace(line)
		board = append(board, []rune(cleaned))
	}

	// Check for 'O' winning (Top to Bottom)
	if hasWon(board, 'O') {
		return "O", nil
	}

	// Check for 'X' winning (Left to Right)
	if hasWon(board, 'X') {
		return "X", nil
	}

	return "", nil
}

func hasWon(board [][]rune, player rune) bool {
	rows := len(board)
	if rows == 0 {
		return false
	}

	// Determine start and end conditions based on player
	// 'O' starts at top row (row 0) and ends at bottom row (row rows-1)
	// 'X' starts at left column (col 0) and ends at right column (col cols-1)
	
	// Find max width to handle jagged arrays if any (though input is usually regular)
	maxCols := 0
	for _, r := range board {
		if len(r) > maxCols {
			maxCols = len(r)
		}
	}

	visited := make([][]bool, rows)
	for i := range visited {
		visited[i] = make([]bool, maxCols)
	}

	// Queue for BFS: store (row, col)
	type pos struct {
		r, c int
	}
	var queue []pos

	// Initialize queue with starting positions
	for c := 0; c < maxCols; c++ {
		for r := 0; r < rows; r++ {
			if r >= len(board) || c >= len(board[r]) {
				continue
			}
			if board[r][c] != player {
				continue
			}

			isStart := false
			if player == 'O' && r == 0 {
				isStart = true
			} else if player == 'X' && c == 0 {
				isStart = true
			}

			if isStart {
				queue = append(queue, pos{r, c})
				visited[r][c] = true
			}
		}
	}

	// Hexagonal neighbors offsets
	// In a skewed grid representation (where each row is shifted),
	// the neighbors of (r, c) are:
	// (r-1, c-1), (r-1, c)
	// (r, c-1),           (r, c+1)
	// (r+1, c),   (r+1, c+1)
	neighbors := []struct{ dr, dc int }{
		{-1, -1}, {-1, 0},
		{0, -1},  {0, 1},
		{1, 0},   {1, 1},
	}

	for len(queue) > 0 {
		curr := queue[0]
		queue = queue[1:]

		// Check if reached end condition
		if player == 'O' && curr.r == rows-1 {
			return true
		}
		if player == 'X' && curr.c == len(board[curr.r])-1 {
			return true
		}

		for _, n := range neighbors {
			nr, nc := curr.r+n.dr, curr.c+n.dc
			
			// Check bounds
			if nr < 0 || nr >= rows || nc < 0 || nc >= len(board[nr]) {
				continue
			}
			
			// Check if visited
			if visited[nr][nc] {
				continue
			}

			// Check if stone belongs to player
			if board[nr][nc] != player {
				continue
			}

			visited[nr][nc] = true
			queue = append(queue, pos{nr, nc})
		}
	}

	return false
}
