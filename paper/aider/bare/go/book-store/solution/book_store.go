package bookstore

import (
	"sort"
)

func Cost(books []int) int {
	if len(books) == 0 {
		return 0
	}

	// Count frequencies
	counts := make([]int, 6) // 1-5
	for _, b := range books {
		if b >= 1 && b <= 5 {
			counts[b]++
		}
	}

	// Memoization map
	memo := make(map[string]int)

	return minCost(counts, memo)
}

func minCost(counts []int, memo map[string]int) int {
	// Create a key for memoization
	// Sort counts to handle permutations of book IDs that result in same cost structure
	// Actually, book IDs are distinct, but the cost only depends on the multiset of counts.
	// So we should sort the counts slice to use as a key.
	sortedCounts := make([]int, len(counts))
	copy(sortedCounts, counts)
	sort.Ints(sortedCounts)
	
	key := ""
	for _, c := range sortedCounts {
		key += string(rune(c + '0'))
	}
	
	if val, ok := memo[key]; ok {
		return val
	}

	// Base case: no books left
	allZero := true
	for _, c := range counts[1:] {
		if c > 0 {
			allZero = false
			break
		}
	}
	if allZero {
		return 0
	}

	// Find distinct books available
	var distinctBooks []int
	for i := 1; i <= 5; i++ {
		if counts[i] > 0 {
			distinctBooks = append(distinctBooks, i)
		}
	}

	// Try forming a group of size k (1 to len(distinctBooks))
	// We can form a group of any size k <= len(distinctBooks)
	// To optimize, we can iterate through all possible group sizes.
	
	bestPrice := -1
	
	// Iterate through all possible group sizes we can form
	// A group must consist of distinct books.
	// We can choose any subset of distinctBooks to form a group.
	// However, since all books in a group get the same discount based on group size,
	// and we want to minimize cost, we should consider forming groups of size 1, 2, 3, 4, 5.
	// But we can only form a group of size k if we have at least k distinct books.
	// And we must pick k distinct books.
	
	// Since the discount is purely based on the number of books in the group,
	// and not on which specific books, we just need to decide how many groups of each size to form.
	// But the constraint is that we can't use the same book instance twice.
	
	// A simpler recursive step:
	// At each step, we can form a group of size k (1 <= k <= len(distinctBooks)).
	// We pick k distinct books, decrement their counts, and recurse.
	// To avoid redundant calculations, we can just try forming a group of size k
	// using the first k distinct books (since they are identical in terms of cost impact).
	// Wait, is that true? Yes, because the future cost depends only on the remaining counts.
	// If we have counts [2, 2, 1], distinct books are 1, 2, 3.
	// Forming a group of 2 using books 1 and 2 leaves counts [1, 1, 1].
	// Forming a group of 2 using books 1 and 3 leaves counts [1, 2, 0].
	// These are different states.
	// So we must try all combinations?
	// Actually, since the books are symmetric in terms of discount, but asymmetric in terms of remaining counts,
	// we need to be careful.
	
	// However, note that the problem is small. 5 books.
	// We can iterate through all possible subsets of distinct books to form a group?
	// That's 2^5 = 32 subsets.
	
	// Let's try a different approach:
	// Since the number of books is small, we can just try to form a group of size k
	// where k is from 1 to len(distinctBooks).
	// And for each k, we can try all combinations of k distinct books?
	// That might be too slow if not memoized well.
	
	// Alternative:
	// Just try to form a group of size k using the first k distinct books.
	// Is this sufficient?
	// Example: counts [2, 1, 1, 1, 1]. Distinct: 1, 2, 3, 4, 5.
	// If we form group of 2 using 1, 2 -> counts [1, 0, 1, 1, 1].
	// If we form group of 2 using 2, 3 -> counts [2, 0, 0, 1, 1].
	// These are different.
	// But due to symmetry, if we sort the counts, we can reduce state space.
	
	// Let's stick to the sorted counts key.
	// In the recursive step, we can try to form a group of size k (1 to len(distinctBooks)).
	// And we can try all combinations of k distinct books?
	// No, that's too many.
	
	// Actually, there is a known property:
	// The optimal solution can be found by trying to form a group of size k
	// using the k books with the highest counts? Or lowest?
	// Not necessarily.
	
	// Given the constraints and the previous failure, let's use a brute force recursion over subsets.
	// Since max distinct books is 5, 2^5 = 32 subsets.
	// For each subset, if it's non-empty, we can form a group of size len(subset).
	// Then recurse.
	
	bestPrice = 1000000000 // Infinity
	
	// Generate all non-empty subsets of distinctBooks
	subsets := generateSubsets(distinctBooks)
	
	for _, subset := range subsets {
		k := len(subset)
		
		// Create new counts
		newCounts := make([]int, 6)
		copy(newCounts, counts)
		
		// Check if we can form this group (all books in subset must have count > 0)
		canForm := true
		for _, b := range subset {
			if newCounts[b] <= 0 {
				canForm = false
				break
			}
			newCounts[b]--
		}
		
		if !canForm {
			continue
		}
		
		// Calculate cost for this group
		groupCost := getGroupCost(k)
		
		// Recurse
		remainingCost := minCost(newCounts, memo)
		
		totalCost := groupCost + remainingCost
		if bestPrice == -1 || totalCost < bestPrice {
			bestPrice = totalCost
		}
	}
	
	memo[key] = bestPrice
	return bestPrice
}

func generateSubsets(items []int) [][]int {
	var subsets [][]int
	var helper func(index int, current []int)
	helper = func(index int, current []int) {
		if index == len(items) {
			if len(current) > 0 {
				// Copy current
				c := make([]int, len(current))
				copy(c, current)
				subsets = append(subsets, c)
			}
			return
		}
		// Include items[index]
		helper(index+1, append(current, items[index]))
		// Exclude items[index]
		helper(index+1, current)
	}
	helper(0, []int{})
	return subsets
}

func getGroupCost(size int) int {
	switch size {
	case 1:
		return 800
	case 2:
		return 1520
	case 3:
		return 2160
	case 4:
		return 2560
	case 5:
		return 3000
	default:
		return 0
	}
}
