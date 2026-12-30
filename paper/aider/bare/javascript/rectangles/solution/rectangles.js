//
// This is only a SKELETON file for the 'Rectangles' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export function count(input) {
  const rows = input.length;
  if (rows === 0) return 0;
  
  const cols = input[0].length;
  let rectangleCount = 0;

  // Iterate through all possible top-left corners
  for (let r1 = 0; r1 < rows; r1++) {
    for (let c1 = 0; c1 < cols; c1++) {
      if (input[r1][c1] === '+') {
        // Iterate through all possible bottom-right corners
        for (let r2 = r1 + 1; r2 < rows; r2++) {
          for (let c2 = c1 + 1; c2 < cols; c2++) {
            // Check if top-right and bottom-left are also '+'
            if (input[r1][c2] === '+' && input[r2][c1] === '+') {
              // Check if all four corners form a valid rectangle
              if (isRectangle(input, r1, c1, r2, c2)) {
                rectangleCount++;
              }
            }
          }
        }
      }
    }
  }

  return rectangleCount;
}

function isRectangle(input, r1, c1, r2, c2) {
  // Check horizontal edges
  // Top edge
  for (let c = c1 + 1; c < c2; c++) {
    const char = input[r1][c];
    if (char !== '-' && char !== '+') {
      return false;
    }
  }
  // Bottom edge
  for (let c = c1 + 1; c < c2; c++) {
    const char = input[r2][c];
    if (char !== '-' && char !== '+') {
      return false;
    }
  }

  // Check vertical edges
  // Left edge
  for (let r = r1 + 1; r < r2; r++) {
    const char = input[r][c1];
    if (char !== '|' && char !== '+') {
      return false;
    }
  }
  // Right edge
  for (let r = r1 + 1; r < r2; r++) {
    const char = input[r][c2];
    if (char !== '|' && char !== '+') {
      return false;
    }
  }

  return true;
}
