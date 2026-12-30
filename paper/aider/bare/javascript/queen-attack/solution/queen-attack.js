//
// This is only a SKELETON file for the 'Queen Attack' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export class QueenAttack {
  constructor({
    black: [blackRow, blackColumn] = [0, 3],
    white: [whiteRow, whiteColumn] = [7, 3],
  } = {}) {
    if (
      blackRow < 0 ||
      blackRow > 7 ||
      blackColumn < 0 ||
      blackColumn > 7 ||
      whiteRow < 0 ||
      whiteRow > 7 ||
      whiteColumn < 0 ||
      whiteColumn > 7
    ) {
      throw new Error('Queen must be placed on the board');
    }

    if (blackRow === whiteRow && blackColumn === whiteColumn) {
      throw new Error('Queens cannot share the same space');
    }

    this.white = [whiteRow, whiteColumn];
    this.black = [blackRow, blackColumn];
  }

  toString() {
    const board = Array(8)
      .fill(null)
      .map(() => Array(8).fill('_'));

    board[this.white[0]][this.white[1]] = 'W';
    board[this.black[0]][this.black[1]] = 'B';

    return board.map((row) => row.join(' ')).join('\n');
  }

  get canAttack() {
    const rowDiff = Math.abs(this.white[0] - this.black[0]);
    const colDiff = Math.abs(this.white[1] - this.black[1]);

    return (
      rowDiff === 0 ||
      colDiff === 0 ||
      rowDiff === colDiff
    );
  }
}
