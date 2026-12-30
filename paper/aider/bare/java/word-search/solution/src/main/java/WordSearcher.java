import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.HashMap;
import javafx.util.Pair;

class WordSearcher {
    Map<String, Optional<WordLocation>> search(final Set<String> words, final char[][] grid) {
        Map<String, Optional<WordLocation>> result = new HashMap<>();
        if (grid == null || grid.length == 0) {
            for (String word : words) {
                result.put(word, Optional.empty());
            }
            return result;
        }

        int rows = grid.length;
        int cols = grid[0].length;

        for (String word : words) {
            Optional<WordLocation> location = findWord(grid, word, rows, cols);
            result.put(word, location);
        }
        return result;
    }

    private Optional<WordLocation> findWord(char[][] grid, String word, int rows, int cols) {
        int len = word.length();
        if (len == 0) {
            return Optional.empty();
        }

        // Directions: (row_delta, col_delta)
        int[][] directions = {
            {0, 1},   // right
            {0, -1},  // left
            {1, 0},   // down
            {-1, 0},  // up
            {1, 1},   // down-right
            {1, -1},  // down-left
            {-1, 1},  // up-right
            {-1, -1}  // up-left
        };

        for (int r = 0; r < rows; r++) {
            for (int c = 0; c < cols; c++) {
                for (int[] dir : directions) {
                    int dr = dir[0];
                    int dc = dir[1];
                    
                    // Check bounds for the end of the word
                    int endR = r + (len - 1) * dr;
                    int endC = c + (len - 1) * dc;

                    if (endR >= 0 && endR < rows && endC >= 0 && endC < cols) {
                        // Check if word matches
                        boolean match = true;
                        for (int i = 0; i < len; i++) {
                            if (grid[r + i * dr][c + i * dc] != word.charAt(i)) {
                                match = false;
                                break;
                            }
                        }
                        
                        if (match) {
                            // Found it. Return 1-based coordinates for start and end.
                            Pair<Integer, Integer> start = new Pair<>(r + 1, c + 1);
                            Pair<Integer, Integer> end = new Pair<>(endR + 1, endC + 1);
                            return Optional.of(new WordLocation(start, end));
                        }
                    }
                }
            }
        }
        return Optional.empty();
    }
}
