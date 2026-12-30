import java.awt.Point;
import java.util.Map;
import java.util.Set;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.EnumSet;
import java.util.HashMap;

class GoCounting {

    enum Player {
        BLACK, WHITE, NONE
    }

    private final int width;
    private final int height;
    private final char[][] board;

    GoCounting(String board) {
        String[] rows = board.split("\n");
        this.height = rows.length;
        if (height > 0) {
            this.width = rows[0].length();
        } else {
            this.width = 0;
        }
        this.board = new char[height][width];
        for (int i = 0; i < height; i++) {
            this.board[i] = rows[i].toCharArray();
        }
    }

    Player getTerritoryOwner(int x, int y) {
        if (!isWithinBounds(x, y)) {
            throw new IllegalArgumentException("Invalid coordinate");
        }

        if (board[y][x] != ' ') {
            return Player.NONE;
        }

        Set<Point> territory = getTerritory(x, y);
        if (territory.isEmpty()) {
            return Player.NONE;
        }

        boolean blackBordered = false;
        boolean whiteBordered = false;

        for (Point p : territory) {
            int px = p.x;
            int py = p.y;

            int[] dx = {-1, 1, 0, 0};
            int[] dy = {0, 0, -1, 1};

            for (int i = 0; i < 4; i++) {
                int nx = px + dx[i];
                int ny = py + dy[i];

                if (isWithinBounds(nx, ny)) {
                    char stone = board[ny][nx];
                    if (stone == 'B') {
                        blackBordered = true;
                    } else if (stone == 'W') {
                        whiteBordered = true;
                    }
                }
            }
        }

        if (blackBordered && !whiteBordered) {
            return Player.BLACK;
        } else if (whiteBordered && !blackBordered) {
            return Player.WHITE;
        } else {
            return Player.NONE;
        }
    }

    Set<Point> getTerritory(int x, int y) {
        if (!isWithinBounds(x, y)) {
            throw new IllegalArgumentException("Invalid coordinate");
        }

        if (board[y][x] != ' ') {
            return new HashSet<>();
        }

        Set<Point> territory = new HashSet<>();
        List<Point> queue = new ArrayList<>();
        queue.add(new Point(x, y));
        territory.add(new Point(x, y));

        int[] dx = {-1, 1, 0, 0};
        int[] dy = {0, 0, -1, 1};

        int head = 0;
        while (head < queue.size()) {
            Point current = queue.get(head++);
            int cx = current.x;
            int cy = current.y;

            for (int i = 0; i < 4; i++) {
                int nx = cx + dx[i];
                int ny = cy + dy[i];

                if (isWithinBounds(nx, ny)) {
                    if (board[ny][nx] == ' ' && !territory.contains(new Point(nx, ny))) {
                        territory.add(new Point(nx, ny));
                        queue.add(new Point(nx, ny));
                    }
                }
            }
        }

        return territory;
    }

    Map<Player, Set<Point>> getTerritories() {
        Map<Player, Set<Point>> territories = new HashMap<>();
        territories.put(Player.BLACK, new HashSet<>());
        territories.put(Player.WHITE, new HashSet<>());
        territories.put(Player.NONE, new HashSet<>());

        Set<Point> visited = new HashSet<>();

        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) {
                if (board[y][x] == ' ' && !visited.contains(new Point(x, y))) {
                    Set<Point> territory = getTerritory(x, y);
                    Player owner = getTerritoryOwner(x, y);

                    for (Point p : territory) {
                        visited.add(p);
                        territories.get(owner).add(p);
                    }
                }
            }
        }

        return territories;
    }

    private boolean isWithinBounds(int x, int y) {
        return x >= 0 && x < width && y >= 0 && y < height;
    }
}
