//
// This is only a SKELETON file for the 'Go Counting' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class GoCounting {
  constructor(board) {
    this.board = board;
    this.height = board.length;
    this.width = board.length > 0 ? board[0].length : 0;
  }

  getTerritory(x, y) {
    if (x < 0 || x >= this.width || y < 0 || y >= this.height) {
      throw new Error('Invalid coordinate');
    }

    const cell = this.board[y][x];
    if (cell !== ' ') {
      return { owner: 'NONE', territory: [] };
    }

    const visited = new Set();
    const territory = [];
    const owners = new Set();
    const queue = [[x, y]];
    visited.add(`${x},${y}`);

    while (queue.length > 0) {
      const [cx, cy] = queue.shift();
      territory.push([cx, cy]);

      const neighbors = [
        [cx - 1, cy],
        [cx + 1, cy],
        [cx, cy - 1],
        [cx, cy + 1],
      ];

      for (const [nx, ny] of neighbors) {
        if (nx < 0 || nx >= this.width || ny < 0 || ny >= this.height) {
          continue;
        }

        const neighborCell = this.board[ny][nx];
        if (neighborCell === ' ') {
          if (!visited.has(`${nx},${ny}`)) {
            visited.add(`${nx},${ny}`);
            queue.push([nx, ny]);
          }
        } else if (neighborCell === 'B') {
          owners.add('BLACK');
        } else if (neighborCell === 'W') {
          owners.add('WHITE');
        }
      }
    }

    let owner = 'NONE';
    if (owners.size === 1) {
      owner = owners.has('BLACK') ? 'BLACK' : 'WHITE';
    }

    // Sort territory by y, then by x
    territory.sort((a, b) => {
      if (a[1] === b[1]) {
        return a[0] - b[0];
      }
      return a[1] - b[1];
    });

    return { owner, territory };
  }

  getTerritories() {
    const territoryBlack = [];
    const territoryWhite = [];
    const territoryNone = [];
    const visited = new Set();

    for (let y = 0; y < this.height; y++) {
      for (let x = 0; x < this.width; x++) {
        if (this.board[y][x] === ' ' && !visited.has(`${x},${y}`)) {
          const result = this.getTerritory(x, y);
          result.territory.forEach(([tx, ty]) => {
            visited.add(`${tx},${ty}`);
          });

          if (result.owner === 'BLACK') {
            territoryBlack.push(...result.territory);
          } else if (result.owner === 'WHITE') {
            territoryWhite.push(...result.territory);
          } else {
            territoryNone.push(...result.territory);
          }
        }
      }
    }

    // Sort the final territories as well to ensure consistent ordering
    territoryBlack.sort((a, b) => {
      if (a[1] === b[1]) {
        return a[0] - b[0];
      }
      return a[1] - b[1];
    });
    territoryWhite.sort((a, b) => {
      if (a[1] === b[1]) {
        return a[0] - b[0];
      }
      return a[1] - b[1];
    });
    territoryNone.sort((a, b) => {
      if (a[1] === b[1]) {
        return a[0] - b[0];
      }
      return a[1] - b[1];
    });

    return {
      territoryBlack,
      territoryWhite,
      territoryNone,
    };
  }
}
