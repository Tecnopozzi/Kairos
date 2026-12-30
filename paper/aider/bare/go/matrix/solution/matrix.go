package matrix

import (
	"errors"
	"strconv"
	"strings"
)

// Define the Matrix type here.
type Matrix [][]int

func New(s string) (Matrix, error) {
	lines := strings.Split(s, "\n")
	var matrix Matrix
	expectedLen := -1

	for _, line := range lines {
		fields := strings.Fields(line)
		
		// If a line has no fields, it's an empty row.
		// In the context of these tests, an empty row is considered invalid
		// because it implies a row of length 0, which conflicts with non-empty rows.
		if len(fields) == 0 {
			return nil, errors.New("rows have different lengths")
		}

		var row []int
		for _, f := range fields {
			val, err := strconv.Atoi(f)
			if err != nil {
				return nil, err
			}
			row = append(row, val)
		}

		if expectedLen == -1 {
			expectedLen = len(row)
		} else {
			if len(row) != expectedLen {
				return nil, errors.New("rows have different lengths")
			}
		}

		matrix = append(matrix, row)
	}

	return matrix, nil
}

// Cols and Rows must return the results without affecting the matrix.
func (m Matrix) Cols() [][]int {
	if len(m) == 0 {
		return [][]int{}
	}
	
	rows := len(m)
	cols := len(m[0])
	
	colsMatrix := make([][]int, cols)
	for i := range colsMatrix {
		colsMatrix[i] = make([]int, rows)
		for j := 0; j < rows; j++ {
			colsMatrix[i][j] = m[j][i]
		}
	}
	
	return colsMatrix
}

func (m Matrix) Rows() [][]int {
	if len(m) == 0 {
		return [][]int{}
	}
	
	// Return a copy of the rows
	result := make([][]int, len(m))
	for i, row := range m {
		result[i] = make([]int, len(row))
		copy(result[i], row)
	}
	
	return result
}

func (m Matrix) Set(row, col, val int) bool {
	if row < 0 || row >= len(m) {
		return false
	}
	if col < 0 || col >= len(m[row]) {
		return false
	}
	
	m[row][col] = val
	return true
}
