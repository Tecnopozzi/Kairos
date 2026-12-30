/// Given a list of poker hands, return a list of those hands which win.
///
/// Note the type signature: this function should return _the same_ reference to
/// the winning hand(s) as were passed in, not reconstructed strings which happen to be equal.
pub fn winning_hands<'a>(hands: &[&'a str]) -> Vec<&'a str> {
    if hands.is_empty() {
        return Vec::new();
    }

    let parsed_hands: Vec<(Hand, &str)> = hands
        .iter()
        .map(|h| (Hand::parse(*h), *h))
        .collect();

    let max_hand = parsed_hands
        .iter()
        .map(|(h, _)| h)
        .max()
        .expect("hands is not empty");

    parsed_hands
        .into_iter()
        .filter(|(h, _)| h == max_hand)
        .map(|(_, s)| s)
        .collect()
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Suit {
    H,
    D,
    C,
    S,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Rank {
    Two = 2,
    Three,
    Four,
    Five,
    Six,
    Seven,
    Eight,
    Nine,
    Ten,
    Jack,
    Queen,
    King,
    Ace,
}

impl Rank {
    fn from_char(c: char) -> Option<Rank> {
        match c {
            '2' => Some(Rank::Two),
            '3' => Some(Rank::Three),
            '4' => Some(Rank::Four),
            '5' => Some(Rank::Five),
            '6' => Some(Rank::Six),
            '7' => Some(Rank::Seven),
            '8' => Some(Rank::Eight),
            '9' => Some(Rank::Nine),
            'T' => Some(Rank::Ten),
            'J' => Some(Rank::Jack),
            'Q' => Some(Rank::Queen),
            'K' => Some(Rank::King),
            'A' => Some(Rank::Ace),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum HandType {
    HighCard,
    OnePair,
    TwoPair,
    ThreeOfAKind,
    Straight,
    Flush,
    FullHouse,
    FourOfAKind,
    StraightFlush,
}

#[derive(Debug, Clone, PartialEq, Eq)]
struct Hand {
    hand_type: HandType,
    tie_breakers: Vec<u8>,
}

impl PartialOrd for Hand {
    fn partial_cmp(&self, other: &Hand) -> Option<std::cmp::Ordering> {
        Some(self.cmp(other))
    }
}

impl Ord for Hand {
    fn cmp(&self, other: &Hand) -> std::cmp::Ordering {
        self.hand_type
            .cmp(&other.hand_type)
            .then_with(|| self.tie_breakers.cmp(&other.tie_breakers))
    }
}

impl Hand {
    fn parse(s: &str) -> Hand {
        let cards: Vec<&str> = s.split_whitespace().collect();
        let mut ranks = Vec::new();
        let mut suits = Vec::new();

        for card in cards {
            let rank_char = card.chars().next().unwrap();
            let suit_char = card.chars().last().unwrap();
            
            let rank = Rank::from_char(rank_char).unwrap();
            let suit = match suit_char {
                'H' => Suit::H,
                'D' => Suit::D,
                'C' => Suit::C,
                'S' => Suit::S,
                _ => panic!("Invalid suit"),
            };
            
            ranks.push(rank);
            suits.push(suit);
        }

        let is_flush = suits.iter().all(|&s| s == suits[0]);
        
        // Sort ranks descending for easier processing
        let mut sorted_ranks = ranks.clone();
        sorted_ranks.sort_by(|a, b| b.cmp(a));
        
        // Check for straight
        let is_straight = Self::is_straight(&sorted_ranks);
        
        // Count frequencies
        let mut counts: Vec<(Rank, u8)> = Vec::new();
        for r in &sorted_ranks {
            if let Some((_, count)) = counts.iter_mut().find(|(rank, _)| rank == r) {
                *count += 1;
            } else {
                counts.push((*r, 1));
            }
        }
        
        // Sort counts by frequency desc, then rank desc
        counts.sort_by(|a, b| {
            b.1.cmp(&a.1).then_with(|| a.0.cmp(&b.0))
        });

        let hand_type = if is_flush && is_straight {
            HandType::StraightFlush
        } else if counts[0].1 == 4 {
            HandType::FourOfAKind
        } else if counts[0].1 == 3 && counts[1].1 == 2 {
            HandType::FullHouse
        } else if is_flush {
            HandType::Flush
        } else if is_straight {
            HandType::Straight
        } else if counts[0].1 == 3 {
            HandType::ThreeOfAKind
        } else if counts[0].1 == 2 && counts[1].1 == 2 {
            HandType::TwoPair
        } else if counts[0].1 == 2 {
            HandType::OnePair
        } else {
            HandType::HighCard
        };

        let tie_breakers = Self::generate_tie_breakers(&counts, &sorted_ranks, is_straight, hand_type);

        Hand {
            hand_type,
            tie_breakers,
        }
    }

    fn is_straight(ranks: &[Rank]) -> bool {
        if ranks.len() != 5 {
            return false;
        }
        
        // Check standard straight
        let mut unique_ranks: Vec<u8> = ranks.iter().map(|r| *r as u8).collect();
        unique_ranks.sort();
        unique_ranks.dedup();
        
        if unique_ranks.len() != 5 {
            return false;
        }
        
        // Check if consecutive
        let mut is_consecutive = true;
        for i in 0..4 {
            if unique_ranks[i] + 1 != unique_ranks[i+1] {
                is_consecutive = false;
                break;
            }
        }
        
        if is_consecutive {
            return true;
        }
        
        // Check Ace-low straight (A, 2, 3, 4, 5)
        // Ranks: Ace(14), 2, 3, 4, 5
        if unique_ranks == vec![2, 3, 4, 5, 14] {
            return true;
        }
        
        false
    }

    fn generate_tie_breakers(counts: &[(Rank, u8)], sorted_ranks: &[Rank], is_straight: bool, hand_type: HandType) -> Vec<u8> {
        let mut tb = Vec::new();
        
        match hand_type {
            HandType::Straight | HandType::StraightFlush => {
                // Only high card matters
                tb.push(sorted_ranks[0] as u8);
            }
            HandType::FourOfAKind => {
                // Quad rank, then kicker
                tb.push(counts[0].0 as u8);
                // Kickers: the remaining card
                // counts[1] is the kicker
                tb.push(counts[1].0 as u8);
            }
            HandType::FullHouse => {
                // Trip rank, then pair rank
                tb.push(counts[0].0 as u8);
                tb.push(counts[1].0 as u8);
            }
            HandType::Flush => {
                // All 5 cards sorted by rank desc
                for r in sorted_ranks {
                    tb.push(*r as u8);
                }
            }
            HandType::ThreeOfAKind => {
                // Trip rank, then kickers sorted desc
                tb.push(counts[0].0 as u8);
                // Kickers are the rest
                // counts[1] and counts[2] are kickers
                tb.push(counts[1].0 as u8);
                tb.push(counts[2].0 as u8);
            }
            HandType::TwoPair => {
                // Higher pair, lower pair, kicker
                tb.push(counts[0].0 as u8);
                tb.push(counts[1].0 as u8);
                tb.push(counts[2].0 as u8);
            }
            HandType::OnePair => {
                // Pair rank, then kickers sorted desc
                tb.push(counts[0].0 as u8);
                tb.push(counts[1].0 as u8);
                tb.push(counts[2].0 as u8);
                tb.push(counts[3].0 as u8);
            }
            HandType::HighCard => {
                // All 5 cards sorted desc
                for r in sorted_ranks {
                    tb.push(*r as u8);
                }
            }
        }
        
        tb
    }
}
