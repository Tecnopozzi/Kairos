//
// This is only a SKELETON file for the 'Alphametics' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const solve = (puzzle) => {
  // Parse the puzzle string to extract words
  // Format is typically "WORD + WORD == WORD" or "WORD == WORD"
  const parts = puzzle.split('==');
  if (parts.length !== 2) {
    return null;
  }

  const leftPart = parts[0];
  const rightPart = parts[1];

  // Extract words from left and right sides
  const leftWords = leftPart.match(/[A-Z]+/g) || [];
  const rightWords = rightPart.match(/[A-Z]+/g) || [];

  const words = [...leftWords, ...rightWords];
  
  // Get unique letters
  const uniqueLetters = [...new Set(words.join('').split(''))];
  
  if (uniqueLetters.length > 10) {
    return null;
  }

  // Identify leading letters (cannot be zero)
  const leadingLetters = new Set();
  words.forEach(word => {
    if (word.length > 1) {
      leadingLetters.add(word[0]);
    }
  });

  // Calculate weights for each letter
  // Left side words add to the sum, right side words subtract
  const weights = {};
  uniqueLetters.forEach(l => weights[l] = 0);

  const addWord = (word, sign) => {
    const len = word.length;
    for (let i = 0; i < len; i++) {
      const char = word[i];
      weights[char] += sign * Math.pow(10, len - 1 - i);
    }
  };

  leftWords.forEach(word => addWord(word, 1));
  rightWords.forEach(word => addWord(word, -1));

  const letters = uniqueLetters;
  const n = letters.length;
  
  const usedDigits = new Array(10).fill(false);
  const solution = {};

  const check = (index, currentSum) => {
    if (index === n) {
      return currentSum === 0;
    }

    const letter = letters[index];
    const weight = weights[letter];
    const isLeading = leadingLetters.has(letter);

    for (let digit = 0; digit <= 9; digit++) {
      if (usedDigits[digit]) continue;
      if (digit === 0 && isLeading) continue;

      usedDigits[digit] = true;
      solution[letter] = digit;

      if (check(index + 1, currentSum + weight * digit)) {
        return true;
      }

      usedDigits[digit] = false;
      delete solution[letter];
    }

    return false;
  };

  if (check(0, 0)) {
    const result = {};
    letters.forEach(l => {
      result[l] = solution[l];
    });
    return result;
  }

  return null;
};
