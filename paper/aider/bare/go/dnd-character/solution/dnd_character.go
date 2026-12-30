package dndcharacter

import (
	"math"
	"math/rand"
)

type Character struct {
	Strength     int
	Dexterity    int
	Constitution int
	Intelligence int
	Wisdom       int
	Charisma     int
	Hitpoints    int
}

// Modifier calculates the ability modifier for a given ability score
func Modifier(score int) int {
	return int(math.Floor(float64(score-10) / 2))
}

// Ability uses randomness to generate the score for an ability
func Ability() int {
	var sum int
	min := 7
	for i := 0; i < 4; i++ {
		roll := rand.Intn(6) + 1
		if roll < min {
			min = roll
		}
		sum += roll
	}
	return sum - min
}

// GenerateCharacter creates a new Character with random scores for abilities
func GenerateCharacter() Character {
	char := Character{}
	char.Strength = Ability()
	char.Dexterity = Ability()
	char.Constitution = Ability()
	char.Intelligence = Ability()
	char.Wisdom = Ability()
	char.Charisma = Ability()
	char.Hitpoints = 10 + Modifier(char.Constitution)
	return char
}
