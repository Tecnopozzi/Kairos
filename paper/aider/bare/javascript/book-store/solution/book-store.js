//
// This is only a SKELETON file for the 'BookStore' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const cost = (books) => {
  const BASE_PRICE = 800;
  const discounts = {
    1: 0,
    2: 0.05,
    3: 0.10,
    4: 0.20,
    5: 0.25,
  };

  if (books.length === 0) {
    return 0;
  }

  // Count occurrences of each book
  const counts = {};
  for (const book of books) {
    counts[book] = (counts[book] || 0) + 1;
  }

  // Convert counts to a sorted array to use as a key for memoization
  // We only care about the counts, not the specific book IDs
  const getCountKey = (countsObj) => {
    return Object.values(countsObj).sort((a, b) => b - a).join(',');
  };

  const memo = {};

  const solve = (countsObj) => {
    const key = getCountKey(countsObj);
    if (memo[key] !== undefined) {
      return memo[key];
    }

    // Base case: no books left
    const values = Object.values(countsObj);
    if (values.every((v) => v === 0)) {
      return 0;
    }

    // Try all possible groups of distinct books (size 1 to 5)
    let minCost = Infinity;

    // Generate all possible groups of size 1 to 5
    // A group is defined by picking 'k' distinct books that have count > 0
    // Since we just need to reduce counts, we can iterate through possible group sizes
    
    // To avoid exponential explosion, we can iterate through possible group sizes (1-5)
    // and for each size, pick any combination of available books.
    // However, since all books of the same "count tier" are equivalent, we can optimize.
    // But a simple recursive backtracking over group sizes and picking distinct books works if we prune correctly.
    
    // Let's try a simpler recursive step:
    // Find all unique books available (count > 0)
    const availableBooks = Object.keys(countsObj).filter((b) => countsObj[b] > 0);
    
    // We can form groups of size 1, 2, 3, 4, 5
    // For each size k, we choose k distinct books from availableBooks
    // Then recurse.
    
    // Optimization: Instead of iterating all combinations, we can just try to form a group of size k
    // and subtract 1 from k distinct books.
    // Since the order of books in a group doesn't matter, and books with same count are interchangeable,
    // we can just try forming a group of size k using the first k available books?
    // No, that's greedy. We need to try all combinations?
    // Actually, since we sort counts descending, the specific identity doesn't matter, only the counts.
    // But picking which books to include in a group affects the remaining counts.
    
    // Let's use a standard backtracking approach:
    // At each step, we form a group of size k (1..5).
    // We pick k distinct books from the available ones.
    // To avoid redundant states, we can enforce an ordering or just rely on memoization.
    // Given the small number of books (5 types), the state space is small.
    
    // Let's iterate through possible group sizes k from 1 to 5
    for (let k = 1; k <= 5; k++) {
      if (availableBooks.length < k) continue;
      
      // We need to choose k distinct books from availableBooks.
      // To reduce branching, we can just try taking the first k available books?
      // No, that's not correct. We might want to take different books.
      // However, since all books are identical in terms of discount structure,
      // and we only care about the resulting count distribution,
      // we can just try all combinations of k books from availableBooks.
      
      // Generate combinations of k books from availableBooks
      const combinations = getCombinations(availableBooks, k);
      
      for (const combo of combinations) {
        const newCounts = { ...countsObj };
        for (const book of combo) {
          newCounts[book]--;
        }
        
        const currentGroupCost = Math.round(k * BASE_PRICE * (1 - discounts[k]));
        const remainingCost = solve(newCounts);
        const totalCost = currentGroupCost + remainingCost;
        
        if (totalCost < minCost) {
          minCost = totalCost;
        }
      }
    }

    memo[key] = minCost;
    return minCost;
  };

  return solve(counts);
};

// Helper to generate combinations
const getCombinations = (array, k) => {
  const combinations = [];
  
  const combine = (start, current) => {
    if (current.length === k) {
      combinations.push([...current]);
      return;
    }
    
    for (let i = start; i < array.length; i++) {
      current.push(array[i]);
      combine(i + 1, current);
      current.pop();
    }
  };
  
  combine(0, []);
  return combinations;
};
