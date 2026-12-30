package hexadecimal

import (
	"errors"
)

func ParseHex(in string) (int64, error) {
	if len(in) == 0 {
		return 0, errors.New("invalid hexadecimal")
	}

	var result int64 = 0
	for _, char := range in {
		var digit int64
		switch {
		case char >= '0' && char <= '9':
			digit = int64(char - '0')
		case char >= 'a' && char <= 'f':
			digit = int64(char - 'a' + 10)
		case char >= 'A' && char <= 'F':
			digit = int64(char - 'A' + 10)
		default:
			return 0, errors.New("invalid hexadecimal")
		}
		result = result*16 + digit
	}

	return result, nil
}

func HandleErrors(in string) error {
	_, err := ParseHex(in)
	return err
}
