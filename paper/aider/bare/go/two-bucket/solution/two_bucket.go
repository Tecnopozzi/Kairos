package twobucket

import (
	"errors"
)

type state struct {
	b1 int
	b2 int
}

func Solve(sizeBucketOne, sizeBucketTwo, goalAmount int, startBucket string) (string, int, int, error) {
	if sizeBucketOne <= 0 || sizeBucketTwo <= 0 {
		return "", 0, 0, errors.New("bucket sizes must be positive")
	}
	if goalAmount < 0 {
		return "", 0, 0, errors.New("goal amount must be non-negative")
	}
	if startBucket != "one" && startBucket != "two" {
		return "", 0, 0, errors.New("start bucket must be 'one' or 'two'")
	}

	// Check if goal is achievable
	if goalAmount > sizeBucketOne && goalAmount > sizeBucketTwo {
		return "", 0, 0, errors.New("goal amount is greater than both bucket sizes")
	}

	if goalAmount%gcd(sizeBucketOne, sizeBucketTwo) != 0 {
		return "", 0, 0, errors.New("goal amount is not achievable with given bucket sizes")
	}

	// Initial state
	var b1, b2 int
	if startBucket == "one" {
		b1, b2 = sizeBucketOne, 0
	} else {
		b1, b2 = 0, sizeBucketTwo
	}

	// Check if initial state is the goal
	if goalAmount == b1 {
		return "one", 1, b2, nil
	}
	if goalAmount == b2 {
		return "two", 1, b1, nil
	}

	// BFS
	visited := make(map[state]bool)
	queue := []struct {
		s   state
		steps int
	}{{state: state{b1, b2}, steps: 1}}
	visited[state{b1, b2}] = true

	for len(queue) > 0 {
		current := queue[0]
		queue = queue[1:]
		currState := current.s
		currSteps := current.steps

		// Generate next states
		var nextStates []state

		// 1. Fill bucket 1
		nextStates = append(nextStates, state{sizeBucketOne, currState.b2})
		// 2. Fill bucket 2
		nextStates = append(nextStates, state{currState.b1, sizeBucketTwo})
		// 3. Empty bucket 1
		nextStates = append(nextStates, state{0, currState.b2})
		// 4. Empty bucket 2
		nextStates = append(nextStates, state{currState.b1, 0})
		// 5. Pour bucket 1 -> bucket 2
		pour1to2 := currState.b1 - (sizeBucketTwo - currState.b2)
		if pour1to2 < 0 {
			pour1to2 = 0
		}
		nextStates = append(nextStates, state{pour1to2, currState.b2 + (currState.b1 - pour1to2)})
		// 6. Pour bucket 2 -> bucket 1
		pour2to1 := currState.b2 - (sizeBucketOne - currState.b1)
		if pour2to1 < 0 {
			pour2to1 = 0
		}
		nextStates = append(nextStates, state{currState.b1 + (currState.b2 - pour2to1), pour2to1})

		for _, ns := range nextStates {
			// Rule: After an action, you may not arrive at a state where the starting bucket is empty and the other bucket is full.
			if startBucket == "one" && ns.b1 == 0 && ns.b2 == sizeBucketTwo {
				continue
			}
			if startBucket == "two" && ns.b2 == 0 && ns.b1 == sizeBucketOne {
				continue
			}

			if visited[ns] {
				continue
			}

			if ns.b1 == goalAmount {
				return "one", currSteps + 1, ns.b2, nil
			}
			if ns.b2 == goalAmount {
				return "two", currSteps + 1, ns.b1, nil
			}

			visited[ns] = true
			queue = append(queue, struct {
				s   state
				steps int
			}{s: ns, steps: currSteps + 1})
		}
	}

	return "", 0, 0, errors.New("solution not found")
}

func gcd(a, b int) int {
	for b != 0 {
		a, b = b, a%b
	}
	return a
}
