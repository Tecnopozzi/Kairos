import java.util.List;
import java.util.ArrayList;
import java.util.Objects;

class PythagoreanTriplet {

    private final int a;
    private final int b;
    private final int c;

    PythagoreanTriplet(int a, int b, int c) {
        this.a = a;
        this.b = b;
        this.c = c;
    }

    static TripletListBuilder makeTripletsList() {
        return new TripletListBuilder();
    }

    static class TripletListBuilder {

        private int sum = 0;
        private int maxFactor = Integer.MAX_VALUE;

        TripletListBuilder thatSumTo(int sum) {
            this.sum = sum;
            return this;
        }

        TripletListBuilder withFactorsLessThanOrEqualTo(int maxFactor) {
            this.maxFactor = maxFactor;
            return this;
        }

        List<PythagoreanTriplet> build() {
            List<PythagoreanTriplet> triplets = new ArrayList<>();
            if (sum == 0) {
                return triplets;
            }

            // a < b < c
            // a + b + c = sum
            // a^2 + b^2 = c^2
            
            // From a + b + c = sum => c = sum - a - b
            // Substitute into a^2 + b^2 = c^2:
            // a^2 + b^2 = (sum - a - b)^2
            // a^2 + b^2 = sum^2 + a^2 + b^2 - 2*sum*a - 2*sum*b + 2*a*b
            // 0 = sum^2 - 2*sum*a - 2*sum*b + 2*a*b
            // 2*sum*b - 2*a*b = sum^2 - 2*sum*a
            // 2*b*(sum - a) = sum*(sum - 2*a)
            // b = sum*(sum - 2*a) / (2*(sum - a))
            
            // Constraints:
            // a < b < c
            // a < b => a < sum*(sum - 2*a) / (2*(sum - a))
            // b < c => b < sum - a - b => 2*b < sum - a
            
            // Upper bound for a:
            // Since a < b < c, a is the smallest.
            // 3a < a + b + c = sum => a < sum / 3
            
            for (int a = 1; a < sum / 3; a++) {
                long numerator = (long) sum * (sum - 2 * a);
                long denominator = 2L * (sum - a);
                
                if (denominator == 0) continue;
                
                if (numerator % denominator == 0) {
                    int b = (int) (numerator / denominator);
                    int c = sum - a - b;
                    
                    if (a < b && b < c) {
                        if (c <= maxFactor) {
                            triplets.add(new PythagoreanTriplet(a, b, c));
                        }
                    }
                }
            }
            
            return triplets;
        }

    }

    @Override
    public boolean equals(Object o) {
        if (this == o) return true;
        if (o == null || getClass() != o.getClass()) return false;
        PythagoreanTriplet that = (PythagoreanTriplet) o;
        return a == that.a && b == that.b && c == that.c;
    }

    @Override
    public int hashCode() {
        return Objects.hash(a, b, c);
    }

}
