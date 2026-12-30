//
// This is only a SKELETON file for the 'Killer Sudoku Helper' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const combinations = ({ sum, size, exclude = [] }) => {
  const results = [];
  const digits = [1, 2, 3, 4, 5, 6, 7, 8, 9].filter((d) => !exclude.includes(d));

  const findCombinations = (current, startIdx, currentSum) => {
    if (current.length === size) {
      if (currentSum === sum) {
        results.push([...current]);
      }
      return;
    }

    for (let i = startIdx; i < digits.length; i++) {
      const digit = digits[i];
      if (currentSum + digit > sum) {
        break;
      }
      current.push(digit);
      findCombinations(current, i + 1, currentSum + digit);
      current.pop();
    }
  };

  findCombinations([], 0, 0);

  return results;
};
