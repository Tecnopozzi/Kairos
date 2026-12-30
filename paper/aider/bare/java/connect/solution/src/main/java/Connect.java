import java.util.ArrayDeque;
import java.util.Queue;

class Connect {

    private final char[][] board;
    private final int rows;
    private final int cols;

    public Connect(String[] board) {
        this.board = new char[board.length][];
        int maxLen = 0;
        for (int i = 0; i < board.length; i++) {
            String cleaned = board[i].replace(" ", "");
            this.board[i] = cleaned.toCharArray();
            if (cleaned.length() > maxLen) {
                maxLen = cleaned.length();
            }
        }
        this.rows = board.length;
        this.cols = maxLen;
    }

    public Winner computeWinner() {
        if (hasWinner('X')) {
            return Winner.BLACK;
        }
        if (hasWinner('O')) {
            return Winner.WHITE;
        }
        return Winner.NONE;
    }

    private boolean hasWinner(char player) {
        if (player == 'X') {
            // Left to Right
            Queue<int[]> queue = new ArrayDeque<>();
            for (int r = 0; r < rows; r++) {
                if (r < board.length && board[r].length > 0) {
                    if (board[r][0] == 'X') {
                        queue.add(new int[]{r, 0});
                    }
                }
            }
            boolean[][] visited = new boolean[rows][cols];
            while (!queue.isEmpty()) {
                int[] curr = queue.poll();
                int r = curr[0];
                int c = curr[1];
                
                if (r < 0 || r >= rows || c < 0 || c >= (r < board.length ? board[r].length : 0)) {
                    continue;
                }
                
                if (visited[r][c]) {
                    continue;
                }
                visited[r][c] = true;
                
                if (board[r][c] != 'X') {
                    continue;
                }

                if (c == (r < board.length ? board[r].length - 1 : -1)) {
                    return true;
                }

                // Add neighbors
                int[][] neighbors = {
                    {r, c - 1},   // Left
                    {r, c + 1},   // Right
                    {r - 1, c - 1}, // Top-Left
                    {r - 1, c},     // Top-Right
                    {r + 1, c},     // Bottom-Left
                    {r + 1, c + 1}  // Bottom-Right
                };

                for (int[] n : neighbors) {
                    int nr = n[0];
                    int nc = n[1];
                    if (nr >= 0 && nr < rows && nc >= 0 && nc < (nr < board.length ? board[nr].length : 0)) {
                        if (!visited[nr][nc] && board[nr][nc] == 'X') {
                            queue.add(new int[]{nr, nc});
                        }
                    }
                }
            }
        } else if (player == 'O') {
            // Top to Bottom
            Queue<int[]> queue = new ArrayDeque<>();
            for (int c = 0; c < cols; c++) {
                if (0 < board.length && board[0].length > c) {
                    if (board[0][c] == 'O') {
                        queue.add(new int[]{0, c});
                    }
                }
            }
            boolean[][] visited = new boolean[rows][cols];
            while (!queue.isEmpty()) {
                int[] curr = queue.poll();
                int r = curr[0];
                int c = curr[1];
                
                if (r < 0 || r >= rows || c < 0 || c >= (r < board.length ? board[r].length : 0)) {
                    continue;
                }
                
                if (visited[r][c]) {
                    continue;
                }
                visited[r][c] = true;
                
                if (board[r][c] != 'O') {
                    continue;
                }

                if (r == rows - 1) {
                    return true;
                }

                int[][] neighbors = {
                    {r, c - 1},   // Left
                    {r, c + 1},   // Right
                    {r - 1, c - 1}, // Top-Left
                    {r - 1, c},     // Top-Right
                    {r + 1, c},     // Bottom-Left
                    {r + 1, c + 1}  // Bottom-Right
                };

                for (int[] n : neighbors) {
                    int nr = n[0];
                    int nc = n[1];
                    if (nr >= 0 && nr < rows && nc >= 0 && nc < (nr < board.length ? board[nr].length : 0)) {
                        if (!visited[nr][nc] && board[nr][nc] == 'O') {
                            queue.add(new int[]{nr, nc});
                        }
                    }
                }
            }
        }
        return false;
    }
}
