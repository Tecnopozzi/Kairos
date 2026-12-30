package trinary

import (
	"errors"
	"strconv"
)

func ParseTrinary(arg string) (uint64, error) {
	var result uint64 = 0
	for _, c := range arg {
		digit, err := strconv.Atoi(string(c))
		if err != nil || digit < 0 || digit > 2 {
			return 0, errors.New("invalid trinary digit")
		}
		
		// Check for overflow before multiplication: result * 3
		// Max uint64 is 18446744073709551615
		if result > (18446744073709551615 / 3) {
			return 0, errors.New("overflow")
		}
		result = result * 3
		
		// Check for overflow before addition: result + digit
		if result > uint64(digit) && result > 18446744073709551615-uint64(digit) {
			return 0, errors.New("overflow")
		}
		result += uint64(digit)
	}
	return result, nil
}
