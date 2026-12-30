//
// This is only a SKELETON file for the 'Transpose' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const transpose = (inputLines) => {
  if (inputLines.length === 0) {
    return [];
  }

  const rows = inputLines;
  const maxLen = Math.max(...rows.map(row => row.length));

  const result = [];

  for (let i = 0; i < maxLen; i++) {
    let newRow = '';
    for (let j = 0; j < rows.length; j++) {
      const char = rows[j][i];
      if (char !== undefined) {
        newRow += char;
      } else {
        // Check if there are any more characters in this column for subsequent rows
        // If not, we don't pad with spaces (don't pad to the right)
        // If yes, we pad with spaces (pad to the left)
        
        let hasMore = false;
        for (let k = j + 1; k < rows.length; k++) {
          if (rows[k].length > i) {
            hasMore = true;
            break;
          }
        }
        
        if (hasMore) {
          newRow += ' ';
        }
      }
    }
    result.push(newRow);
  }

  return result;
};
