WHITE = "W"
BLACK = "B"

class Board:
    """Count territories of each player in a Go game

    Args:
        board (list[str]): A two-dimensional Go board
    """

    def __init__(self, board):
        self.board = board
        self.rows = len(board)
        self.cols = len(board[0]) if self.rows > 0 else 0

    def territory(self, x, y):
        """Find the owner and the territories given a coordinate on
           the board

        Args:
            x (int): Column on the board
            y (int): Row on the board

        Returns:
            (str, set): A tuple, the first element being the owner
                        of that area.  One of "W", "B", "".  The
                        second being a set of coordinates, representing
                        the owner's territories.
        """
        if x < 0 or x >= self.cols or y < 0 or y >= self.rows:
            raise ValueError('Invalid coordinate')

        if self.board[y][x] != ' ':
            return ("", set())

        visited = set()
        queue = [(x, y)]
        visited.add((x, y))
        
        owners = set()
        
        while queue:
            cx, cy = queue.pop(0)
            
            # Check neighbors
            for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                nx, ny = cx + dx, cy + dy
                
                if 0 <= nx < self.cols and 0 <= ny < self.rows:
                    neighbor = self.board[ny][nx]
                    if neighbor == ' ':
                        if (nx, ny) not in visited:
                            visited.add((nx, ny))
                            queue.append((nx, ny))
                    else:
                        owners.add(neighbor)
        
        if len(owners) == 1:
            owner = owners.pop()
        else:
            owner = ""
            
        return (owner, visited)

    def territories(self):
        """Find the owners and the territories of the whole board

        Args:
            none

        Returns:
            dict(str, set): A dictionary whose key being the owner
                        , i.e. "W", "B", "".  The value being a set
                        of coordinates owned by the owner.
        """
        result = {"B": set(), "W": set(), "": set()}
        visited_global = set()
        
        for y in range(self.rows):
            for x in range(self.cols):
                if self.board[y][x] == ' ' and (x, y) not in visited_global:
                    owner, territory = self.territory(x, y)
                    visited_global.update(territory)
                    result[owner].update(territory)
                    
        return result
