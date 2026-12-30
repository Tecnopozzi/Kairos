//
// This is only a SKELETON file for the 'Two Bucket' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class TwoBucket {
  constructor(bucketOneSize, bucketTwoSize, goal, startBucket) {
    this.bucketOneSize = bucketOneSize;
    this.bucketTwoSize = bucketTwoSize;
    this.goal = goal;
    this.startBucket = startBucket;
  }

  solve() {
    // Check if goal is larger than both buckets
    if (this.goal > this.bucketOneSize && this.goal > this.bucketTwoSize) {
      throw new Error('Goal not reachable');
    }

    // Check if goal is not divisible by GCD of bucket sizes
    const gcd = (a, b) => b === 0 ? a : gcd(b, a % b);
    if (this.goal % gcd(this.bucketOneSize, this.bucketTwoSize) !== 0) {
      throw new Error('Goal not reachable');
    }

    const visited = new Set();
    const queue = [];
    
    let startState;

    if (this.startBucket === 'one') {
      startState = [this.bucketOneSize, 0];
    } else {
      startState = [0, this.bucketTwoSize];
    }

    // Check if the goal is reached in the first move (filling the start bucket)
    if (this.goal === startState[0]) {
      return {
        moves: 1,
        goalBucket: 'one',
        otherBucket: startState[1]
      };
    }
    if (this.goal === startState[1]) {
      return {
        moves: 1,
        goalBucket: 'two',
        otherBucket: startState[0]
      };
    }

    queue.push({
      state: startState,
      moves: 1
    });
    visited.add(startState.join(','));

    while (queue.length > 0) {
      const { state, moves } = queue.shift();
      const [b1, b2] = state;

      // Generate all possible next states
      const nextStates = [];

      // 1. Fill bucket 1
      nextStates.push([this.bucketOneSize, b2]);
      // 2. Fill bucket 2
      nextStates.push([b1, this.bucketTwoSize]);
      // 3. Empty bucket 1
      nextStates.push([0, b2]);
      // 4. Empty bucket 2
      nextStates.push([b1, 0]);
      // 5. Pour bucket 1 into bucket 2
      const pour1to2 = Math.min(b1, this.bucketTwoSize - b2);
      nextStates.push([b1 - pour1to2, b2 + pour1to2]);
      // 6. Pour bucket 2 into bucket 1
      const pour2to1 = Math.min(b2, this.bucketOneSize - b1);
      nextStates.push([b1 + pour2to1, b2 - pour2to1]);

      for (const nextState of nextStates) {
        const [nb1, nb2] = nextState;
        const key = nextState.join(',');

        // Rule: After an action, you may not arrive at a state where the initial starting bucket is empty and the other bucket is full.
        if (this.startBucket === 'one' && nb1 === 0 && nb2 === this.bucketTwoSize) {
          continue;
        }
        if (this.startBucket === 'two' && nb2 === 0 && nb1 === this.bucketOneSize) {
          continue;
        }

        if (!visited.has(key)) {
          visited.add(key);
          
          // Check if goal is met
          if (nb1 === this.goal) {
            return {
              moves: moves + 1,
              goalBucket: 'one',
              otherBucket: nb2
            };
          }
          if (nb2 === this.goal) {
            return {
              moves: moves + 1,
              goalBucket: 'two',
              otherBucket: nb1
            };
          }

          queue.push({
            state: nextState,
            moves: moves + 1
          });
        }
      }
    }
    
    throw new Error('Goal not reachable');
  }
}
