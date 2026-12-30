export const bestHands = (hands) => {
  if (!hands || hands.length === 0) {
    return [];
  }

  const evaluatedHands = hands.map((handStr) => ({
    original: handStr,
    ...evaluateHand(handStr)
  }));

  let maxRank = -1;
  let maxTiebreakers = [];

  for (const hand of evaluatedHands) {
    const comparison = compareHands(hand, { rank: maxRank, tiebreakers: maxTiebreakers });
    
    if (comparison > 0) {
      maxRank = hand.rank;
      maxTiebreakers = hand.tiebreakers;
    } else if (comparison === 0) {
      // If equal, we keep the existing max (since we want all best hands)
      // But we need to ensure we don't lose ties if we had a new max.
      // Actually, simpler logic: just collect all hands that are >= current max.
    }
  }

  // Re-evaluate to collect all winners properly
  // Since compareHands is transitive, we can just find the max rank/tiebreakers first
  // or filter. Let's filter.
  
  const winners = [];
  for (const hand of evaluatedHands) {
    if (winners.length === 0) {
      winners.push(hand);
    } else {
      const comparison = compareHands(hand, winners[0]);
      if (comparison > 0) {
        winners.length = 0;
        winners.push(hand);
      } else if (comparison === 0) {
        winners.push(hand);
      }
    }
  }

  return winners.map(w => w.original);
};

const RANK_VALUES = {
  '2': 2, '3': 3, '4': 4, '5': 5, '6': 6, '7': 7, '8': 8, '9': 9,
  '10': 10, 'J': 11, 'Q': 12, 'K': 13, 'A': 14
};

function evaluateHand(handStr) {
  const cards = handStr.split(' ');
  const parsedCards = cards.map(card => {
    const rankChar = card.slice(0, -1);
    const suit = card.slice(-1);
    return {
      rank: RANK_VALUES[rankChar],
      suit: suit
    };
  });

  const ranks = parsedCards.map(c => c.rank).sort((a, b) => b - a);
  const suits = parsedCards.map(c => c.suit);

  const isFlush = suits.every(s => s === suits[0]);
  
  // Check for straight
  let isStraight = false;
  let straightHighCard = 0;
  
  // Unique ranks sorted descending
  const uniqueRanks = [...new Set(ranks)].sort((a, b) => b - a);
  
  if (uniqueRanks.length === 5) {
    if (uniqueRanks[0] - uniqueRanks[4] === 4) {
      isStraight = true;
      straightHighCard = uniqueRanks[0];
    } else if (uniqueRanks[0] === 14 && uniqueRanks[1] === 5 && uniqueRanks[4] === 2) {
      // Ace-low straight: A, 5, 4, 3, 2
      isStraight = true;
      straightHighCard = 5;
    }
  }

  // Count ranks for pairs, trips, quads
  const rankCounts = {};
  ranks.forEach(r => {
    rankCounts[r] = (rankCounts[r] || 0) + 1;
  });

  const counts = Object.entries(rankCounts).map(([r, count]) => ({
    rank: parseInt(r),
    count: count
  }));
  
  // Sort by count descending, then rank descending
  counts.sort((a, b) => {
    if (b.count !== a.count) return b.count - a.count;
    return b.rank - a.rank;
  });

  const groups = counts.map(c => c.count);
  const groupRanks = counts.map(c => c.rank);

  let rank = 0;
  let tiebreakers = [];

  if (isFlush && isStraight) {
    rank = 8; // Straight Flush
    tiebreakers = [straightHighCard];
  } else if (groups[0] === 4) {
    rank = 7; // Four of a Kind
    tiebreakers = [...groupRanks, counts.find(c => c.count === 1).rank];
  } else if (groups[0] === 3 && groups[1] === 2) {
    rank = 6; // Full House
    tiebreakers = [...groupRanks];
  } else if (isFlush) {
    rank = 5; // Flush
    tiebreakers = ranks; // Ranks are already sorted desc
  } else if (isStraight) {
    rank = 4; // Straight
    tiebreakers = [straightHighCard];
  } else if (groups[0] === 3) {
    rank = 3; // Three of a Kind
    const kickers = groupRanks.filter(r => r !== groupRanks[0]).sort((a, b) => b - a);
    tiebreakers = [...groupRanks.slice(0, 1), ...kickers];
  } else if (groups[0] === 2 && groups[1] === 2) {
    rank = 2; // Two Pair
    const pairRanks = groupRanks.filter(r => r !== groupRanks[2]); // Top 2 pairs
    const kicker = groupRanks[2];
    tiebreakers = [...pairRanks, kicker];
  } else if (groups[0] === 2) {
    rank = 1; // One Pair
    const pairRank = groupRanks[0];
    const kickers = groupRanks.filter(r => r !== pairRank).sort((a, b) => b - a);
    tiebreakers = [pairRank, ...kickers];
  } else {
    rank = 0; // High Card
    tiebreakers = ranks;
  }

  return { rank, tiebreakers };
}

function compareHands(hand1, hand2) {
  if (hand1.rank !== hand2.rank) {
    return hand1.rank - hand2.rank;
  }
  
  for (let i = 0; i < hand1.tiebreakers.length; i++) {
    if (hand1.tiebreakers[i] !== hand2.tiebreakers[i]) {
      return hand1.tiebreakers[i] - hand2.tiebreakers[i];
    }
  }
  
  return 0;
}
