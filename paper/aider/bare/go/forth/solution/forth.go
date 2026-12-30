package forth

import (
	"errors"
	"strconv"
	"strings"
)

type token struct {
	typ   string // "num", "op", "def"
	val   int    // for numbers
	op    string // for operators and definition names
	body  []token // for definition bodies
}

func Forth(input []string) ([]int, error) {
	var stack []int
	defs := make(map[string][]token)

	for _, line := range input {
		tokens, err := tokenize(strings.ToLower(line))
		if err != nil {
			return nil, err
		}
		err = evaluate(tokens, &stack, defs)
		if err != nil {
			return nil, err
		}
	}

	return stack, nil
}

func tokenize(s string) ([]token, error) {
	var tokens []token
	var current []rune

	for _, r := range s {
		if r == ' ' {
			if len(current) > 0 {
				tok, err := parseToken(string(current))
				if err != nil {
					return nil, err
				}
				tokens = append(tokens, tok)
				current = nil
			}
		} else {
			current = append(current, r)
		}
	}
	if len(current) > 0 {
		tok, err := parseToken(string(current))
		if err != nil {
			return nil, err
		}
		tokens = append(tokens, tok)
	}

	return tokens, nil
}

func parseToken(s string) (token, error) {
	// Check if it's a number
	if num, err := strconv.Atoi(s); err == nil {
		return token{typ: "num", val: num}, nil
	}

	// It's a word
	switch s {
	case "+", "-", "*", "/", "dup", "drop", "swap", "over":
		return token{typ: "op", op: s}, nil
	case ":":
		return token{typ: "colon"}, nil
	case ";":
		return token{typ: "semicolon"}, nil
	default:
		return token{typ: "word", op: s}, nil
	}
}

func evaluate(tokens []token, stack *[]int, defs map[string][]token) error {
	var currentDef []token
	defining := false

	for _, t := range tokens {
		if t.typ == "colon" {
			defining = true
			continue
		}
		if t.typ == "semicolon" {
			if !defining {
				return errors.New("invalid definition")
			}
			if len(currentDef) == 0 {
				return errors.New("empty definition")
			}
			name := currentDef[0].op
			defs[name] = currentDef[1:]
			defining = false
			currentDef = nil
			continue
		}

		if defining {
			if t.typ == "num" {
				return errors.New("cannot redefine numbers")
			}
			currentDef = append(currentDef, t)
			continue
		}

		switch t.typ {
		case "num":
			*stack = append(*stack, t.val)
		case "word":
			if def, ok := defs[t.op]; ok {
				err := evaluate(def, stack, defs)
				if err != nil {
					return err
				}
			} else {
				return errors.New("undefined word")
			}
		case "op":
			err := applyOp(t.op, stack)
			if err != nil {
				return err
			}
		}
	}

	return nil
}

func applyOp(op string, stack *[]int) error {
	if len(*stack) < 2 {
		return errors.New("stack underflow")
	}

	b := (*stack)[len(*stack)-1]
	a := (*stack)[len(*stack)-2]

	switch op {
	case "+":
		(*stack)[len(*stack)-2] = a + b
		*stack = (*stack)[:len(*stack)-1]
	case "-":
		(*stack)[len(*stack)-2] = a - b
		*stack = (*stack)[:len(*stack)-1]
	case "*":
		(*stack)[len(*stack)-2] = a * b
		*stack = (*stack)[:len(*stack)-1]
	case "/":
		if b == 0 {
			return errors.New("division by zero")
		}
		(*stack)[len(*stack)-2] = a / b
		*stack = (*stack)[:len(*stack)-1]
	case "dup":
		*stack = append(*stack, a)
	case "drop":
		*stack = (*stack)[:len(*stack)-1]
	case "swap":
		(*stack)[len(*stack)-2] = b
		(*stack)[len(*stack)-1] = a
	case "over":
		*stack = append(*stack, a)
	}

	return nil
}
