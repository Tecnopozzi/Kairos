//
// This is only a SKELETON file for the 'Connect' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class Board {
  constructor(board) {
    this.board = board.map((row) => row.replace(/\s/g, '').split(''));
  }

  winner() {
    const rows = this.board.length;
    if (rows === 0) return '';
    const cols = this.board[0].length;
    if (cols === 0) return '';

    // Check for 'O' winning (Top to Bottom)
    if (this._checkWin('O')) {
      return 'O';
    }

    // Check for 'X' winning (Left to Right)
    if (this._checkWin('X')) {
      return 'X';
    }

    return '';
  }

  _checkWin(player) {
    const rows = this.board.length;
    const cols = this.board[0].length;
    const visited = new Set();
    const queue = [];

    // Initialize queue with starting positions
    if (player === 'O') {
      // Top side: row 0
      for (let c = 0; c < cols; c++) {
        if (this.board[0][c] === 'O') {
          queue.push([0, c]);
          visited.add(`0,${c}`);
        }
      }
    } else if (player === 'X') {
      // Left side: col 0
      for (let r = 0; r < rows; r++) {
        if (this.board[r][0] === 'X') {
          queue.push([r, 0]);
          visited.add(`${r},0`);
        }
      }
    }

    // BFS
    while (queue.length > 0) {
      const [r, c] = queue.shift();

      // Check if reached the opposite side
      if (player === 'O' && r === rows - 1) {
        return true;
      }
      if (player === 'X' && c === cols - 1) {
        return true;
      }

      // Get neighbors
      const neighbors = this._getNeighbors(r, c);
      for (const [nr, nc] of neighbors) {
        const key = `${nr},${nc}`;
        if (!visited.has(key) && this.board[nr][nc] === player) {
          visited.add(key);
          queue.push([nr, nc]);
        }
      }
    }

    return false;
  }

  _getNeighbors(r, c) {
    // Hexagonal grid neighbors in a skewed coordinate system
    // The board is represented as a rectangular array of characters after removing spaces.
    // The connectivity follows these offsets in the 2D array:
    const directions = [
      [-1, -1], // Top-Left
      [-1, 0],  // Top-Right
      [0, -1],  // Left
      [0, 1],   // Right
      [1, 0],   // Bottom-Left
      [1, 1],   // Bottom-Right
    ];

    const neighbors = [];
    for (const [dr, dc] of directions) {
      const nr = r + dr;
      const nc = c + dc;
      if (nr >= 0 && nr < this.board.length && nc >= 0 && nc < this.board[0].length) {
        neighbors.push([nr, nc]);
      }
    }
    return neighbors;
  }
}
