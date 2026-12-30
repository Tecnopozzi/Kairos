def total(basket):
    if not basket:
        return 0

    # Step 1: Greedily form groups of distinct books
    # This creates the maximum number of largest possible groups initially.
    # However, this might not always yield the optimal price due to the specific discount structure.
    # Specifically, two groups of 4 are cheaper than one group of 5 and one group of 3.
    
    groups = []
    remaining = list(basket)
    
    while remaining:
        # Find distinct books in the remaining list
        distinct = []
        seen = set()
        new_remaining = []
        for book in remaining:
            if book not in seen:
                distinct.append(book)
                seen.add(book)
            else:
                new_remaining.append(book)
        
        groups.append(len(distinct))
        remaining = new_remaining

    # Step 2: Optimize the grouping
    # The key insight is that replacing one group of 5 and one group of 3 
    # with two groups of 4 results in a lower price.
    # Cost of (5, 3) = 5 * 0.75 * 800 + 3 * 0.90 * 800 = 3000 + 2160 = 5160 cents
    # Cost of (4, 4) = 4 * 0.80 * 800 + 4 * 0.80 * 800 = 2560 + 2560 = 5120 cents
    
    # We keep swapping (5, 3) -> (4, 4) as long as we have at least one 5 and one 3.
    while 5 in groups and 3 in groups:
        groups.remove(5)
        groups.remove(3)
        groups.append(4)
        groups.append(4)

    # Step 3: Calculate the total price in cents
    # Prices per book based on group size (in cents):
    # 1: 800
    # 2: 800 * 0.95 = 760
    # 3: 800 * 0.90 = 720
    # 4: 800 * 0.80 = 640
    # 5: 800 * 0.75 = 600
    
    price_per_book = {
        1: 800,
        2: 760,
        3: 720,
        4: 640,
        5: 600
    }
    
    total_price = 0
    for size in groups:
        total_price += size * price_per_book[size]
        
    return total_price
