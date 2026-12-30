package zebra

type Solution struct {
	DrinksWater string
	OwnsZebra   string
}

func SolvePuzzle() Solution {
	// Houses are indexed 0 to 4 (1 to 5 in puzzle description)
	// We will iterate through permutations of attributes to find the valid solution.
	// Attributes: Nationality, Color, Drink, Smoke, Pet
	// To optimize, we can fix some positions based on clues.

	// Clue 10: Norwegian lives in the first house (index 0)
	// Clue 9: Milk is drunk in the middle house (index 2)
	// Clue 15: Norwegian lives next to the blue house. Since Norwegian is at 0, Blue is at 1.

	// Let's define the possible values for each category
	nationalities := []string{"Englishman", "Spaniard", "Ukrainian", "Norwegian", "Japanese"}
	colors := []string{"Red", "Ivory", "Green", "Yellow", "Blue"}
	drinks := []string{"Coffee", "Tea", "Milk", "OrangeJuice", "Water"}
	smokes := []string{"OldGold", "Kools", "Chesterfields", "LuckyStrike", "Parliaments"}
	pets := []string{"Dog", "Snails", "Fox", "Horse", "Zebra"}

	// Helper to check if a permutation is valid
	// Since 5! = 120, iterating through all permutations for each category is 120^5 which is too big.
	// However, we can constrain the search space significantly.
	
	// Let's fix Nationalities first based on strong clues.
	// Norwegian is at 0.
	// Englishman is in Red house.
	// Ukrainian drinks Tea.
	// Japanese smokes Parliaments.
	// Spaniard owns Dog.
	
	// Let's iterate through permutations of Nationalities.
	// But we know Norwegian is at index 0.
	// So we permute the remaining 4 nationalities for indices 1,2,3,4.
	
	// Actually, let's just permute all 5 nationalities and filter.
	// Or better, construct the solution by iterating through possibilities for one attribute and deriving others.
	
	// Let's try iterating through permutations of Colors.
	// Clue 6: Green is immediately to the right of Ivory. So Ivory is at i, Green is at i+1.
	// Clue 2: Englishman is in Red.
	// Clue 8: Kools are smoked in Yellow.
	// Clue 4: Coffee is drunk in Green.
	// Clue 15: Norwegian is next to Blue. Norwegian is at 0, so Blue is at 1.
	
	// Let's iterate through permutations of Colors.
	// There are 120 permutations.
	
	for _, cPerm := range permutations(colors) {
		// Check Clue 6: Green is immediately to the right of Ivory
		greenIdx := -1
		ivoryIdx := -1
		for i, col := range cPerm {
			if col == "Green" {
				greenIdx = i
			}
			if col == "Ivory" {
				ivoryIdx = i
			}
		}
		if greenIdx != ivoryIdx+1 {
			continue
		}
		
		// Check Clue 15: Norwegian is next to Blue.
		// We don't know Norwegian's position yet, but we know Norwegian is at 0 from Clue 10.
		// So Blue must be at 1.
		if cPerm[1] != "Blue" {
			continue
		}
		
		// Now we have colors. Let's find Nationalities.
		// Clue 10: Norwegian is at 0.
		// Clue 2: Englishman is in Red.
		
		// Let's iterate through permutations of Nationalities.
		for _, nPerm := range permutations(nationalities) {
			if nPerm[0] != "Norwegian" {
				continue
			}
			
			// Find Englishman's position
			engIdx := -1
			for i, nat := range nPerm {
				if nat == "Englishman" {
					engIdx = i
					break
				}
			}
			if engIdx == -1 {
				continue
			}
			
			// Clue 2: Englishman lives in Red house
			if cPerm[engIdx] != "Red" {
				continue
			}
			
			// Now we have Nationalities and Colors.
			// Let's determine Drinks.
			// Clue 9: Milk is drunk in middle house (index 2).
			// Clue 4: Coffee is drunk in Green house.
			// Clue 5: Ukrainian drinks Tea.
			// Clue 13: Lucky Strike smoker drinks Orange Juice.
			
			// Let's iterate through permutations of Drinks.
			for _, dPerm := range permutations(drinks) {
				if dPerm[2] != "Milk" {
					continue
				}
				
				// Clue 4: Coffee in Green
				if dPerm[greenIdx] != "Coffee" {
					continue
				}
				
				// Clue 5: Ukrainian drinks Tea
				ukrIdx := -1
				for i, nat := range nPerm {
					if nat == "Ukrainian" {
						ukrIdx = i
						break
					}
				}
				if ukrIdx == -1 {
					continue
				}
				if dPerm[ukrIdx] != "Tea" {
					continue
				}
				
				// Now we have Nationalities, Colors, Drinks.
				// Let's determine Smokes.
				// Clue 8: Kools in Yellow house.
				// Clue 13: Lucky Strike smoker drinks Orange Juice.
				// Clue 14: Japanese smokes Parliaments.
				// Clue 7: Old Gold smoker owns Snails.
				
				// Find Yellow house index
				yellowIdx := -1
				for i, col := range cPerm {
					if col == "Yellow" {
						yellowIdx = i
						break
					}
				}
				
				// Find Orange Juice drinker index
				ojIdx := -1
				for i, drink := range dPerm {
					if drink == "OrangeJuice" {
						ojIdx = i
						break
					}
				}
				
				// Clue 8: Kools in Yellow
				// Clue 13: Lucky Strike with Orange Juice
				
				// Let's iterate through permutations of Smokes.
				for _, sPerm := range permutations(smokes) {
					// Clue 8: Kools in Yellow
					if sPerm[yellowIdx] != "Kools" {
						continue
					}
					
					// Clue 13: Lucky Strike with Orange Juice
					if sPerm[ojIdx] != "LuckyStrike" {
						continue
					}
					
					// Clue 14: Japanese smokes Parliaments
					japIdx := -1
					for i, nat := range nPerm {
						if nat == "Japanese" {
							japIdx = i
							break
						}
					}
					if japIdx == -1 {
						continue
					}
					if sPerm[japIdx] != "Parliaments" {
						continue
					}
					
					// Now we have Nationalities, Colors, Drinks, Smokes.
					// Let's determine Pets.
					// Clue 3: Spaniard owns Dog.
					// Clue 7: Old Gold smoker owns Snails.
					// Clue 11: Chesterfields next to Fox.
					// Clue 12: Kools next to Horse.
					
					// Find Spaniard index
					spanIdx := -1
					for i, nat := range nPerm {
						if nat == "Spaniard" {
							spanIdx = i
							break
						}
					}
					
					// Find Old Gold smoker index
					oldGoldIdx := -1
					for i, sm := range sPerm {
						if sm == "OldGold" {
							oldGoldIdx = i
							break
						}
					}
					
					// Find Chesterfields smoker index
					chesterIdx := -1
					for i, sm := range sPerm {
						if sm == "Chesterfields" {
							chesterIdx = i
							break
						}
					}
					
					// Find Kools smoker index (we know it's yellowIdx)
					
					// Let's iterate through permutations of Pets.
					for _, pPerm := range permutations(pets) {
						// Clue 3: Spaniard owns Dog
						if pPerm[spanIdx] != "Dog" {
							continue
						}
						
						// Clue 7: Old Gold smoker owns Snails
						if pPerm[oldGoldIdx] != "Snails" {
							continue
						}
						
						// Clue 12: Kools next to Horse
						// Kools are at yellowIdx. Horse is at yellowIdx-1 or yellowIdx+1
						horseFound := false
						if yellowIdx > 0 && pPerm[yellowIdx-1] == "Horse" {
							horseFound = true
						}
						if yellowIdx < 4 && pPerm[yellowIdx+1] == "Horse" {
							horseFound = true
						}
						if !horseFound {
							continue
						}
						
						// Clue 11: Chesterfields next to Fox
						// Chesterfields are at chesterIdx. Fox is at chesterIdx-1 or chesterIdx+1
						foxFound := false
						if chesterIdx > 0 && pPerm[chesterIdx-1] == "Fox" {
							foxFound = true
						}
						if chesterIdx < 4 && pPerm[chesterIdx+1] == "Fox" {
							foxFound = true
						}
						if !foxFound {
							continue
						}
						
						// We found a valid solution!
						// Identify who drinks Water and who owns Zebra
						waterDrinker := ""
						zebraOwner := ""
						
						for i, drink := range dPerm {
							if drink == "Water" {
								waterDrinker = nPerm[i]
							}
						}
						
						for i, pet := range pPerm {
							if pet == "Zebra" {
								zebraOwner = nPerm[i]
							}
						}
						
						return Solution{
							DrinksWater: waterDrinker,
							OwnsZebra:   zebraOwner,
						}
					}
				}
			}
		}
	}
	
	return Solution{}
}

func permutations(items []string) [][]string {
	var permute func([]string, int) [][]string
	permute = func(a []string, i int) [][]string {
		if i == len(a) {
			perm := make([]string, len(a))
			copy(perm, a)
			return [][]string{perm}
		}
		var result [][]string
		for j := i; j < len(a); j++ {
			a[i], a[j] = a[j], a[i]
			result = append(result, permute(a, i+1)...)
			a[i], a[j] = a[j], a[i]
		}
		return result
	}
	return permute(items, 0)
}
