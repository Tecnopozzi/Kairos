//
// This is only a SKELETON file for the 'Wordy' exercise. It's been provided as a
// convenience to get you started writing code faster.
//

export const answer = (question) => {
  const cleaned = question.replace('What is ', '').replace('?', '');
  const parts = cleaned.split(' ').filter(Boolean);

  if (parts.length === 0) {
    throw new Error('Syntax error');
  }

  // Parse the first number
  const firstPart = parts[0];
  const firstNum = parseInt(firstPart, 10);
  
  if (isNaN(firstNum) || firstPart.trim() === '') {
    // If the first part is not a number, it's either a syntax error (operator first)
    // or an unknown operation (non-math question).
    // Check if it's an operator word
    if (['plus', 'minus', 'multiplied', 'divided'].includes(firstPart)) {
      throw new Error('Syntax error');
    }
    throw new Error('Unknown operation');
  }

  let result = firstNum;
  let i = 1;

  while (i < parts.length) {
    const operator = parts[i];
    
    // Check for two-word operators
    let nextOperator = operator;
    if (operator === 'multiplied' && parts[i + 1] === 'by') {
      nextOperator = 'multiplied';
      i += 2; // consume 'multiplied' and 'by'
    } else if (operator === 'divided' && parts[i + 1] === 'by') {
      nextOperator = 'divided';
      i += 2; // consume 'divided' and 'by'
    } else {
      i += 1; // consume just the operator word
    }

    if (['plus', 'minus', 'multiplied', 'divided'].includes(nextOperator)) {
      // Expect a number after the operator
      if (i >= parts.length) {
        throw new Error('Syntax error');
      }
      
      const nextNumStr = parts[i];
      const nextNum = parseInt(nextNumStr, 10);
      
      if (isNaN(nextNum) || nextNumStr.trim() === '') {
        throw new Error('Syntax error');
      }
      
      if (nextOperator === 'plus') {
        result += nextNum;
      } else if (nextOperator === 'minus') {
        result -= nextNum;
      } else if (nextOperator === 'multiplied') {
        result *= nextNum;
      } else if (nextOperator === 'divided') {
        result /= nextNum;
      }
      
      i += 1; // consume the number
    } else {
      // If the current token (after potential 'by' consumption) is not an operator,
      // it means we have two numbers in a row or an unknown word.
      throw new Error('Syntax error');
    }
  }

  return result;
};
