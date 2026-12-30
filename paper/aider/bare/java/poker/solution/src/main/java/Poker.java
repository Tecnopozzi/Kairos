import java.util.List;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.stream.Collectors;

class Poker {

    private final List<String> hands;

    Poker(List<String> hands) {
        this.hands = hands;
    }

    List<String> getBestHands() {
        List<Hand> parsedHands = new ArrayList<>();
        for (String hand : hands) {
            parsedHands.add(new Hand(hand));
        }

        Hand bestHand = Collections.max(parsedHands);
        
        return parsedHands.stream()
                .filter(h -> h.compareTo(bestHand) == 0)
                .map(h -> h.originalHand)
                .collect(Collectors.toList());
    }

    private static class Hand implements Comparable<Hand> {
        private final String originalHand;
        private final List<Card> cards;
        private int rank;
        private List<Integer> tieBreakers;

        public Hand(String handStr) {
            this.originalHand = handStr;
            String[] parts = handStr.split(" ");
            cards = new ArrayList<>();
            for (String part : parts) {
                cards.add(new Card(part));
            }
            
            // Sort cards by value descending for easier comparison
            cards.sort(Comparator.comparingInt(c -> -c.value));
            
            evaluate();
        }

        private void evaluate() {
            boolean isFlush = cards.stream().allMatch(c -> c.suit.equals(cards.get(0).suit));
            
            // Check for straight
            boolean isStraight = true;
            // Special case for Ace-low straight (A, 2, 3, 4, 5)
            // In our sorted list (descending), this would be A, 5, 4, 3, 2 if we treated A as 14
            // But standard sorting puts A high.
            // Let's check standard straight first: values are consecutive descending
            for (int i = 0; i < cards.size() - 1; i++) {
                if (cards.get(i).value - cards.get(i + 1).value != 1) {
                    isStraight = false;
                    break;
                }
            }
            
            // Check for Ace-low straight (Wheel): A, 5, 4, 3, 2
            // Values: 14, 5, 4, 3, 2
            if (!isStraight) {
                if (cards.get(0).value == 14 && 
                    cards.get(1).value == 5 && 
                    cards.get(2).value == 4 && 
                    cards.get(3).value == 3 && 
                    cards.get(4).value == 2) {
                    isStraight = true;
                    // Reorder cards for tie-breaking: 5, 4, 3, 2, A
                    // We need to move the Ace to the end for consistent tie-breaking logic if we use the list directly
                    // Or just handle it in tie-breaker generation.
                    // Let's just note it's a straight. The tie breaker for wheel is 5-high.
                }
            }

            // Count ranks
            List<Integer> values = cards.stream().map(c -> c.value).collect(Collectors.toList());
            List<Integer> counts = new ArrayList<>();
            for (int i = 0; i < values.size(); i++) {
                if (i == 0 || !values.get(i).equals(values.get(i - 1))) {
                    counts.add(1);
                } else {
                    counts.set(counts.size() - 1, counts.get(counts.size() - 1) + 1);
                }
            }
            
            // Group by count to find pairs/trips/quads
            // We want to sort groups by count desc, then value desc
            List<int[]> groups = new ArrayList<>();
            for (int i = 0; i < values.size(); i++) {
                if (i == 0 || !values.get(i).equals(values.get(i - 1))) {
                    int count = 0;
                    for (int j = i; j < values.size(); j++) {
                        if (values.get(j).equals(values.get(i))) {
                            count++;
                        } else {
                            break;
                        }
                    }
                    groups.add(new int[]{values.get(i), count});
                }
            }
            
            // Sort groups: primary by count desc, secondary by value desc
            groups.sort((g1, g2) -> {
                if (g1[1] != g2[1]) {
                    return Integer.compare(g2[1], g1[1]);
                }
                return Integer.compare(g2[0], g1[0]);
            });
            
            int[] groupCounts = groups.stream().mapToInt(g -> g[1]).toArray();
            
            // Determine hand type
            if (isFlush && isStraight) {
                // Straight Flush
                // Tie breaker is the high card of the straight
                if (cards.get(0).value == 14 && cards.get(4).value == 2) {
                    // Wheel straight flush, high card is 5
                    this.rank = 9; 
                    this.tieBreakers = List.of(5);
                } else {
                    this.rank = 9;
                    this.tieBreakers = List.of(cards.get(0).value);
                }
            } else if (groupCounts[0] == 4) {
                // Four of a Kind
                this.rank = 8;
                this.tieBreakers = List.of(groups.get(0)[0], groups.get(1)[0]);
            } else if (groupCounts[0] == 3 && groupCounts[1] == 2) {
                // Full House
                this.rank = 7;
                this.tieBreakers = List.of(groups.get(0)[0], groups.get(1)[0]);
            } else if (isFlush) {
                // Flush
                this.rank = 6;
                this.tieBreakers = cards.stream().map(c -> c.value).collect(Collectors.toList());
            } else if (isStraight) {
                // Straight
                this.rank = 5;
                if (cards.get(0).value == 14 && cards.get(4).value == 2) {
                    this.tieBreakers = List.of(5);
                } else {
                    this.tieBreakers = List.of(cards.get(0).value);
                }
            } else if (groupCounts[0] == 3) {
                // Three of a Kind
                this.rank = 4;
                // Kickers are the remaining cards sorted desc
                List<Integer> kickers = groups.stream()
                    .skip(1)
                    .map(g -> g[0])
                    .collect(Collectors.toList());
                this.tieBreakers = new ArrayList<>();
                this.tieBreakers.add(groups.get(0)[0]);
                this.tieBreakers.addAll(kickers);
            } else if (groupCounts[0] == 2 && groupCounts[1] == 2) {
                // Two Pair
                this.rank = 3;
                List<Integer> kickers = groups.stream()
                    .skip(2)
                    .map(g -> g[0])
                    .collect(Collectors.toList());
                this.tieBreakers = new ArrayList<>();
                this.tieBreakers.add(groups.get(0)[0]);
                this.tieBreakers.add(groups.get(1)[0]);
                this.tieBreakers.addAll(kickers);
            } else if (groupCounts[0] == 2) {
                // One Pair
                this.rank = 2;
                List<Integer> kickers = groups.stream()
                    .skip(1)
                    .map(g -> g[0])
                    .collect(Collectors.toList());
                this.tieBreakers = new ArrayList<>();
                this.tieBreakers.add(groups.get(0)[0]);
                this.tieBreakers.addAll(kickers);
            } else {
                // High Card
                this.rank = 1;
                this.tieBreakers = cards.stream().map(c -> c.value).collect(Collectors.toList());
            }
        }

        @Override
        public int compareTo(Hand other) {
            if (this.rank != other.rank) {
                return Integer.compare(this.rank, other.rank);
            }
            for (int i = 0; i < Math.min(this.tieBreakers.size(), other.tieBreakers.size()); i++) {
                int cmp = Integer.compare(this.tieBreakers.get(i), other.tieBreakers.get(i));
                if (cmp != 0) {
                    return cmp;
                }
            }
            return 0;
        }
    }
    
    private static class Card {
        final int value;
        final String suit;

        public Card(String cardStr) {
            String rankPart = cardStr.substring(0, cardStr.length() - 1);
            this.suit = cardStr.substring(cardStr.length() - 1);
            
            switch (rankPart) {
                case "2": value = 2; break;
                case "3": value = 3; break;
                case "4": value = 4; break;
                case "5": value = 5; break;
                case "6": value = 6; break;
                case "7": value = 7; break;
                case "8": value = 8; break;
                case "9": value = 9; break;
                case "10": value = 10; break;
                case "J": value = 11; break;
                case "Q": value = 12; break;
                case "K": value = 13; break;
                case "A": value = 14; break;
                default: throw new IllegalArgumentException("Invalid card rank: " + rankPart);
            }
        }
    }
}
