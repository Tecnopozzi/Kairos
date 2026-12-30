import java.util.List;
import java.util.ArrayList;

class BookStore {

    double calculateBasketCost(List<Integer> books) {
        if (books == null || books.isEmpty()) {
            return 0.0;
        }

        // Count occurrences of each book
        int[] counts = new int[5];
        for (int book : books) {
            if (book >= 1 && book <= 5) {
                counts[book - 1]++;
            }
        }

        // Greedily form groups of distinct books
        List<Integer> groups = new ArrayList<>();
        while (true) {
            int groupSize = 0;
            for (int i = 0; i < 5; i++) {
                if (counts[i] > 0) {
                    counts[i]--;
                    groupSize++;
                }
            }
            if (groupSize == 0) {
                break;
            }
            groups.add(groupSize);
        }

        // Count groups of each size
        int numGroupsOf1 = 0;
        int numGroupsOf2 = 0;
        int numGroupsOf3 = 0;
        int numGroupsOf4 = 0;
        int numGroupsOf5 = 0;

        for (int size : groups) {
            switch (size) {
                case 1:
                    numGroupsOf1++;
                    break;
                case 2:
                    numGroupsOf2++;
                    break;
                case 3:
                    numGroupsOf3++;
                    break;
                case 4:
                    numGroupsOf4++;
                    break;
                case 5:
                    numGroupsOf5++;
                    break;
            }
        }

        // Optimization:
        // Two groups of 4 cost: 2 * (4 * 8 * 0.8) = 51.2
        // One group of 5 and one group of 3 cost: (5 * 8 * 0.75) + (3 * 8 * 0.9) = 30.0 + 21.6 = 51.6
        // Since 51.2 < 51.6, it is cheaper to replace a (5, 3) pair with two (4, 4) groups.
        
        int pairsToReplace = Math.min(numGroupsOf5, numGroupsOf3);
        
        numGroupsOf5 -= pairsToReplace;
        numGroupsOf3 -= pairsToReplace;
        numGroupsOf4 += 2 * pairsToReplace;

        double total = 0.0;
        total += numGroupsOf1 * 1 * 8.0;
        total += numGroupsOf2 * 2 * 8.0 * 0.95;
        total += numGroupsOf3 * 3 * 8.0 * 0.90;
        total += numGroupsOf4 * 4 * 8.0 * 0.80;
        total += numGroupsOf5 * 5 * 8.0 * 0.75;

        return total;
    }

}
