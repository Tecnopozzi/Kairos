import java.util.LinkedList;
import java.util.Queue;
import java.util.HashSet;
import java.util.Set;

class TwoBucket {
    private final int bucketOneCap;
    private final int bucketTwoCap;
    private final int desiredLiters;
    private final String startBucket;
    private int totalMoves;
    private String finalBucket;
    private int otherBucket;

    TwoBucket(int bucketOneCap, int bucketTwoCap, int desiredLiters, String startBucket) {
        this.bucketOneCap = bucketOneCap;
        this.bucketTwoCap = bucketTwoCap;
        this.desiredLiters = desiredLiters;
        this.startBucket = startBucket;

        // Validate input
        if (desiredLiters > Math.max(bucketOneCap, bucketTwoCap)) {
            throw new IllegalArgumentException("Desired liters cannot be greater than the largest bucket capacity.");
        }
        
        // Check for impossible cases (GCD check)
        if (desiredLiters > 0 && desiredLiters % gcd(bucketOneCap, bucketTwoCap) != 0) {
            throw new IllegalArgumentException("Desired liters cannot be measured.");
        }

        solve();
    }

    private void solve() {
        Queue<State> queue = new LinkedList<>();
        Set<String> visited = new HashSet<>();

        int initialOne = 0;
        int initialTwo = 0;

        if ("one".equals(startBucket)) {
            initialOne = bucketOneCap;
        } else {
            initialTwo = bucketTwoCap;
        }

        State initialState = new State(initialOne, initialTwo, 1);
        queue.add(initialState);
        visited.add(initialOne + "," + initialTwo);

        while (!queue.isEmpty()) {
            State current = queue.poll();

            if (current.bucketOne == desiredLiters) {
                this.totalMoves = current.moves;
                this.finalBucket = "one";
                this.otherBucket = current.bucketTwo;
                return;
            }

            if (current.bucketTwo == desiredLiters) {
                this.totalMoves = current.moves;
                this.finalBucket = "two";
                this.otherBucket = current.bucketOne;
                return;
            }

            // Generate next states
            int[] nextStates = getNextStates(current.bucketOne, current.bucketTwo);
            
            for (int i = 0; i < nextStates.length; i += 2) {
                int nextOne = nextStates[i];
                int nextTwo = nextStates[i + 1];
                
                String stateKey = nextOne + "," + nextTwo;

                // Check constraint: cannot end up with start bucket empty and other full
                if ("one".equals(startBucket)) {
                    if (nextOne == 0 && nextTwo == bucketTwoCap) {
                        continue;
                    }
                } else {
                    if (nextOne == bucketOneCap && nextTwo == 0) {
                        continue;
                    }
                }

                if (!visited.contains(stateKey)) {
                    visited.add(stateKey);
                    queue.add(new State(nextOne, nextTwo, current.moves + 1));
                }
            }
        }
        
        throw new IllegalArgumentException("Solution not found.");
    }

    private int[] getNextStates(int b1, int b2) {
        int[] states = new int[12]; // 6 pairs of (b1, b2)
        int idx = 0;

        // 1. Fill bucket 1
        states[idx++] = bucketOneCap;
        states[idx++] = b2;

        // 2. Fill bucket 2
        states[idx++] = b1;
        states[idx++] = bucketTwoCap;

        // 3. Empty bucket 1
        states[idx++] = 0;
        states[idx++] = b2;

        // 4. Empty bucket 2
        states[idx++] = b1;
        states[idx++] = 0;

        // 5. Pour bucket 1 into bucket 2
        int pour1to2 = Math.min(b1, bucketTwoCap - b2);
        states[idx++] = b1 - pour1to2;
        states[idx++] = b2 + pour1to2;

        // 6. Pour bucket 2 into bucket 1
        int pour2to1 = Math.min(b2, bucketOneCap - b1);
        states[idx++] = b1 + pour2to1;
        states[idx++] = b2 - pour2to1;

        return states;
    }

    private int gcd(int a, int b) {
        while (b != 0) {
            int temp = b;
            b = a % b;
            a = temp;
        }
        return a;
    }

    int getTotalMoves() {
        return totalMoves;
    }

    String getFinalBucket() {
        return finalBucket;
    }

    int getOtherBucket() {
        return otherBucket;
    }

    private static class State {
        int bucketOne;
        int bucketTwo;
        int moves;

        State(int bucketOne, int bucketTwo, int moves) {
            this.bucketOne = bucketOne;
            this.bucketTwo = bucketTwo;
            this.moves = moves;
        }
    }
}
