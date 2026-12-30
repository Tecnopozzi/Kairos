package poker

import (
	"fmt"
	"sort"
	"strings"
)

type Suit byte

const (
	Hearts Suit = iota
	Diamonds
	Clubs
	Spades
)

type Card struct {
	Rank int
	Suit Suit
}

type HandType int

const (
	HighCard HandType = iota
	OnePair
	TwoPair
	ThreeOfAKind
	Straight
	Flush
	FullHouse
	FourOfAKind
	StraightFlush
)

type Hand struct {
	Type    HandType
	Ranks   []int // Sorted ranks for comparison, high to low
	Original string
}

func BestHand(hands []string) ([]string, error) {
	var parsedHands []Hand
	for _, h := range hands {
		ph, err := parseHand(h)
		if err != nil {
			return nil, err
		}
		ph.Original = h
		parsedHands = append(parsedHands, ph)
	}

	if len(parsedHands) == 0 {
		return []string{}, nil
	}

	// Find the best hand type
	bestHand := parsedHands[0]
	for _, h := range parsedHands[1:] {
		if compareHands(h, bestHand) > 0 {
			bestHand = h
		}
	}

	// Collect all hands that tie with the best hand
	var result []string
	for _, h := range parsedHands {
		if compareHands(h, bestHand) == 0 {
			result = append(result, h.Original)
		}
	}

	return result, nil
}

func compareHands(h1, h2 Hand) int {
	if h1.Type != h2.Type {
		if h1.Type > h2.Type {
			return 1
		}
		return -1
	}

	// Compare ranks
	for i := 0; i < len(h1.Ranks) && i < len(h2.Ranks); i++ {
		if h1.Ranks[i] != h2.Ranks[i] {
			if h1.Ranks[i] > h2.Ranks[i] {
				return 1
			}
			return -1
		}
	}
	return 0
}

func parseHand(s string) (Hand, error) {
	cards := strings.Split(s, " ")
	if len(cards) != 5 {
		return Hand{}, fmt.Errorf("invalid hand length")
	}

	var handCards []Card
	for _, c := range cards {
		card, err := parseCard(c)
		if err != nil {
			return Hand{}, err
		}
		handCards = append(handCards, card)
	}

	return evaluateHand(handCards), nil
}

func parseCard(s string) (Card, error) {
	if len(s) < 2 {
		return Card{}, fmt.Errorf("invalid card")
	}

	// Check for Unicode suits at the end
	var suitChar rune
	var rankStr string
	
	// Check if last character is a Unicode suit symbol
	lastChar := rune(s[len(s)-1])
	if lastChar == '♤' || lastChar == '♡' || lastChar == '♧' || lastChar == '♢' {
		suitChar = lastChar
		rankStr = s[:len(s)-1]
	} else {
		// Standard ASCII suit
		suitChar = rune(s[len(s)-1])
		rankStr = s[:len(s)-1]
	}

	var rank int
	switch rankStr {
	case "2":
		rank = 2
	case "3":
		rank = 3
	case "4":
		rank = 4
	case "5":
		rank = 5
	case "6":
		rank = 6
	case "7":
		rank = 7
	case "8":
		rank = 8
	case "9":
		rank = 9
	case "10":
		rank = 10
	case "J":
		rank = 11
	case "Q":
		rank = 12
	case "K":
		rank = 13
	case "A":
		rank = 14
	default:
		return Card{}, fmt.Errorf("invalid rank")
	}

	var suit Suit
	switch suitChar {
	case 'H', '♡':
		suit = Hearts
	case 'D', '♢':
		suit = Diamonds
	case 'C', '♧':
		suit = Clubs
	case 'S', '♤':
		suit = Spades
	default:
		return Card{}, fmt.Errorf("invalid suit")
	}

	return Card{Rank: rank, Suit: suit}, nil
}

func evaluateHand(cards []Card) Hand {
	// Check for flush
	isFlush := true
	firstSuit := cards[0].Suit
	for _, c := range cards {
		if c.Suit != firstSuit {
			isFlush = false
			break
		}
	}

	// Sort ranks
	ranks := make([]int, 5)
	for i, c := range cards {
		ranks[i] = c.Rank
	}
	sort.Ints(ranks)

	// Check for straight
	isStraight := true
	// Standard straight: 5 consecutive ranks
	for i := 0; i < 4; i++ {
		if ranks[i+1] != ranks[i]+1 {
			isStraight = false
			break
		}
	}

	// Ace-low straight (A, 2, 3, 4, 5) -> Ranks would be 2, 3, 4, 5, 14
	if !isStraight {
		if ranks[0] == 2 && ranks[1] == 3 && ranks[2] == 4 && ranks[3] == 5 && ranks[4] == 14 {
			isStraight = true
			// Adjust ranks for comparison: A becomes 1 in this case
			// So ranks become [1, 2, 3, 4, 5]. Then sort descending -> [5, 4, 3, 2, 1].
			for i := 0; i < 5; i++ {
				if ranks[i] == 14 {
					ranks[i] = 1
				}
			}
			sort.Ints(ranks)
			// Reverse to get descending
			for i, j := 0, len(ranks)-1; i < j; i, j = i+1, j-1 {
				ranks[i], ranks[j] = ranks[j], ranks[i]
			}
		}
	} else {
		// Standard straight, ranks are already sorted ascending. Reverse for descending.
		for i, j := 0, len(ranks)-1; i < j; i, j = i+1, j-1 {
			ranks[i], ranks[j] = ranks[j], ranks[i]
		}
	}

	if isFlush && isStraight {
		return Hand{
			Type:  StraightFlush,
			Ranks: ranks,
		}
	}

	// Count ranks
	counts := make(map[int]int)
	for _, r := range ranks {
		counts[r]++
	}

	// Get unique ranks and their counts
	type RankCount struct {
		Rank  int
		Count int
	}
	var rankCounts []RankCount
	for r, c := range counts {
		rankCounts = append(rankCounts, RankCount{r, c})
	}

	// Sort by count descending, then by rank descending
	sort.Slice(rankCounts, func(i, j int) bool {
		if rankCounts[i].Count != rankCounts[j].Count {
			return rankCounts[i].Count > rankCounts[j].Count
		}
		return rankCounts[i].Rank > rankCounts[j].Rank
	})

	// Build comparison ranks based on counts
	var compRanks []int
	for _, rc := range rankCounts {
		for k := 0; k < rc.Count; k++ {
			compRanks = append(compRanks, rc.Rank)
		}
	}

	numUnique := len(counts)

	switch {
	case numUnique == 1:
		// Five of a kind? Not possible in standard poker with 52 cards and no wildcards.
		// But if it were, it would be highest. Assuming standard deck, this won't happen.
		// If it does, treat as Four of a Kind + kicker? No, 5 same rank impossible.
		// We'll assume valid input.
		return Hand{Type: FourOfAKind, Ranks: compRanks} // Fallback, shouldn't happen
	case numUnique == 2:
		// Either Full House or Four of a Kind
		if rankCounts[0].Count == 4 {
			return Hand{Type: FourOfAKind, Ranks: compRanks}
		} else if rankCounts[0].Count == 3 {
			return Hand{Type: FullHouse, Ranks: compRanks}
		}
	case numUnique == 3:
		// Either Three of a Kind or Two Pair
		if rankCounts[0].Count == 3 {
			return Hand{Type: ThreeOfAKind, Ranks: compRanks}
		} else if rankCounts[0].Count == 2 {
			return Hand{Type: TwoPair, Ranks: compRanks}
		}
	case numUnique == 4:
		// One Pair
		return Hand{Type: OnePair, Ranks: compRanks}
	case numUnique == 5:
		if isFlush {
			return Hand{Type: Flush, Ranks: ranks}
		}
		if isStraight {
			return Hand{Type: Straight, Ranks: ranks}
		}
		return Hand{Type: HighCard, Ranks: ranks}
	}

	// Default
	return Hand{Type: HighCard, Ranks: ranks}
}
