package variablelengthquantity

import "errors"

func EncodeVarint(input []uint32) []byte {
	var result []byte
	for _, n := range input {
		if n == 0 {
			result = append(result, 0)
			continue
		}

		var chunks []byte
		for n > 0 {
			chunks = append([]byte{byte(n & 0x7F)}, chunks...)
			n >>= 7
		}

		for i := range chunks {
			if i < len(chunks)-1 {
				chunks[i] |= 0x80
			}
		}
		result = append(result, chunks...)
	}
	return result
}

func DecodeVarint(input []byte) ([]uint32, error) {
	var result []uint32
	var current uint32
	var incomplete bool

	for _, b := range input {
		incomplete = true
		current = (current << 7) | uint32(b&0x7F)
		if b&0x80 == 0 {
			if incomplete {
				result = append(result, current)
			}
			current = 0
			incomplete = false
		}
	}

	if incomplete {
		return nil, errors.New("incomplete sequence")
	}

	return result, nil
}
