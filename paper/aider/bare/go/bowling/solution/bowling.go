package bowling

import (
	"errors"
)

// Game represents a bowling game.
type Game struct {
	rolls []int
}

// NewGame creates a new Game instance.
func NewGame() *Game {
	return &Game{
		rolls: make([]int, 0),
	}
}

// Roll records the number of pins knocked down for a roll.
func (g *Game) Roll(pins int) error {
	if pins < 0 || pins > 10 {
		return errors.New("pins must be between 0 and 10")
	}

	// Check if game is already over
	if g.isGameOver() {
		return errors.New("game is already over")
	}

	g.rolls = append(g.rolls, pins)
	return nil
}

// Score calculates and returns the total score for the game.
func (g *Game) Score() (int, error) {
	if !g.isGameOver() {
		return 0, errors.New("score cannot be taken until the end of the game")
	}

	score := 0
	rollIndex := 0

	for frame := 0; frame < 10; frame++ {
		if rollIndex >= len(g.rolls) {
			return 0, errors.New("invalid game state")
		}

		if g.rolls[rollIndex] == 10 {
			// Strike
			if rollIndex+2 >= len(g.rolls) {
				return 0, errors.New("invalid game state")
			}
			score += 10 + g.rolls[rollIndex+1] + g.rolls[rollIndex+2]
			rollIndex++
		} else {
			if rollIndex+1 >= len(g.rolls) {
				return 0, errors.New("invalid game state")
			}
			// Open frame or Spare
			firstThrow := g.rolls[rollIndex]
			secondThrow := g.rolls[rollIndex+1]

			if firstThrow+secondThrow > 10 {
				return 0, errors.New("pins knocked down in a frame exceed 10")
			}

			if firstThrow+secondThrow == 10 {
				// Spare
				if rollIndex+2 >= len(g.rolls) {
					return 0, errors.New("invalid game state")
				}
				score += 10 + g.rolls[rollIndex+2]
			} else {
				// Open frame
				score += firstThrow + secondThrow
			}
			rollIndex += 2
		}
	}

	return score, nil
}

// isGameOver determines if the game has finished based on the rolls.
func (g *Game) isGameOver() bool {
	rolls := g.rolls
	index := 0
	frame := 0

	for frame < 9 {
		if index >= len(rolls) {
			return false
		}
		if rolls[index] == 10 {
			// Strike
			index++
		} else {
			if index+1 >= len(rolls) {
				return false
			}
			index += 2
		}
		frame++
	}

	// 10th frame logic
	if index >= len(rolls) {
		return false
	}

	// Check 10th frame validity and completion
	// We need to ensure we don't have too many rolls for the 10th frame
	// Standard game is 10 frames.
	// If we are here, we have processed 9 frames.
	
	// Count rolls in 10th frame
	// The 10th frame can have 2 rolls (open), 3 rolls (spare or strike then open), or 3 rolls (strike strike open/strike spare)
	// Actually, max rolls is 12 (XXX XXX ... XXX) -> 10 frames * 2 rolls + 2 fill balls?
	// No. 
	// Frames 1-9: max 2 rolls each.
	// Frame 10: max 3 rolls.
	// Total max rolls = 9*2 + 3 = 21.
	
	// Let's verify if the current state implies the game is over.
	// We need to simulate the 10th frame to see if it's complete.
	
	// Current index points to start of 10th frame.
	tenthFrameStart := index
	
	// If no rolls in 10th frame yet
	if index >= len(rolls) {
		return false
	}
	
	// First roll of 10th frame
	first := rolls[index]
	index++
	
	if first == 10 {
		// Strike in 10th frame. Need 2 more rolls.
		if index+1 >= len(rolls) {
			return false
		}
		// Second roll
		second := rolls[index]
		index++
		
		// If second is also strike, we need one more roll.
		// If second is spare (10 - first? No, first was 10, so second can be anything, but if sum is 10 it's spare? No.
		// In 10th frame, if first is strike, second roll is independent unless it's also a strike?
		// Actually, standard bowling:
		// Strike in 10th: You get 2 bonus rolls.
		// If second is strike: You get 1 more bonus roll.
		// If second is not strike: You get 1 more bonus roll.
		// Wait.
		// Case 1: X X X -> 3 rolls.
		// Case 2: X 5 / -> 3 rolls.
		// Case 3: X 5 3 -> 3 rolls.
		
		// So if first is strike, we need 2 more rolls to finish.
		return index >= len(rolls) && len(rolls) == tenthFrameStart+3
	} else {
		// Not a strike.
		if index >= len(rolls) {
			return false
		}
		second := rolls[index]
		index++
		
		if first+second == 10 {
			// Spare. Need 1 more roll.
			return index >= len(rolls) && len(rolls) == tenthFrameStart+3
		} else {
			// Open frame. Game over.
			return index >= len(rolls) && len(rolls) == tenthFrameStart+2
		}
	}
}
