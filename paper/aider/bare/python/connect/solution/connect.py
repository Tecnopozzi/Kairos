from collections import deque

class ConnectGame:
    def __init__(self, board):
        self.board = [line.split() for line in board.strip().split('\n')]
        self.rows = len(self.board)
        self.cols = len(self.board[0]) if self.rows > 0 else 0

    def get_winner(self):
        if not self.board or not self.board[0]:
            return ""

        # Check for O (Top to Bottom)
        if self._check_winner('O'):
            return 'O'
        
        # Check for X (Left to Right)
        if self._check_winner('X'):
            return 'X'
            
        return ""

    def _check_winner(self, player):
        if player == 'O':
            # Start from all 'O's in the first row
            queue = deque()
            visited = set()
            for c in range(self.cols):
                if self.board[0][c] == player:
                    queue.append((0, c))
                    visited.add((0, c))
            
            # Target is any 'O' in the last row
            while queue:
                r, c = queue.popleft()
                if r == self.rows - 1:
                    return True
                
                for nr, nc in self._get_neighbors(r, c):
                    if 0 <= nr < self.rows and 0 <= nc < self.cols:
                        if (nr, nc) not in visited and self.board[nr][nc] == player:
                            visited.add((nr, nc))
                            queue.append((nr, nc))
            return False

        elif player == 'X':
            # Start from all 'X's in the first column
            queue = deque()
            visited = set()
            for r in range(self.rows):
                if self.board[r][0] == player:
                    queue.append((r, 0))
                    visited.add((r, 0))
            
            # Target is any 'X' in the last column
            while queue:
                r, c = queue.popleft()
                if c == self.cols - 1:
                    return True
                
                for nr, nc in self._get_neighbors(r, c):
                    if 0 <= nr < self.rows and 0 <= nc < self.cols:
                        if (nr, nc) not in visited and self.board[nr][nc] == player:
                            visited.add((nr, nc))
                            queue.append((nr, nc))
            return False

    def _get_neighbors(self, r, c):
        # Hexagonal grid neighbors in a skewed coordinate system
        # Directions: (row_offset, col_offset)
        directions = [
            (-1, -1), (-1, 0),
            (0, -1),  (0, 1),
            (1, -1),  (1, 0)
        ]
        return [(r + dr, c + dc) for dr, dc in directions]
