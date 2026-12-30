//
// This is only a SKELETON file for the 'OCR Numbers' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const convert = (input) => {
  const lines = input.split('\n');

  if (lines.length % 4 !== 0) {
    throw new Error('Number of input lines must be a multiple of 4');
  }

  const results = [];

  for (let i = 0; i < lines.length; i += 4) {
    const block = lines.slice(i, i + 4);
    
    // Check if all lines in the block have the same length
    const lineLength = block[0].length;
    if (lineLength === 0) {
      results.push('');
      continue;
    }
    
    for (let j = 1; j < 4; j++) {
      if (block[j].length !== lineLength) {
        throw new Error('Number of input columns must be consistent');
      }
    }

    if (lineLength % 3 !== 0) {
      throw new Error('Number of input columns must be a multiple of 3');
    }

    const digits = [];
    const numDigits = lineLength / 3;

    for (let d = 0; d < numDigits; d++) {
      const digitPattern = [
        block[0].substring(d * 3, d * 3 + 3),
        block[1].substring(d * 3, d * 3 + 3),
        block[2].substring(d * 3, d * 3 + 3),
        block[3].substring(d * 3, d * 3 + 3)
      ].join('');

      digits.push(recognizeDigit(digitPattern));
    }

    results.push(digits.join(''));
  }

  return results.join(',');
};

const DIGIT_MAP = {
  ' _ | ||_|  ': '0',
  '     |  | ': '1',
  ' _  _||_ ': '2',
  ' _  _| _| ': '3',
  '   |_|  | ': '4',
  ' _ |_  _| ': '5',
  ' _ |_ |_| ': '6',
  ' _   |  | ': '7',
  ' _ |_||_| ': '8',
  ' _ |_| _| ': '9'
};

const recognizeDigit = (pattern) => {
  return DIGIT_MAP[pattern] || '?';
};
