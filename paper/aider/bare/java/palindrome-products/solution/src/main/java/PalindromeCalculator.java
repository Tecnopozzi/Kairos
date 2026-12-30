import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.SortedMap;
import java.util.TreeMap;

class PalindromeCalculator {

    SortedMap<Long, List<List<Integer>>> getPalindromeProductsWithFactors(int minFactor, int maxFactor) {
        if (minFactor > maxFactor) {
            throw new IllegalArgumentException("invalid input: min must be <= max");
        }

        SortedMap<Long, List<List<Integer>>> result = new TreeMap<>();
        
        Map<Long, List<List<Integer>>> allPalindromes = new HashMap<>();
        
        for (long i = minFactor; i <= maxFactor; i++) {
            for (long j = i; j <= maxFactor; j++) {
                long product = i * j;
                if (isPalindrome(product)) {
                    List<List<Integer>> factors = allPalindromes.get(product);
                    if (factors == null) {
                        factors = new ArrayList<>();
                        allPalindromes.put(product, factors);
                    }
                    factors.add(Arrays.asList((int)i, (int)j));
                }
            }
        }
        
        if (allPalindromes.isEmpty()) {
            return result;
        }
        
        long smallest = Long.MAX_VALUE;
        long largest = Long.MIN_VALUE;
        
        for (Long p : allPalindromes.keySet()) {
            if (p < smallest) {
                smallest = p;
            }
            if (p > largest) {
                largest = p;
            }
        }
        
        if (allPalindromes.containsKey(smallest)) {
            result.put(smallest, allPalindromes.get(smallest));
        }
        if (allPalindromes.containsKey(largest)) {
            result.put(largest, allPalindromes.get(largest));
        }
        
        return result;
    }
    
    private boolean isPalindrome(long number) {
        String s = String.valueOf(number);
        String reversed = new StringBuilder(s).reverse().toString();
        return s.equals(reversed);
    }
}
