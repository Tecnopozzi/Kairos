//
// This is only a SKELETON file for the 'State of Tic Tac Toe' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const gamestate = (board) => {
  let xCount = 0;
  let oCount = 0;

  for (const row of board) {
    for (const cell of row) {
      if (cell === 'X') xCount++;
      if (cell === 'O') oCount++;
    }
  }

  if (oCount > xCount || xCount > oCount + 1) {
    throw new Error('Wrong turn order: X went twice');
  }
  
  if (oCount > xCount) {
    throw new Error('Wrong turn order: O started');
  }

  const xWins = checkWin(board, 'X');
  const oWins = checkWin(board, 'O');

  if (xWins && oWins) {
    throw new Error('Impossible board: game should have ended after the game was won');
  }

  if (xWins) {
    if (oCount === xCount) {
      throw new Error('Impossible board: game should have ended after the game was won');
    }
    return 'win';
  }

  if (oWins) {
    if (xCount !== oCount) {
      throw new Error('Impossible board: game should have ended after the game was won');
    }
    return 'win';
  }

  if (xCount + oCount === 9) {
    return 'draw';
  }

  return 'ongoing';
};

const checkWin = (board, player) => {
  // Check rows
  for (let i = 0; i < 3; i++) {
    if (board[i][0] === player && board[i][1] === player && board[i][2] === player) {
      return true;
    }
  }

  // Check columns
  for (let i = 0; i < 3; i++) {
    if (board[0][i] === player && board[1][i] === player && board[2][i] === player) {
      return true;
    }
  }

  // Check diagonals
  if (board[0][0] === player && board[1][1] === player && board[2][2] === player) {
    return true;
  }
  if (board[0][2] === player && board[1][1] === player && board[2][0] === player) {
    return true;
  }

  return false;
};
