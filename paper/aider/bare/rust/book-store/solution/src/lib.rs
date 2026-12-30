pub fn lowest_price(books: &[u32]) -> u32 {
    if books.is_empty() {
        return 0;
    }

    // Count occurrences of each book
    let mut counts = [0u32; 5];
    for &book in books {
        // Assuming book IDs are 1-5
        if book >= 1 && book <= 5 {
            counts[(book - 1) as usize] += 1;
        }
    }

    let mut memo = std::collections::HashMap::new();
    
    lowest_price_helper(&counts, &mut memo)
}

fn lowest_price_helper(counts: &[u32; 5], memo: &mut std::collections::HashMap<[u32; 5], u32>) -> u32 {
    // Check memo
    if let Some(&price) = memo.get(counts) {
        return price;
    }

    // Base case: no books left
    if counts.iter().all(|&c| c == 0) {
        return 0;
    }

    // Identify which book types are available (count > 0)
    let mut available_indices: Vec<usize> = Vec::new();
    for i in 0..5 {
        if counts[i] > 0 {
            available_indices.push(i);
        }
    }

    // If no books available (should be caught by base case, but for safety)
    if available_indices.is_empty() {
        return 0;
    }

    let mut min_price = u32::MAX;

    // Iterate through all non-empty subsets of available book types
    // There are 2^n - 1 subsets. n is at most 5.
    let n = available_indices.len();
    let num_subsets = 1 << n; // 2^n
    
    for mask in 1..num_subsets {
        let mut group_size = 0;
        let mut next_counts = *counts;
        let mut valid_subset = true;
        
        for i in 0..n {
            if mask & (1 << i) != 0 {
                let idx = available_indices[i];
                next_counts[idx] -= 1;
                group_size += 1;
            }
        }
        
        // Calculate price for this group
        let group_price = match group_size {
            1 => 800,
            2 => 1520,
            3 => 2160,
            4 => 2560,
            5 => 3000,
            _ => 0,
        };
        
        let current_total = group_price + lowest_price_helper(&next_counts, memo);
        if current_total < min_price {
            min_price = current_total;
        }
    }

    memo.insert(*counts, min_price);
    min_price
}
