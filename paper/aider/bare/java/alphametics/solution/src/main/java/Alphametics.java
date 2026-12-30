import java.util.Map;
import java.util.HashMap;
import java.util.Set;
import java.util.HashSet;
import java.util.List;
import java.util.ArrayList;
import java.util.regex.Pattern;
import java.util.regex.Matcher;

class Alphametics {
    private final String userInput;
    private Map<Character, Integer> solution;

    Alphametics(String userInput) {
        this.userInput = userInput;
        this.solution = null;
    }

    Map<Character, Integer> solve() throws UnsolvablePuzzleException {
        if (solution != null) {
            return solution;
        }

        // Parse the puzzle
        // Format: "SEND + MORE = MONEY"
        String[] parts = userInput.split("==|\\+");
        if (parts.length < 2) {
            throw new UnsolvablePuzzleException();
        }

        String leftSide = parts[0].trim();
        String rightSide = parts[1].trim();

        // Split left side by "+"
        String[] leftWords = leftSide.split("\\+");
        String[] rightWords = rightSide.split("\\s*"); // Should just be one word usually, but let's be safe
        
        if (rightWords.length != 1) {
             throw new UnsolvablePuzzleException();
        }
        String resultWord = rightWords[0].trim();

        Set<Character> uniqueLetters = new HashSet<>();
        for (String word : leftWords) {
            String trimmed = word.trim();
            for (char c : trimmed.toCharArray()) {
                if (Character.isLetter(c)) {
                    uniqueLetters.add(Character.toUpperCase(c));
                }
            }
        }
        for (char c : resultWord.toCharArray()) {
            if (Character.isLetter(c)) {
                uniqueLetters.add(Character.toUpperCase(c));
            }
        }

        if (uniqueLetters.size() > 10) {
            throw new UnsolvablePuzzleException();
        }

        // Identify leading letters (cannot be 0)
        Set<Character> leadingLetters = new HashSet<>();
        for (String word : leftWords) {
            String trimmed = word.trim();
            if (!trimmed.isEmpty()) {
                leadingLetters.add(Character.toUpperCase(trimmed.charAt(0)));
            }
        }
        if (!resultWord.isEmpty()) {
            leadingLetters.add(Character.toUpperCase(resultWord.charAt(0)));
        }

        // Calculate coefficients for each letter
        // Value = sum(letters * coefficient) == 0
        // Coefficient is positive for left side words, negative for right side word
        Map<Character, Long> coefficients = new HashMap<>();
        for (char c : uniqueLetters) {
            coefficients.put(c, 0L);
        }

        for (String word : leftWords) {
            String trimmed = word.trim();
            long multiplier = 1;
            for (int i = trimmed.length() - 1; i >= 0; i--) {
                char c = Character.toUpperCase(trimmed.charAt(i));
                coefficients.put(c, coefficients.get(c) + multiplier);
                multiplier *= 10;
            }
        }

        long resultMultiplier = 1;
        for (int i = resultWord.length() - 1; i >= 0; i--) {
            char c = Character.toUpperCase(resultWord.charAt(i));
            coefficients.put(c, coefficients.get(c) - resultMultiplier);
            resultMultiplier *= 10;
        }

        // Convert map to list for easier processing
        List<Character> letters = new ArrayList<>(uniqueLetters);
        int n = letters.size();
        
        // We need to assign digits 0-9 to these letters
        // Use backtracking
        
        // Sort letters by coefficient magnitude descending to prune faster? 
        // Or just standard backtracking. Given max 10 letters, 10! is 3.6M, which is manageable.
        
        int[] digits = new int[n];
        boolean[] used = new boolean[10];
        
        if (solveBacktrack(letters, coefficients, leadingLetters, digits, used, 0)) {
            solution = new HashMap<>();
            for (int i = 0; i < n; i++) {
                solution.put(letters.get(i), digits[i]);
            }
            return solution;
        } else {
            throw new UnsolvablePuzzleException();
        }
    }
    
    private boolean solveBacktrack(List<Character> letters, Map<Character, Long> coefficients, Set<Character> leadingLetters, int[] digits, boolean[] used, int index) {
        if (index == letters.size()) {
            // Check if sum is zero
            long sum = 0;
            for (int i = 0; i < letters.size(); i++) {
                sum += coefficients.get(letters.get(i)) * digits[i];
            }
            return sum == 0;
        }
        
        char c = letters.get(index);
        boolean isLeading = leadingLetters.contains(c);
        
        for (int d = 0; d <= 9; d++) {
            if (d == 0 && isLeading) continue;
            if (used[d]) continue;
            
            digits[index] = d;
            used[d] = true;
            
            if (solveBacktrack(letters, coefficients, leadingLetters, digits, used, index + 1)) {
                return true;
            }
            
            used[d] = false;
        }
        
        return false;
    }
}
