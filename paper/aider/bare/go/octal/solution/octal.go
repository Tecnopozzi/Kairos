package octal

import (
	"errors"
	"strconv"
)

func ParseOctal(input string) (int64, error) {
	var result int64
	for _, r := range input {
		digit, err := strconv.ParseInt(string(r), 10, 64)
		if err != nil || digit < 0 || digit > 7 {
			return 0, errors.New("invalid octal digit")
		}
		result = result*8 + int64(digit)
	}
	return result, nil
}
