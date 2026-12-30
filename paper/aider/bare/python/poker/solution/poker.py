def best_hands(hands):
    """
    Pick the best hand(s) from a list of poker hands.
    Returns a list of indices of the best hands.
    """
    if not hands:
        return []

    evaluated_hands = []
    for i, hand_str in enumerate(hands):
        evaluated_hands.append((i, evaluate_hand(hand_str)))

    # Find the maximum score
    max_score = max(hand[1] for hand in evaluated_hands)

    # Return all indices that have the max score
    best_indices = [
        hand[0] for hand in evaluated_hands if hand[1] == max_score
    ]

    return best_indices


def evaluate_hand(hand_str):
    """
    Evaluate a single poker hand string (e.g., "4S 5H 4C 5D 4H")
    and return a tuple representing its rank.
    Higher tuples beat lower tuples.
    """
    cards = hand_str.split()
    ranks = []
    suits = []

    for card in cards:
        rank_char = card[:-1]
        suit_char = card[-1]
        
        if rank_char == '10':
            r = 10
        elif rank_char == 'J':
            r = 11
        elif rank_char == 'Q':
            r = 12
        elif rank_char == 'K':
            r = 13
        elif rank_char == 'A':
            r = 14
        else:
            r = int(rank_char)
            
        ranks.append(r)
        suits.append(suit_char)

    # Sort ranks descending to help with comparison logic
    ranks.sort(reverse=True)
    
    # Check for flush
    is_flush = len(set(suits)) == 1
    
    # Check for straight
    # Special case: A-2-3-4-5 (Wheel)
    is_straight = False
    straight_high_card = 0
    
    if len(set(ranks)) == 5:
        # Standard straight
        if ranks[0] - ranks[4] == 4:
            is_straight = True
            straight_high_card = ranks[0]
        # Wheel straight: A, 5, 4, 3, 2 -> ranks sorted desc: 14, 5, 4, 3, 2
        elif ranks == [14, 5, 4, 3, 2]:
            is_straight = True
            straight_high_card = 5 # 5 is the high card of the straight 5-4-3-2-A
            
    if is_straight and is_flush:
        return (8, straight_high_card) # Straight Flush
        
    # Count ranks
    rank_counts = {}
    for r in ranks:
        rank_counts[r] = rank_counts.get(r, 0) + 1
        
    # Group by count
    counts = sorted(rank_counts.items(), key=lambda x: (-x[1], -x[0]))
    # counts is a list of (rank, count) sorted by count desc, then rank desc
    
    num_groups = len(counts)
    
    if num_groups == 1:
        # Four of a kind
        # counts[0] is (rank, 4), counts[1] is (rank, 1)
        return (7, counts[0][0], counts[1][0])
        
    elif num_groups == 2:
        # Full House or Three of a Kind + Pair? No, Full House is 3+2.
        # If counts are [(r1, 3), (r2, 2)], it's a Full House.
        if counts[0][1] == 3 and counts[1][1] == 2:
            return (6, counts[0][0], counts[1][0])
        else:
            # This case shouldn't happen in 5 card poker unless I messed up logic above?
            # Actually, if it's 3+1+1, num_groups=3.
            # If it's 2+2+1, num_groups=3.
            # So num_groups=2 implies either 4+1 or 3+2.
            # We handled 4+1 above. So this must be 3+2.
            pass

    elif num_groups == 3:
        # Two Pair or One Pair
        # If counts are [(r1, 2), (r2, 2), (r3, 1)], it's Two Pair.
        # If counts are [(r1, 2), (r2, 1), (r3, 1)], it's One Pair.
        if counts[0][1] == 2 and counts[1][1] == 2:
            # Two Pair: kickers are the singletons.
            # counts[0] and counts[1] are the pairs. counts[2] is the kicker.
            # We need to order pairs by rank (already done by sort key -x[0])
            # And kickers by rank.
            return (3, counts[0][0], counts[1][0], counts[2][0])
        else:
            # One Pair
            return (2, counts[0][0], counts[1][0], counts[2][0], counts[3][0])

    elif num_groups == 4:
        # One Pair? No, 4 groups means 2+1+1+1? No, that's 4 groups.
        # Wait. 5 cards.
        # 2+1+1+1 -> 4 groups.
        # So this is One Pair.
        # But wait, my previous logic for One Pair assumed num_groups=3?
        # Let's re-evaluate.
        # 5 distinct ranks -> num_groups=5. High Card.
        # 1 pair (2,1,1,1) -> num_groups=4.
        # 2 pair (2,2,1) -> num_groups=3.
        # 3 of a kind (3,1,1) -> num_groups=3.
        # Full House (3,2) -> num_groups=2.
        # 4 of a kind (4,1) -> num_groups=2.
        
        # So:
        # num_groups == 5: High Card
        # num_groups == 4: One Pair
        # num_groups == 3: Two Pair OR Three of a Kind
        # num_groups == 2: Full House OR Four of a Kind
        
        # Let's correct the logic flow.
        pass

    # Let's rewrite the grouping logic cleanly.
    
    # Re-calculate counts structure
    # counts is sorted by (-count, -rank)
    
    if num_groups == 5:
        # High Card
        if is_straight:
            return (7, straight_high_card) # Straight (already handled straight flush above)
        return (1, *ranks) # High Card
        
    elif num_groups == 4:
        # One Pair
        # counts[0] is the pair (count 2)
        # counts[1], counts[2], counts[3] are kickers
        return (2, counts[0][0], counts[1][0], counts[2][0], counts[3][0])
        
    elif num_groups == 3:
        # Could be Two Pair or Three of a Kind
        if counts[0][1] == 3:
            # Three of a Kind
            # counts[0] is trips. counts[1], counts[2] are kickers.
            return (4, counts[0][0], counts[1][0], counts[2][0])
        else:
            # Two Pair
            # counts[0], counts[1] are pairs. counts[2] is kicker.
            return (3, counts[0][0], counts[1][0], counts[2][0])
            
    elif num_groups == 2:
        # Could be Full House or Four of a Kind
        if counts[0][1] == 4:
            # Four of a Kind
            return (7, counts[0][0], counts[1][0])
        else:
            # Full House
            return (6, counts[0][0], counts[1][0])
            
    return (0,) # Should not reach here
