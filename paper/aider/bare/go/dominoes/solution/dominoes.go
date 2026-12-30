package dominoes

// Define the Domino type here.

type Domino [2]int

func MakeChain(input []Domino) ([]Domino, bool) {
	if len(input) == 0 {
		return []Domino{}, true
	}

	n := len(input)
	used := make([]bool, n)
	chain := make([]Domino, 0, n)

	// Try starting with each domino, in both orientations.
	for i := 0; i < n; i++ {
		// Try orientation [A, B]
		used[i] = true
		chain = append(chain, input[i])
		if solve(input, used, chain) {
			return chain, true
		}
		used[i] = false
		chain = chain[:len(chain)-1]

		// Try orientation [B, A] if different
		if input[i][0] != input[i][1] {
			used[i] = true
			chain = append(chain, Domino{input[i][1], input[i][0]})
			if solve(input, used, chain) {
				return chain, true
			}
			used[i] = false
			chain = chain[:len(chain)-1]
		}
	}

	return nil, false
}

func solve(input []Domino, used []bool, chain []Domino) bool {
	if len(chain) == len(input) {
		// Check if the chain is closed (first matches last)
		if chain[0][0] == chain[len(chain)-1][1] {
			return true
		}
		return false
	}

	// The last domino in the current chain
	last := chain[len(chain)-1]
	target := last[1]

	// Try to append an unused domino that matches 'target'
	for i := 0; i < len(input); i++ {
		if !used[i] {
			d := input[i]
			// Check if d[0] matches target
			if d[0] == target {
				used[i] = true
				chain = append(chain, d)
				if solve(input, used, chain) {
					return true
				}
				chain = chain[:len(chain)-1]
				used[i] = false
			}
			// Check if d[1] matches target (requires rotation)
			if d[1] == target {
				used[i] = true
				chain = append(chain, Domino{d[1], d[0]})
				if solve(input, used, chain) {
					return true
				}
				chain = chain[:len(chain)-1]
				used[i] = false
			}
		}
	}

	return false
}
