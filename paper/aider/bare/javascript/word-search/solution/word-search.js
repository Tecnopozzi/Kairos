//
// This is only a SKELETON file for the 'Word Search' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

class WordSearch {
  constructor(puzzle) {
    this.puzzle = puzzle;
    this.rows = puzzle.length;
    this.cols = this.rows > 0 ? puzzle[0].length : 0;
  }

  find(words) {
    const results = {};
    const directions = [
      [0, 1],   // right
      [0, -1],  // left
      [1, 0],   // down
      [-1, 0],  // up
      [1, 1],   // down-right
      [1, -1],  // down-left
      [-1, 1],  // up-right
      [-1, -1], // up-left
    ];

    for (const word of words) {
      let found = false;
      for (let r = 0; r < this.rows && !found; r++) {
        for (let c = 0; c < this.cols && !found; c++) {
          for (const [dr, dc] of directions) {
            if (this.checkWord(word, r, c, dr, dc)) {
              const start = [r + 1, c + 1];
              const end = [r + 1 + (word.length - 1) * dr, c + 1 + (word.length - 1) * dc];
              results[word] = { start, end };
              found = true;
            }
          }
        }
      }
      if (!found) {
        results[word] = undefined;
      }
    }

    return results;
  }

  checkWord(word, startRow, startCol, dr, dc) {
    for (let i = 0; i < word.length; i++) {
      const r = startRow + i * dr;
      const c = startCol + i * dc;

      if (r < 0 || r >= this.rows || c < 0 || c >= this.cols) {
        return false;
      }

      if (this.puzzle[r][c] !== word[i]) {
        return false;
      }
    }
    return true;
  }
}

export default WordSearch;
