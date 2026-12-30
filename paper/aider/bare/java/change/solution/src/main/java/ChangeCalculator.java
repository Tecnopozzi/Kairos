import java.util.List;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Arrays;

class ChangeCalculator {

    private final List<Integer> currencyCoins;

    ChangeCalculator(List<Integer> currencyCoins) {
        this.currencyCoins = currencyCoins;
    }

    List<Integer> computeMostEfficientChange(int grandTotal) {
        if (grandTotal < 0) {
            throw new IllegalArgumentException("Negative totals are not allowed.");
        }
        if (grandTotal == 0) {
            return new ArrayList<>();
        }

        int[] minCoins = new int[grandTotal + 1];
        int[] usedCoins = new int[grandTotal + 1];
        
        Arrays.fill(minCoins, Integer.MAX_VALUE);
        minCoins[0] = 0;

        for (int i = 1; i <= grandTotal; i++) {
            for (int coin : currencyCoins) {
                if (i - coin >= 0 && minCoins[i - coin] != Integer.MAX_VALUE) {
                    if (minCoins[i - coin] + 1 < minCoins[i]) {
                        minCoins[i] = minCoins[i - coin] + 1;
                        usedCoins[i] = coin;
                    }
                }
            }
        }

        if (minCoins[grandTotal] == Integer.MAX_VALUE) {
            throw new IllegalArgumentException("The total " + grandTotal + " cannot be represented in the given currency.");
        }

        List<Integer> result = new ArrayList<>();
        int remaining = grandTotal;
        while (remaining > 0) {
            int coin = usedCoins[remaining];
            result.add(coin);
            remaining -= coin;
        }

        return result;
    }

}
