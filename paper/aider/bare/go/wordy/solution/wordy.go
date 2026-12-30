package wordy

import (
	"strconv"
	"strings"
)

func Answer(question string) (int, bool) {
	if !strings.HasPrefix(question, "What is ") {
		return 0, false
	}

	// Remove the trailing "?" if present
	cleaned := strings.TrimSuffix(question, "?")
	
	// Remove the prefix "What is "
	remainder := strings.TrimPrefix(cleaned, "What is ")
	
	if remainder == "" {
		return 0, false
	}

	words := strings.Fields(remainder)
	
	if len(words) == 0 {
		return 0, false
	}

	// Parse the first number
	if words[0] == "plus" || words[0] == "minus" || words[0] == "multiplied" || words[0] == "divided" {
		return 0, false
	}

	result, err := strconv.Atoi(words[0])
	if err != nil {
		return 0, false
	}

	// Process remaining words
	i := 1
	for i < len(words) {
		op := words[i]
		
		var operator rune
		switch op {
		case "plus":
			operator = '+'
		case "minus":
			operator = '-'
		case "multiplied":
			if i+1 < len(words) && words[i+1] == "by" {
				i++
			} else {
				return 0, false
			}
			operator = '*'
		case "divided":
			if i+1 < len(words) && words[i+1] == "by" {
				i++
			} else {
				return 0, false
			}
			operator = '/'
		default:
			return 0, false
		}

		i++
		if i >= len(words) {
			return 0, false
		}

		numStr := words[i]
		num, err := strconv.Atoi(numStr)
		if err != nil {
			return 0, false
		}

		switch operator {
		case '+':
			result += num
		case '-':
			result -= num
		case '*':
			result *= num
		case '/':
			result /= num
		}

		i++
	}

	return result, true
}
