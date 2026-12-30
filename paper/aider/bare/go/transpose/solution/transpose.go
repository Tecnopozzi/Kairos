package transpose

import "strings"

func Transpose(input []string) []string {
	if len(input) == 0 {
		return []string{}
	}

	maxLen := 0
	for _, line := range input {
		if len(line) > maxLen {
			maxLen = len(line)
		}
	}

	result := make([]string, maxLen)
	for i := 0; i < maxLen; i++ {
		var sb strings.Builder
		for j := 0; j < len(input); j++ {
			line := input[j]
			if i < len(line) {
				sb.WriteString(string(line[i]))
			} else {
				// Check if there are any rows below this one (higher index)
				// that have a character at this column index.
				hasBelow := false
				for k := j + 1; k < len(input); k++ {
					if i < len(input[k]) {
						hasBelow = true
						break
					}
				}
				if hasBelow {
					sb.WriteString(" ")
				}
			}
		}
		result[i] = sb.String()
	}

	return result
}
