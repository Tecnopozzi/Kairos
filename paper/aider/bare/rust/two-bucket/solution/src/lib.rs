#[derive(PartialEq, Eq, Debug)]
pub enum Bucket {
    One,
    Two,
}

/// A struct to hold your results in.
#[derive(PartialEq, Eq, Debug)]
pub struct BucketStats {
    /// The total number of "moves" it should take to reach the desired number of liters, including
    /// the first fill.
    pub moves: u8,
    /// Which bucket should end up with the desired number of liters? (Either "one" or "two")
    pub goal_bucket: Bucket,
    /// How many liters are left in the other bucket?
    pub other_bucket: u8,
}

/// Solve the bucket problem
pub fn solve(
    capacity_1: u8,
    capacity_2: u8,
    goal: u8,
    start_bucket: &Bucket,
) -> Option<BucketStats> {
    let (init_b1, init_b2) = match start_bucket {
        Bucket::One => (capacity_1, 0),
        Bucket::Two => (0, capacity_2),
    };

    // Check if the goal is immediately reachable by the initial fill
    if goal == init_b1 {
        return Some(BucketStats {
            moves: 1,
            goal_bucket: Bucket::One,
            other_bucket: init_b2,
        });
    }
    if goal == init_b2 {
        return Some(BucketStats {
            moves: 1,
            goal_bucket: Bucket::Two,
            other_bucket: init_b1,
        });
    }

    // BFS
    let mut queue = std::collections::VecDeque::new();
    let mut visited = std::collections::HashSet::new();

    // State: (b1, b2, moves)
    queue.push_back((init_b1, init_b2, 1));
    visited.insert((init_b1, init_b2));

    while let Some((b1, b2, moves)) = queue.pop_front() {
        // Generate all possible next states
        let next_states = vec![
            // Pour 1 -> 2
            {
                let pour = b1.min(capacity_2 - b2);
                (b1 - pour, b2 + pour)
            },
            // Pour 2 -> 1
            {
                let pour = b2.min(capacity_1 - b1);
                (b1 + pour, b2 - pour)
            },
            // Empty 1
            (0, b2),
            // Empty 2
            (b1, 0),
            // Fill 1
            (capacity_1, b2),
            // Fill 2
            (b1, capacity_2),
        ];

        for (nb1, nb2) in next_states {
            // Rule: After an action, you may not arrive at a state where the initial starting bucket is empty and the other bucket is full.
            if start_bucket == &Bucket::One && nb1 == 0 && nb2 == capacity_2 {
                continue;
            }
            if start_bucket == &Bucket::Two && nb2 == 0 && nb1 == capacity_1 {
                continue;
            }

            if visited.contains(&(nb1, nb2)) {
                continue;
            }

            // Check goal
            if nb1 == goal {
                return Some(BucketStats {
                    moves: moves + 1,
                    goal_bucket: Bucket::One,
                    other_bucket: nb2,
                });
            }
            if nb2 == goal {
                return Some(BucketStats {
                    moves: moves + 1,
                    goal_bucket: Bucket::Two,
                    other_bucket: nb1,
                });
            }

            visited.insert((nb1, nb2));
            queue.push_back((nb1, nb2, moves + 1));
        }
    }

    None
}
